#!/usr/bin/env python3
"""Download and verify official Mexican SAEH releases; keep original ZIPs intact.

Uses the shared Chile downloader for safe HTTP resumption, archive verification,
SHA-256 and provenance manifests. No individual-level analysis or extraction.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sys
import threading
import time
import xml.etree.ElementTree as ET
import zipfile

sys.dont_write_bytecode = True
from download_chile_sources import (  # noqa: E402
    Artifact, HTTPClient, Manifest, Probe, sha256_file, validate_file,
)
from mexico_range_download import download_ranges  # noqa: E402

CATALOG_DATE = "2026-09-29"
DEFAULT_ROOT = Path("/Volumes/Datos/Asesorias_Data/Autism/Internacional/Mexico")
PROVIDER = "DGIS / Unidad de Inteligencia en Salud Pública, INSP (RIISP)"
BASE = "https://riisp.insp.mx/nada"
DATASETS = [
    {
        "id": "mexico_saeh_ssa_egresos",
        "filename": "Base_Saeh_Egresos_2008_2024.zip",
        "url": f"{BASE}/files_nesstar/SAEH_SSA/base/Base_Saeh_Egresos_2008_2024.zip",
        "catalog_id": 18, "years": "2008–2024", "bytes": 1633412960,
        "scope": "Egresos de Secretaría de Salud; no representa por sí solo todo el sector salud.",
    },
    {
        "id": "mexico_saeh_ssa_afecciones",
        "filename": "Base_Saeh_afecciones_2008_2024.zip",
        "url": f"{BASE}/files_nesstar/SAEH_SSA/base/Base_Saeh_afecciones_2008_2024.zip",
        "catalog_id": 18, "years": "2008–2024", "bytes": 352383828,
        "scope": "Comorbilidades CIE-10; numafec identifica posiciones 1–25. Revisar completitud por año.",
    },
    {
        "id": "mexico_saeh_sectorial",
        "filename": "SAEH_Base_egresos_sectorial_2004_2024.zip",
        "url": f"{BASE}/files_nesstar/SAEH_sector/base/SAEH_Base_egresos_sectorial_2004_2024.zip",
        "catalog_id": 19, "years": "2004–2024", "bytes": 1576720772,
        "scope": "Sector salud público, incluyendo IMSS e ISSSTE. El diccionario publicado documenta diagnóstico principal, no secundarios.",
    },
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def artifact_for(item: dict) -> Artifact:
    return Artifact(
        dataset_id=item["id"], provider=PROVIDER, storage="shared",
        relative_path=Path("sources/official_zips") / item["filename"],
        url=item["url"], landing_url=f"{BASE}/index.php/catalog/{item['catalog_id']}",
        large=True, remote_size=item["bytes"],
    )


def metadata_sources() -> list[tuple[str, str]]:
    sources = []
    for catalog_id, prefix in ((18, "saeh_ssa"), (19, "saeh_sectorial")):
        landing = f"{BASE}/index.php/catalog/{catalog_id}"
        sources.extend([
            (f"{prefix}_catalog.html", landing),
            (f"{prefix}_terms.html", landing + "/get-microdata"),
            (f"{prefix}_dictionary.html", landing + "/data-dictionary"),
            (f"{prefix}_metadata.json", f"{BASE}/index.php/metadata/export/{catalog_id}/json"),
            (f"{prefix}_metadata.xml", f"{BASE}/index.php/metadata/export/{catalog_id}/ddi"),
        ])
    sources.extend([
        ("saeh_ssa_egresos_dictionary.html", f"{BASE}/index.php/catalog/18/data-dictionary/F1?file_name=Egresos"),
        ("saeh_ssa_afecciones_dictionary.html", f"{BASE}/index.php/catalog/18/data-dictionary/F2?file_name=Afecciones"),
        ("saeh_sectorial_variables.html", f"{BASE}/index.php/catalog/19/data-dictionary/F1?file_name=egresos_sectorial_2004_2022"),
    ])
    return sources


def check_metadata(path: Path) -> None:
    if not path.stat().st_size:
        raise ValueError("Empty metadata file")
    if path.suffix == ".json":
        json.loads(path.read_text(encoding="utf-8"))
    elif path.suffix == ".xml":
        ET.parse(path)
    else:
        content = path.read_text(encoding="utf-8", errors="replace")
        if "Subsistema Automatizado" not in content or "200" not in content:
            raise ValueError("Expected official SAEH metadata page, received unexpected HTML")


def run(args: argparse.Namespace) -> int:
    root = args.output_root.expanduser().resolve()
    if args.list or args.dry_run:
        for item in DATASETS:
            print(f"{item['id']} | {item['years']} | {item['bytes']} bytes\n  {item['url']}\n  -> {root / artifact_for(item).relative_path}")
        print(f"Metadata snapshots: {len(metadata_sources())}; ZIPs retained without extraction.")
        if args.dry_run:
            client = HTTPClient(retries=args.retries)
            for item in DATASETS:
                probe = client.probe(item["url"])
                if probe.size != item["bytes"]:
                    raise ValueError(f"Remote size changed for {item['filename']}: {probe.size}")
                print(f"REMOTE OK {item['filename']}: {probe.size} bytes, ETag={probe.etag}", flush=True)
        return 0

    if str(root).startswith("/Volumes/Datos/") and not os.path.ismount("/Volumes/Datos"):
        raise RuntimeError("/Volumes/Datos is not mounted; refusing to write to an unmounted volume")
    root.mkdir(parents=True, exist_ok=True)
    lock_handle = (root / ".mexico_download.lock").open("a+")
    try:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        lock_handle.close()
        raise RuntimeError("Another Mexico download is running") from exc
    lock_handle.seek(0)
    lock_handle.truncate()
    lock_handle.write(json.dumps({"pid": os.getpid(), "started_at_utc": now()}))
    lock_handle.flush()

    manifest = Manifest(root / "manifest.csv", CATALOG_DATE)
    manifest_lock = threading.Lock()
    connection_slots = threading.BoundedSemaphore(args.connections)
    previous = {}
    if manifest.path.exists():
        with manifest.path.open(newline="", encoding="utf-8") as handle:
            previous = {row["relative_path"]: row for row in csv.DictReader(handle)}
    results, errors = [], []
    write_json(root / "metadata/source_catalog.json", {
        "catalog_date": CATALOG_DATE, "sources": DATASETS,
        "license": "RIISP permits reuse with attribution; see saved terms and catalog pages.",
        "unit": "Hospital discharge/episode, not a confirmed unique-person longitudinal dataset.",
        "limitations": [
            "SSA coverage differs from the wider sectorial release.",
            "Availability of secondary diagnoses must be checked annually before comparing F84 counts.",
            "The sectorial dictionary retains a 2004_2022 filename despite the current 2004_2024 release.",
            "No clinical validation, analysis, record linkage or data extraction is performed here.",
        ],
    })

    def record(artifact, path, status, digest, probe):
        with manifest_lock:
            manifest.append(artifact, path, root, status=status, digest=digest, probe=probe)

    def download_one(item):
        artifact = artifact_for(item)
        path = root / artifact.relative_path
        old = previous.get(artifact.relative_path.as_posix())
        if path.exists():
            print(f"VERIFY EXISTING {item['filename']}", flush=True)
            validate_file(path, full_archive_check=True)
            if path.stat().st_size != item["bytes"]:
                raise ValueError(f"Existing file has unexpected size: {path}")
            digest = sha256_file(path)
            if old and digest != old["sha256"]:
                raise ValueError(f"Existing file differs from its saved SHA-256: {path}; preserved for inspection")
            probe, status = None, "skipped_verified" if old else "adopted_verified"
        else:
            print(f"DOWNLOAD {item['filename']} ({item['bytes']:,} bytes)", flush=True)
            probe, digest = download_ranges(
                artifact, path, connection_slots=connection_slots,
                connections=args.connections, retries=args.retries,
            )
            status = "downloaded_verified"
        with zipfile.ZipFile(path) as archive:
            members = [{
                "name": member.filename, "bytes": member.file_size,
                "compressed_bytes": member.compress_size, "crc32": f"{member.CRC:08x}",
                "compression": member.compress_type, "is_directory": member.is_dir(),
            } for member in archive.infolist()]
        inventory = {
            "dataset_id": item["id"], "verified_at_utc": now(), "file": str(path),
            "bytes": path.stat().st_size, "sha256": digest, "zip_crc_verified": True,
            "extracted": False, "inventory_depth": "outer ZIP; nested archives retained intact",
            "members": members,
        }
        write_json(root / "metadata/inventories" / (item["filename"] + ".json"), inventory)
        record(artifact, path, status, digest, probe)
        print(f"{status.upper()} {item['filename']} SHA256={digest}", flush=True)
        return {"dataset_id": item["id"], "status": status, "bytes": path.stat().st_size, "sha256": digest}

    def snapshot_metadata():
        client = HTTPClient(retries=args.retries)
        metadata_results, metadata_errors = [], []
        for filename, url in metadata_sources():
            relative = Path("metadata/official") / filename
            path = root / relative
            artifact = Artifact("mexico_" + filename, PROVIDER, "shared", relative, url, url, False)
            try:
                old = previous.get(relative.as_posix())
                if path.exists():
                    check_metadata(path)
                    digest = sha256_file(path)
                    if old and old["sha256"] != digest:
                        raise ValueError("Existing metadata differs from saved SHA-256")
                    status, probe = "skipped_verified", None
                else:
                    for attempt in range(args.retries):
                        try:
                            with connection_slots, client.open(url, timeout=60) as response:
                                body = response.read(20 * 1024 * 1024 + 1)
                                if len(body) > 20 * 1024 * 1024:
                                    raise ValueError("Metadata response exceeds 20 MiB")
                                probe = Probe(len(body), response.geturl(), response.headers.get("ETag", ""), response.headers.get("Last-Modified", ""))
                            path.parent.mkdir(parents=True, exist_ok=True)
                            temporary = path.with_name(path.stem + ".part" + path.suffix)
                            temporary.write_bytes(body)
                            check_metadata(temporary)
                            os.replace(temporary, path)
                            break
                        except Exception as exc:
                            if attempt + 1 == args.retries:
                                raise
                            time.sleep(min(2 ** (attempt + 1), 10))
                    digest, status = sha256_file(path), "downloaded_verified"
                record(artifact, path, status, digest, probe)
                metadata_results.append({"file": filename, "status": status, "sha256": digest})
                print(f"METADATA {status} {filename}", flush=True)
            except Exception as exc:
                metadata_errors.append({"file": filename, "error": str(exc)})
                print(f"METADATA ERROR {filename}: {exc}", flush=True)
        return metadata_results, metadata_errors

    started = now()
    download_slots = threading.Semaphore(args.workers)

    def bounded_download(item):
        with download_slots:
            return download_one(item)

    try:
        with ThreadPoolExecutor(max_workers=args.workers + 1) as pool:
            metadata_future = pool.submit(snapshot_metadata)
            futures = {pool.submit(bounded_download, item): item for item in DATASETS}
            for future in as_completed(futures):
                try:
                    results.append(future.result())
                except Exception as exc:
                    item = futures[future]
                    errors.append({"dataset_id": item["id"], "error": str(exc)})
                    print(f"ERROR {item['id']}: {exc}", flush=True)
            metadata_results, metadata_errors = metadata_future.result()
        report = {
            "started_at_utc": started, "finished_at_utc": now(), "output_root": str(root),
            "datasets": results, "metadata": metadata_results,
            "errors": errors + metadata_errors,
            "downloaded_archives": sum(r["status"] == "downloaded_verified" for r in results),
            "skipped_archives": sum(r["status"] == "skipped_verified" for r in results),
        }
        write_json(root / "last_run.json", report)
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
        return 1 if report["errors"] else 0
    finally:
        fcntl.flock(lock_handle, fcntl.LOCK_UN)
        lock_handle.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", "--data-root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--list", action="store_true", help="List sources without network or disk writes")
    parser.add_argument("--dry-run", action="store_true", help="Probe remote availability and size without saving datasets")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--connections", type=int, choices=range(1, 9), default=8,
                        help="Maximum simultaneous HTTP connections across all files (default: 8)")
    parser.add_argument("--retries", type=int, default=4)
    args = parser.parse_args()
    if args.retries < 1:
        parser.error("--retries must be positive")
    return run(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)
