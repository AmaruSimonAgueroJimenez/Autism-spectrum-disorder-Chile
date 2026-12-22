"""Resumable bounded HTTP ranges for the slow RIISP host; no archive extraction."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import threading
import time

from download_chile_sources import (
    Artifact, HTTPClient, Probe, RangeResponseError, _parse_content_range,
    _resume_identity, _resume_metadata_matches, _strong_etag,
    sha256_file, validate_file,
)


def _save(path: Path, state: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def download_ranges(
    artifact: Artifact,
    destination: Path,
    *,
    connection_slots: threading.Semaphore,
    connections: int = 8,
    retries: int = 4,
    chunk_size: int = 4 * 1024 * 1024,
    client_factory=HTTPClient,
) -> tuple[Probe, str]:
    """Save completed segments durably, require exact 206 ranges and strong ETag.

    All concurrent files share connection_slots. A saved ordinary HTTPClient
    .part can become the verified-identity prefix. Sparse range files use a
    distinct name so an interrupted range download cannot be mistaken for a
    complete sequential download. CRC validation only follows full coverage.
    """
    if chunk_size < 1 or connections < 1 or retries < 1:
        raise ValueError("Range parameters must be positive")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with connection_slots:
        probe = client_factory().probe(artifact.url)
    expected = artifact.remote_size or probe.size
    if expected is None or probe.size != expected:
        raise ValueError("Remote size differs from the expected catalog size")
    etag = _strong_etag(probe.etag)
    if not etag:
        raise ValueError("Parallel resumption requires a strong remote ETag")
    identity = _resume_identity(artifact, probe, expected)
    partial = Path(str(destination) + ".ranges.part")
    state_path = Path(str(destination) + ".ranges.json")
    sequential = Path(str(destination) + ".part")
    sequential_metadata = Path(str(destination) + ".part.json")

    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if not _resume_metadata_matches(state, identity):
            raise ValueError("Remote identity changed; previous partial data preserved")
        if not partial.exists() or partial.stat().st_size != expected:
            raise ValueError("Range state exists without its complete-size partial file")
        chunk_size = int(state["chunk_size"])
        prefix = int(state["prefix_bytes"])
    else:
        if partial.exists():
            raise ValueError("Orphan range partial found; preserved for inspection")
        existing_bytes = sequential.stat().st_size if sequential.exists() else 0
        if shutil.disk_usage(destination.parent).free < expected - existing_bytes + 100 * 1024 * 1024:
            raise OSError("Insufficient free space for the remaining download")
        prefix = 0
        if sequential.exists():
            saved = json.loads(sequential_metadata.read_text(encoding="utf-8"))
            if not _resume_metadata_matches(saved, identity):
                raise ValueError("Sequential partial identity differs; preserved for inspection")
            prefix = sequential.stat().st_size
            if prefix > expected:
                raise ValueError("Sequential prefix exceeds the expected object size")
            os.replace(sequential, partial)
        else:
            partial.touch()
        with partial.open("r+b") as handle:
            handle.truncate(expected)
            handle.flush()
            os.fsync(handle.fileno())
        state = dict(identity, schema_version=1, prefix_bytes=prefix,
                     chunk_size=chunk_size, completed=[], created_at_utc=datetime.now(timezone.utc).isoformat())
        _save(state_path, state)
        sequential_metadata.unlink(missing_ok=True)

    if not (0 <= prefix <= expected) or chunk_size < 1:
        raise ValueError("Invalid persisted prefix/chunk size")
    segments = {start: min(start + chunk_size, expected) - start
                for start in range(prefix, expected, chunk_size)}
    completed = {int(start) for start in state["completed"]}
    if not completed.issubset(segments):
        raise ValueError("Persisted completed segments do not match the expected layout")
    state_lock = threading.Lock()
    stop = threading.Event()
    fd = os.open(partial, os.O_RDWR)
    reported = prefix + sum(segments[start] for start in completed)
    next_report = reported + 64 * 1024 * 1024
    print(f"RANGES {destination.name}: verified prefix {prefix:,} bytes; "
          f"{len(completed)}/{len(segments)} segments already complete", flush=True)

    def fetch(start: int, length: int) -> None:
        nonlocal reported, next_report
        if stop.is_set():
            return
        end = start + length - 1
        for attempt in range(retries):
            if stop.is_set():
                return
            try:
                with connection_slots:
                    if stop.is_set():
                        return
                    client = client_factory()
                    with client.open(artifact.url, headers={
                        "Range": f"bytes={start}-{end}", "If-Range": etag,
                    }, timeout=120) as response:
                        status = getattr(response, "status", response.getcode())
                        if status != 206:
                            raise RangeResponseError(f"Expected 206, received {status}")
                        actual = _parse_content_range(response.headers.get("Content-Range", ""))
                        if actual != (start, end, expected):
                            raise RangeResponseError(f"Wrong range {actual}; expected {(start, end, expected)}")
                        if response.headers.get("ETag", "") != etag:
                            raise RangeResponseError("ETag changed during ranged download")
                        if not response.geturl().startswith("https://"):
                            raise RangeResponseError("Unsafe redirect")
                        written = 0
                        while written < length:
                            block = response.read(min(128 * 1024, length - written))
                            if not block:
                                raise IOError("Truncated HTTP range body")
                            offset = 0
                            while offset < len(block):
                                count = os.pwrite(fd, block[offset:], start + written + offset)
                                if count <= 0:
                                    raise IOError("No progress writing segment")
                                offset += count
                            written += len(block)
                        if response.read(1):
                            raise RangeResponseError("HTTP body exceeds requested range")
                with state_lock:
                    # Persist bytes before recording segment completion.
                    os.fsync(fd)
                    completed.add(start)
                    state["completed"] = sorted(completed)
                    _save(state_path, state)
                    reported += length
                    if reported >= next_report:
                        print(f"RANGES {destination.name}: {reported / 1048576:.1f} / "
                              f"{expected / 1048576:.1f} MiB", flush=True)
                        next_report = reported + 64 * 1024 * 1024
                return
            except Exception as exc:
                if attempt + 1 == retries:
                    stop.set()
                    raise
                print(f"RANGE RETRY {destination.name} bytes {start}-{end}: {exc}", flush=True)
                time.sleep(min(2 ** (attempt + 1), 10))

    try:
        with ThreadPoolExecutor(max_workers=connections) as pool:
            futures = [pool.submit(fetch, start, length)
                       for start, length in segments.items() if start not in completed]
            first_error = None
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as exc:
                    first_error = first_error or exc
                    stop.set()
            if first_error:
                raise first_error
        if completed != set(segments):
            raise IOError("Download ended without complete range coverage")
    finally:
        os.close(fd)

    if partial.stat().st_size != expected:
        raise IOError("Incorrect assembled object size")
    print(f"CRC + SHA256 {destination.name}", flush=True)
    validate_file(partial, full_archive_check=True, expected_name=destination.name)
    digest = sha256_file(partial)
    os.replace(partial, destination)
    state_path.unlink(missing_ok=True)
    return probe, digest
