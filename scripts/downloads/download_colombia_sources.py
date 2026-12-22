#!/usr/bin/env python3
"""Descarga RIPS agregado público colombiano y documentación de acceso.

No descarga microdatos individuales ni intenta acceder a cubos autenticados.
Por defecto solicita 2019–2025; solo guarda años publicados en la fuente.
Los CSV son respuestas originales de la API Socrata, sin reparar su codificación.
Solo requiere la biblioteca estándar de Python 3.10+.
"""
from __future__ import annotations

import argparse
import csv
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time
import urllib.parse
import urllib.request

DATASET = "4k9h-8qiu"
BASE = f"https://www.datos.gov.co/resource/{DATASET}"
LANDING = f"https://www.datos.gov.co/d/{DATASET}"
META_URL = f"https://www.datos.gov.co/api/views/{DATASET}.json"
DEFAULT_ROOT = Path("/Volumes/Datos/Asesorias_Data/Autism/Internacional/Colombia")
FIELDS = ["departamento", "municipio", "a_o", "tipoatencion", "diagnostico", "numeroatenciones"]
DOCUMENTS = [
    {
        "id": "sispro_manual_cubos",
        "url": "https://minsalud.gov.co/Ministerio/Institucional/Procesos%20y%20procedimientos/TEDM03.pdf",
        "path": "documentation/SISPRO_manual_cubos_TEDM03.pdf",
        "description": "Manual oficial TEDM03 del cubo de discapacidad RLCPD: incluye acceso autenticado a cubos SISPRO y variables RIPS integradas. No es el diccionario del extracto público RIPS.",
    },
]
CATALOG = {
    "country": "Colombia",
    "public_dataset": {
        "dataset_id": DATASET,
        "provider": "Ministerio de Salud y Protección Social de Colombia",
        "landing_url": LANDING,
        "metadata_url": META_URL,
        "granularity": "Atenciones agregadas por departamento, municipio, año, tipo de atención y diagnóstico",
        "default_scope": "Filas F80–F89 (incluye F84.2) 2019–2025 publicados y totales de atenciones por año y tipo",
        "observed_snapshot_2026_09_29": "Fuente publicada 2009–2021, actualizada en junio de 2022; verificar de nuevo al ejecutar.",
    },
    "restricted_or_not_verified": [
        {
            "id": "sispro_cubos_rips",
            "status": "requires_authorized_access",
            "url": "https://www.sispro.gov.co/central-gestion-del-conocimiento/Pages/Construya-su-consulta-afiliaciones-en-salud.aspx",
            "reason": "Los cubos descritos en el manual oficial usan autenticación. Este script no solicita ni usa credenciales.",
        },
        {
            "id": "rips_microdatos_individuales_nacionales",
            "status": "no_public_mass_download_verified",
            "reason": "No se ha verificado una descarga pública de episodios individuales con diagnósticos secundarios, identificadores y establecimientos.",
        },
    ],
    "documents": DOCUMENTS,
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def save_json(path: Path, value: object) -> None:
    save(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


class Downloader:
    def __init__(self, root: Path, *, refresh: bool, timeout: int, retries: int):
        self.root, self.refresh, self.timeout, self.retries = root, refresh, timeout, retries
        self.allow_overwrite = refresh
        self.entries: list[dict] = []
        previous = root / "manifest.json"
        self.old = {}
        if previous.exists():
            try:
                self.old = {v["relative_path"]: v for v in json.loads(previous.read_text())["artifacts"]}
            except (ValueError, KeyError):
                pass
        if not self.allow_overwrite:
            for relative, entry in self.old.items():
                path = root / relative
                if path.is_file() and entry.get("sha256") and digest(path.read_bytes()) != entry["sha256"]:
                    raise RuntimeError(
                        f"Se preservaron archivos y manifiesto: {relative} difiere de su SHA-256. "
                        "Revisar y usar --refresh solo para autorizar su reemplazo."
                    )

    def fetch(self, url: str, relative: str, kind: str, *, params: dict | None = None,
              refresh: bool = False) -> bytes:
        path = self.root / relative
        old = self.old.get(relative, {})
        if path.exists() and not self.allow_overwrite:
            if not old.get("sha256") or digest(path.read_bytes()) != old["sha256"]:
                raise RuntimeError(
                    f"Se preservó {relative}: archivo existente sin hash verificable o modificado. "
                    "Revisar y usar --refresh solo para autorizar su reemplazo."
                )
        if not (refresh or self.refresh) and path.exists() and old.get("source_url") == url:
            data = path.read_bytes()
            if digest(data) == old.get("sha256"):
                self.entries.append({**old, "status": "existing_verified", "verified_at_utc": now()})
                print(f"VERIFICADO {relative}", flush=True)
                return data
        error = None
        for attempt in range(self.retries):
            try:
                request = urllib.request.Request(url, headers={
                    "User-Agent": "AutismResearchDownload/1.0 (public aggregated RIPS)",
                    "Accept-Encoding": "identity",
                })
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    if urllib.parse.urlsplit(response.geturl()).scheme != "https":
                        raise ValueError("La fuente redirigió fuera de HTTPS")
                    data = response.read(256 * 1024 * 1024 + 1)
                    if len(data) > 256 * 1024 * 1024:
                        raise ValueError("La respuesta excede el máximo de 256 MiB por consulta")
                    declared = response.headers.get("Content-Length")
                    if declared and int(declared) != len(data):
                        raise ValueError("Descarga incompleta según Content-Length")
                    headers = dict(response.headers)
                    resolved = response.geturl()
                if not data:
                    raise ValueError("Respuesta vacía")
                if relative.endswith(".json"):
                    json.loads(data)
                elif relative.endswith(".pdf"):
                    if not data.startswith(b"%PDF"):
                        raise ValueError("El servidor no devolvió un PDF")
                elif relative.endswith(".csv"):
                    if data.lstrip().lower().startswith((b"<html", b"<!doctype", b"{")):
                        raise ValueError("El servidor no devolvió un CSV")
                    list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
                save(path, data)
                entry = {
                    "status": "downloaded", "kind": kind, "dataset_id": DATASET,
                    "relative_path": relative, "source_url": url, "resolved_url": resolved,
                    "landing_url": LANDING, "downloaded_at_utc": now(),
                    "bytes": len(data), "sha256": digest(data),
                    "remote_etag": headers.get("ETag", ""),
                    "remote_last_modified": headers.get("Last-Modified", ""),
                    "soql_parameters": params,
                }
                self.entries.append(entry)
                print(f"DESCARGADO {relative}: {len(data):,} bytes", flush=True)
                return data
            except Exception as exc:
                error = exc
                if attempt + 1 < self.retries:
                    time.sleep(min(2 ** attempt, 8))
        self.entries.append({"status": "failed", "kind": kind, "relative_path": relative,
                             "source_url": url, "attempted_at_utc": now(), "error": str(error),
                             "soql_parameters": params})
        raise RuntimeError(f"No se pudo descargar {relative}: {error}")

    def query(self, params: dict, relative: str, *, fmt: str = "json", kind: str = "aggregate_data"):
        url = f"{BASE}.{fmt}?{urllib.parse.urlencode(params)}"
        raw = self.fetch(url, relative, kind, params=params)
        return json.loads(raw) if fmt == "json" else list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


@contextmanager
def output_lock(root: Path):
    """Rechaza ejecuciones simultáneas sobre los mismos archivos y manifiesto."""
    with (root / ".download.lock").open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Otra descarga Colombia usa este destino; esperar a que termine") from exc
        try:
            handle.seek(0)
            handle.truncate()
            handle.write(json.dumps({"pid": os.getpid(), "started_at_utc": now()}))
            handle.flush()
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--start-year", type=int, default=2019)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument("--list", action="store_true", help="Muestra las fuentes, sin descargas")
    parser.add_argument("--dry-run", action="store_true", help="Consulta metadatos públicos y muestra cobertura, sin escribir archivos")
    parser.add_argument("--refresh", action="store_true", help="Vuelve a descargar incluso archivos verificados")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()
    if args.start_year > args.end_year or args.start_year < 1900 or args.end_year > 2100:
        parser.error("Rango de años inválido")
    if args.timeout < 1 or args.retries < 1:
        parser.error("timeout y retries deben ser positivos")
    if args.list:
        print(json.dumps({**CATALOG, "output_root": str(args.output_root),
                          "requested_years": [args.start_year, args.end_year]}, ensure_ascii=False, indent=2))
        return 0
    if args.dry_run:
        result = {**CATALOG, "output_root": str(args.output_root),
                  "requested_years": list(range(args.start_year, args.end_year + 1)), "checked_at_utc": now()}
        try:
            with urllib.request.urlopen(META_URL, timeout=args.timeout) as response:
                meta = json.load(response)
            column = next(c for c in meta["columns"] if c["fieldName"] == "a_o")
            cached = column.get("cachedContents", {})
            result.update({"access_status": "public_metadata_access_verified",
                           "coverage_reported_by_remote_metadata": {"first_year": cached.get("smallest"),
                                                                     "last_year": cached.get("largest")},
                           "source_rows_updated_at_utc": datetime.fromtimestamp(meta["rowsUpdatedAt"], timezone.utc).isoformat(),
                           "note": "El dry-run verifica metadatos públicos; la ejecución contrasta los CSV con conteos remotos."})
        except Exception as exc:
            result.update({"access_status": "probe_failed", "error": str(exc)})
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if str(args.output_root).startswith("/Volumes/Datos/") and not Path("/Volumes/Datos").is_mount():
        parser.error("El volumen /Volumes/Datos no está montado; no se escribe en el disco local")
    root = args.output_root.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    try:
        with output_lock(root):
            return run_download(args, root)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1


def run_download(args: argparse.Namespace, root: Path) -> int:
    download = Downloader(root, refresh=args.refresh, timeout=args.timeout, retries=args.retries)
    errors = []
    summary = {"started_at_utc": now(), "requested_years": list(range(args.start_year, args.end_year + 1)),
               "dataset_id": DATASET, "landing_url": LANDING, "data_granularity": "aggregate_attendances",
               "downloaded_f80_f89_years": {}, "unavailable_requested_years": [],
               "missing_requested_years_mean": "No publicados en esta instantánea; no representan cero atenciones",
               "restricted_or_not_verified": CATALOG["restricted_or_not_verified"]}
    save_json(root / "source_catalog.json", CATALOG)
    try:
        meta = json.loads(download.fetch(META_URL, "metadata/dataset_4k9h-8qiu.json", "metadata", refresh=True))
        if meta.get("id") != DATASET or [c["fieldName"] for c in meta["columns"] if not c["fieldName"].startswith(":" )] != FIELDS:
            raise ValueError("La estructura de la fuente cambió; revisar campos antes de descargar")
        summary["source_rows_updated_at_utc"] = datetime.fromtimestamp(meta["rowsUpdatedAt"], timezone.utc).isoformat()
        previous_summary = root / "download_summary.json"
        if previous_summary.exists():
            previous = json.loads(previous_summary.read_text())
            if previous.get("source_rows_updated_at_utc") != summary["source_rows_updated_at_utc"]:
                download.refresh = True
        years = download.query({"$select": "a_o,count(*) as filas", "$group": "a_o", "$order": "a_o"},
                               "metadata/source_years_and_row_counts.json", kind="coverage_metadata")
        available = {int(r["a_o"]): int(r["filas"]) for r in years}
        summary["published_years_and_row_counts"] = available
        wanted = summary["requested_years"]
        summary["unavailable_requested_years"] = sorted(set(wanted) - set(available))
        period = f"a_o between '{args.start_year}' and '{args.end_year}'"
        f8_filter = "diagnostico >= 'F80' AND diagnostico < 'F90'"
        counts = download.query({"$select": "a_o,count(*) as filas", "$where": f"{period} AND {f8_filter}",
                                 "$group": "a_o", "$order": "a_o"}, "metadata/f80_f89_expected_counts.json", kind="coverage_metadata")
        count_map = {int(r["a_o"]): int(r["filas"]) for r in counts}
        for year in sorted(set(wanted) & set(available)):
            try:
                expected = count_map.get(year, 0)
                total, f84_count = 0, 0
                for offset in range(0, max(expected, 1), 50000):
                    params = {"$select": ",".join(FIELDS), "$where": f"a_o = '{year}' AND {f8_filter}",
                              "$order": ":id", "$limit": 50000, "$offset": offset}
                    filename = f"data/rips_atenciones_agregadas_f80_f89_{year}_{offset // 50000 + 1:03d}.csv"
                    rows = download.query(params, filename, fmt="csv")
                    if rows and list(rows[0]) != FIELDS:
                        raise ValueError("Columnas CSV inesperadas")
                    for row in rows:
                        if row["a_o"] != str(year) or not row["diagnostico"].startswith("F8"):
                            raise ValueError("El filtro solicitado no corresponde a los datos")
                        if not row["numeroatenciones"].isdigit():
                            raise ValueError("Número de atenciones no entero")
                        f84_count += row["diagnostico"].startswith("F84")
                    total += len(rows)
                if total != expected:
                    raise ValueError(f"Conteo de filas incompleto: {total} descargadas, {expected} publicadas")
                summary["downloaded_f80_f89_years"][str(year)] = {"rows": total, "f84_rows_including_f842": f84_count,
                                                                  "validated_against_source_count": True}
            except Exception as exc:
                errors.append(str(exc))
        for year in sorted(set(wanted) & set(available)):
            try:
                annual_path = f"data/rips_totales_atenciones_todos_diagnosticos_{year}.json"
                if (root / annual_path).exists() and download.old.get(annual_path, {}).get("sha256"):
                    params = {"$select": "a_o,tipoatencion,count(*) as filas,sum(numeroatenciones::number) as atenciones",
                              "$where": f"a_o='{year}'", "$group": "a_o,tipoatencion", "$order": "a_o,tipoatencion"}
                    rows = download.query(params, annual_path)
                else:
                    # Consultas pequeñas por tipo evitan los timeouts observados al sumar
                    # millones de filas a la vez. Cada respuesta se conserva íntegra.
                    types = download.query({"$select": "tipoatencion,count(*) as filas", "$where": f"a_o='{year}'",
                                            "$group": "tipoatencion", "$order": "tipoatencion"},
                                           f"metadata/attention_types_and_counts_{year}.json", kind="coverage_metadata")
                    rows = []
                    for index, item in enumerate(types, start=1):
                        literal = item["tipoatencion"].replace("'", "''")
                        params = {"$select": "a_o,tipoatencion,count(*) as filas,sum(numeroatenciones::number) as atenciones",
                                  "$where": f"a_o='{year}' AND tipoatencion='{literal}'", "$group": "a_o,tipoatencion"}
                        part = download.query(params, f"data/rips_totales_atenciones_todos_diagnosticos_{year}_tipo_{index:02d}.json")
                        if len(part) != 1 or int(part[0]["filas"]) != int(item["filas"]):
                            raise ValueError(f"Conteo inconsistente: {year}, {item['tipoatencion']}")
                        rows.extend(part)
                if sum(int(r["filas"]) for r in rows) != available[year]:
                    raise ValueError(f"No coinciden filas de denominadores {year} con el perfil de la fuente")
                summary.setdefault("downloaded_total_attendances_years", []).append(year)
            except Exception as exc:
                errors.append(str(exc))
        after = json.loads(download.fetch(META_URL, "metadata/dataset_after_download.json", "metadata", refresh=True))
        if meta["rowsUpdatedAt"] != after["rowsUpdatedAt"]:
            raise ValueError("La fuente se actualizó durante la descarga; repetir con --refresh")
        summary["source_version_unchanged_during_download"] = True
    except Exception as exc:
        errors.append(str(exc))
    for document in DOCUMENTS:
        try:
            download.fetch(document["url"], document["path"], "documentation")
        except Exception as exc:
            errors.append(str(exc))
    summary.update({"completed_at_utc": now(), "errors": errors,
                    "status": "completed_public_scope" if not errors else "partial_with_errors"})
    save_json(root / "download_summary.json", summary)
    save_json(root / "manifest.json", {"generated_at_utc": now(), "artifacts": download.entries})
    with (root / "manifest_history.jsonl").open("a", encoding="utf-8") as handle:
        for entry in download.entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    present = ", ".join(summary["downloaded_f80_f89_years"]) or "ninguno"
    missing = ", ".join(map(str, summary["unavailable_requested_years"])) or "ninguno"
    save(root / "README.md", f"""# Colombia: RIPS público agregado

Fecha UTC: {summary['completed_at_utc']}. Estado: {summary['status']}.

- Fuente oficial: {LANDING}. Metadatos íntegros en `metadata/`.
- La estructura de los seis campos del extracto está en `metadata/dataset_4k9h-8qiu.json`. El PDF TEDM03 documenta el cubo de discapacidad RLCPD, su conexión autenticada y variables RIPS integradas; no se usa como diccionario del extracto público ni para inferir la posición de su diagnóstico.
- Años F80–F89 descargados y contrastados con el conteo remoto: {present}.
- Años solicitados no publicados en esta instantánea: {missing}. No representan ceros.
- Filas: atenciones agregadas por departamento, municipio, año, tipo de atención y diagnóstico.
- Se conservaron los CSV originales, incluyendo problemas de codificación ya presentes en la fuente.
- El subconjunto contiene F80–F89, incluido F84.2 (síndrome de Rett); no es una cohorte depurada de autismo.
- Los totales por año y tipo incluyen todos los diagnósticos publicados. Son sumas de atenciones reportadas en esta fuente, no personas únicas ni un denominador de episodios independiente ya validado. No se ha verificado que las categorías diagnósticas sean mutuamente excluyentes.
- No hay identificador personal, establecimiento, edad, sexo ni posición diagnóstica principal/secundaria en los seis campos publicados. El campo Diagnostico no documenta esa posición en los metadatos; no se presume que sea principal.
- La información no permite reproducir el análisis chileno de contactos repetidos, panel fijo de hospitales o cualquier posición diagnóstica sin otra fuente.
- No se descargaron microdatos de pacientes ni contenido de cubos con autenticación. Su estado consta en `source_catalog.json`.
- `manifest.json` registra URL exacta y parámetros SoQL, fecha, tamaño y SHA-256 de cada descarga; `manifest_history.jsonl` conserva ejecuciones.
- `download_summary.json` distingue años verificados, faltantes y errores. Revisarlo antes de analizar.

La descarga completa aquí se refiere al alcance público seleccionado (F80–F89 y totales), no a los 38 millones de filas ni a todos los registros RIPS nacionales.
""".encode("utf-8"))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
