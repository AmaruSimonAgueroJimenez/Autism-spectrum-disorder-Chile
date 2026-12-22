#!/usr/bin/env python3
"""Descarga pública reproducible de Brasil: SIH RD, SIA PS y Censo Escolar.

Reutiliza tipos, validación y manifiesto del descargador chileno. Por defecto,
DATASUS se descarga mediante ZIP mensuales del botón Download oficial. Sus
respuestas no ofrecen ETag y Last-Modified cambia entre solicitudes: se reutilizan
lotes completos, pero los lotes interrumpidos se reinician para evitar combinar
versiones sin identidad verificable. --transport ftp conserva la alternativa
pública con SIZE/MDTM y REST. SHA256 es local, no un checksum del proveedor.
INEP usa rangos con ETag fuerte y curl nativo con verificación TLS habilitada.
Requiere los módulos vecinos mexico_range_download y https_curl_transport.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timezone
import fcntl
import ftplib
import hashlib
from html import unescape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import zipfile
from urllib.parse import urlsplit, urlencode
from urllib.request import Request
from urllib.error import HTTPError

from download_chile_sources import (
    Artifact, HTTPClient, Manifest, Probe, sha256_file, validate_file,
    _resume_identity,
)
from https_curl_transport import CurlHTTPSClient
from mexico_range_download import download_ranges

DEFAULT_ROOT = Path('/Volumes/Datos/Asesorias_Data/Autism/Internacional/Brasil')
VOLUME = Path('/Volumes/Datos')
DATASUS = 'https://datasus.saude.gov.br/transferencia-de-arquivos/'
INEP = 'https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/censo-escolar'
SINOPSES = 'https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/sinopses-estatisticas/educacao-basica'
UFS = 'AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO'.split()
SOURCES = {
    'sih_rd': ('SIHSUS', 'RD', 2019, 2024),
    'sia_ps': ('SIASUS', 'PS', 2019, 2025),
    'censo_escolar': ('INEP', '', 2019, 2025),
    'sinopses_educacao_basica': ('INEP', '', 2019, 2025),
}
LOCAL = threading.local()
WRITE_LOCK = threading.Lock()
INEP_SLOTS = threading.Semaphore(8)
PACKAGE_SLOTS = threading.Semaphore(2)


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(str(path) + '.tmp')
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(temporary, path)


def ftp_connection():
    ftp = getattr(LOCAL, 'ftp', None)
    if ftp is None:
        ftp = ftplib.FTP('ftp.datasus.gov.br', timeout=90)
        ftp.login()
        ftp.voidcmd('TYPE I')
        LOCAL.ftp = ftp
    return ftp


def close_ftp():
    ftp = getattr(LOCAL, 'ftp', None)
    if ftp is not None:
        ftp.close()
        LOCAL.ftp = None


class BrazilClient(HTTPClient):
    """Añade FTP oficial y curl con TLS nativo a la interfaz HTTP compartida."""

    def probe(self, url):
        if url.startswith('ftp://ftp.datasus.gov.br/'):
            ftp = ftp_connection()
            path = urlsplit(url).path
            return Probe(ftp.size(path), url, '', ftp.sendcmd('MDTM ' + path)[4:])
        if urlsplit(url).hostname == 'download.inep.gov.br':
            command = ['curl', '--silent', '--show-error', '--fail', '--location',
                       '--head', '--max-time', '90', '--proto', '=https', url]
            raw = subprocess.check_output(command, text=True)
            headers = {}
            for line in raw.splitlines():
                if line.startswith('HTTP/'):
                    headers = {}
                elif ':' in line:
                    key, value = line.split(':', 1)
                    headers[key.lower()] = value.strip()
            return Probe(int(headers['content-length']), url, headers.get('etag', ''),
                         headers.get('last-modified', ''))
        return super().probe(url)

    def download(self, artifact, destination, *, refresh=False, full_archive_check=False):
        if urlsplit(artifact.url).hostname == 'download.inep.gov.br':
            sidecar = Path(str(destination) + '.part.json')
            partial = Path(str(destination) + '.part')
            if partial.exists() and sidecar.exists():
                saved = json.loads(sidecar.read_text())
                if 'bytes' in saved:  # Migrate our original sequential curl state.
                    probe = CurlHTTPSClient().probe(artifact.url)
                    identity = dict(source_url=artifact.url, bytes=probe.size,
                                    etag=probe.etag, modified=probe.last_modified)
                    if saved != identity or not probe.etag.startswith('"'):
                        raise ValueError('Identidad INEP modificada; el prefijo previo se conserva')
                    atomic_json(sidecar, _resume_identity(artifact, probe, probe.size))
            return download_ranges(artifact, destination, connection_slots=INEP_SLOTS,
                                   connections=8, retries=self.retries,
                                   client_factory=CurlHTTPSClient)
        # HTTPClient remains the default for other public HTTPS sources.
        if not (artifact.url.startswith('ftp:') or urlsplit(artifact.url).hostname == 'download.inep.gov.br'):
            return super().download(artifact, destination, refresh=refresh,
                                    full_archive_check=full_archive_check)
        destination.parent.mkdir(parents=True, exist_ok=True)
        part = Path(str(destination) + '.part')
        sidecar = Path(str(destination) + '.part.json')
        last_error = None
        for attempt in range(self.retries):
            try:
                probe = self.probe(artifact.url)
                if not probe.size:
                    raise ValueError('El servidor no informó un tamaño positivo')
                identity = dict(source_url=artifact.url, bytes=probe.size,
                                etag=probe.etag, modified=probe.last_modified)
                saved = json.loads(sidecar.read_text()) if sidecar.exists() else None
                if part.exists() and (saved != identity or part.stat().st_size > probe.size):
                    # Preserve incompatible partial content instead of overwriting it.
                    suffix = '.stale.' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
                    part.rename(Path(str(part) + suffix))
                offset = part.stat().st_size if part.exists() else 0
                if shutil.disk_usage(destination.parent).free < probe.size - offset + 100 * 1024**2:
                    raise OSError('Espacio insuficiente en el volumen de destino')
                atomic_json(sidecar, identity)
                if offset < probe.size:
                    if artifact.url.startswith('ftp:'):
                        with part.open('ab' if offset else 'wb') as handle:
                            ftp_connection().retrbinary('RETR ' + urlsplit(artifact.url).path,
                                                        handle.write, blocksize=1024**2,
                                                        rest=offset or None)
                        after = self.probe(artifact.url)
                        if after.size != probe.size or after.last_modified != probe.last_modified:
                            raise ValueError('El archivo remoto cambió durante la transferencia')
                    else:
                        # Strong ETag is required before appending a saved HTTPS part.
                        if offset and (not probe.etag.startswith('"') or probe.etag.startswith('W/')):
                            part.rename(Path(str(part) + '.unresumable.' + str(time.time_ns())))
                            offset = 0
                        command = ['curl', '--silent', '--show-error', '--fail', '--location',
                                   '--proto', '=https', '--connect-timeout', '45',
                                   '--speed-limit', '1024', '--speed-time', '180',
                                   '--output', str(part)]
                        if offset:
                            command += ['--continue-at', str(offset), '--header', 'If-Range: ' + probe.etag]
                        command.append(artifact.url)
                        subprocess.run(command, check=True)
                if part.stat().st_size != probe.size:
                    raise ValueError(f'Tamaño incompleto: {part.stat().st_size}/{probe.size}')
                validate_file(part, expected_name=destination.name,
                              full_archive_check=full_archive_check)
                if destination.suffix.lower() == '.dbc':
                    validate_dbc(part)
                digest = sha256_file(part)
                if destination.exists():
                    raise FileExistsError(f'No se sobrescribe el destino existente: {destination}')
                os.replace(part, destination)
                sidecar.unlink(missing_ok=True)
                return probe, digest
            except Exception as exc:
                last_error = exc
                close_ftp()
                if attempt + 1 < self.retries:
                    time.sleep(min(2 ** (attempt + 1), 15))
        raise RuntimeError(f'Descarga fallida tras {self.retries} intentos: {last_error}')


def validate_dbc(path):
    # DATASUS DBC retains the DBF header before its compressed records.
    with path.open('rb') as handle:
        head = handle.read(32)
    if len(head) < 32 or head[0] not in (0x03, 0x83):
        raise ValueError('Cabecera DBC/DBF inválida')
    header_length = int.from_bytes(head[8:10], 'little')
    record_length = int.from_bytes(head[10:12], 'little')
    if header_length < 33 or record_length < 1:
        raise ValueError('Dimensiones de cabecera DBC inválidas')


def request_bundle(expected, retries):
    payload = {}
    for index, (name, artifact) in enumerate(expected.items()):
        payload[f'dados[{index}][arquivo]'] = name
        payload[f'dados[{index}][link]'] = artifact.url
    endpoint = 'https://datasus.saude.gov.br/wp-content/download.php'
    request = Request(endpoint, data=urlencode(payload).encode(),
                      headers={'User-Agent': 'Mozilla/5.0'})
    for attempt in range(retries):
        try:
            # Package creation consumes provider CPU and FTP resources; keep it
            # below the independent concurrency of the finished ZIP transfers.
            with PACKAGE_SLOTS:
                with HTTPClient().opener.open(request, timeout=240) as response:
                    result = json.load(response)
            while isinstance(result, list) and len(result) == 1:
                result = result[0]
            if not isinstance(result, str) or not result.startswith('https://datasus.saude.gov.br/wp-content/zipupload/'):
                raise ValueError(f'Respuesta inesperada del empaquetador: {str(result)[:180]}')
            return dict(created_at_utc=now(), api_url=endpoint, download_url=result,
                        source_urls={name: a.url for name, a in expected.items()})
        except Exception as exc:
            if attempt + 1 == retries:
                raise RuntimeError(f'Empaquetador oficial {endpoint}: {exc}') from exc
            delay = min(5 * 2 ** attempt, 60)
            if isinstance(exc, HTTPError) and exc.code in (429, 503):
                value = exc.headers.get('Retry-After', '') if exc.headers else ''
                if value.isdigit():
                    delay = max(delay, min(int(value), 60))
            time.sleep(delay)


def prepare_bundle(artifacts, root, retries, adopt_existing=None):
    """Use DATASUS's official Download button API for one national month.

    Keep the original ZIP and request/response provenance. Extract only the
    exact expected member names, never archive-provided destination paths.
    """
    first = artifacts[0]
    month = first.relative_path.stem[-2:]
    base = root / '_transport' / first.dataset_id / str(first.year)
    base.mkdir(parents=True, exist_ok=True)
    archive_path = base / f'{first.year}_{month}.zip'
    provenance = Path(str(archive_path) + '.json')
    expected = {a.relative_path.name: a for a in artifacts}
    if len(expected) != len(artifacts):
        raise ValueError('Nombres duplicados en lote DATASUS')
    if provenance.exists():
        metadata = json.loads(provenance.read_text())
        if metadata['source_urls'] != {name: a.url for name, a in expected.items()}:
            raise ValueError('El lote existente difiere del catálogo actual; se conserva')
        url = metadata['download_url']
        if not archive_path.exists():
            try:
                with HTTPClient().open(url, headers={'Range': 'bytes=0-0'}, timeout=90) as response:
                    response.read(1)
            except HTTPError as exc:
                if exc.code not in (404, 410):
                    raise
                # Generated download URLs can expire. Preserve their history
                # and old partial bytes; a newly generated ZIP starts fresh.
                old = dict(metadata)
                history = old.pop('previous_downloads', [])
                metadata = request_bundle(expected, retries)
                metadata['previous_downloads'] = history + [dict(old, expired_http_status=exc.code)]
                url = metadata['download_url']
                suffix = '.expired.' + str(time.time_ns())
                for partial in (Path(str(archive_path) + '.part'), Path(str(archive_path) + '.part.json')):
                    if partial.exists():
                        partial.rename(Path(str(partial) + suffix))
                atomic_json(provenance, metadata)
    else:
        metadata = request_bundle(expected, retries)
        url = metadata['download_url']
        atomic_json(provenance, metadata)
    if not archive_path.exists():
        artifact = Artifact(first.dataset_id + '_transport', first.provider, 'shared',
                            archive_path.relative_to(root), url, DATASUS, True, first.year)
        probe, digest = HTTPClient(retries=retries).download(
            artifact, archive_path, refresh=False, full_archive_check=True)
        metadata.update(bytes=archive_path.stat().st_size, sha256=digest,
                        remote_etag=probe.etag, downloaded_at_utc=now())
        atomic_json(provenance, metadata)
    else:
        validate_file(archive_path, full_archive_check=True)
        digest = sha256_file(archive_path)
        if metadata.get('sha256') and metadata['sha256'] != digest:
            raise ValueError('ZIP existente no coincide con la huella registrada; se conserva')
        metadata.update(bytes=archive_path.stat().st_size, sha256=digest)
        atomic_json(provenance, metadata)
    prepared = {}
    adopt_existing = set(adopt_existing or ())
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        if len(names) != len(expected) or set(names) != set(expected):
            raise ValueError(f'Miembros ZIP inesperados: esperado {len(expected)}, recibido {len(names)}')
        for name, artifact in expected.items():
            destination = root / artifact.relative_path
            if destination.exists():
                if artifact.relative_path.as_posix() in adopt_existing:
                    # Recover a crash after extraction but before manifest
                    # commit using the retained, verified HTTPS ZIP, not FTP.
                    if destination.stat().st_size != archive.getinfo(name).file_size:
                        raise ValueError(f'DBC existente difiere del ZIP verificado: {name}')
                    validate_file(destination)
                    validate_dbc(destination)
                    expected_digest = hashlib.sha256()
                    with archive.open(name) as source:
                        for block in iter(lambda: source.read(1024**2), b''):
                            expected_digest.update(block)
                    digest = sha256_file(destination)
                    if digest != expected_digest.hexdigest():
                        raise ValueError(f'DBC existente no coincide con SHA del miembro ZIP: {name}')
                    prepared[artifact.relative_path.as_posix()] = (
                        Probe(destination.stat().st_size, url, '', ''), digest, 'verified_existing')
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            part = Path(str(destination) + '.extracted.part')
            with archive.open(name) as source, part.open('wb') as target:
                shutil.copyfileobj(source, target, length=1024**2)
            if part.stat().st_size != archive.getinfo(name).file_size:
                raise ValueError(f'Tamaño de miembro incorrecto: {name}')
            validate_file(part, expected_name=name)
            validate_dbc(part)
            digest = sha256_file(part)
            if destination.exists():
                raise FileExistsError(destination)
            os.replace(part, destination)
            prepared[artifact.relative_path.as_posix()] = (
                Probe(destination.stat().st_size, url, '', ''), digest, 'downloaded')
    return prepared


def resolve(args):
    artifacts, evidence, missing = [], [], []
    for dataset in args.datasets:
        system, prefix, start, end = SOURCES[dataset]
        years = [y for y in range(start, end + 1) if not args.years or args.years[0] <= y <= args.years[1]]
        if not years:
            continue
        if system == 'INEP':
            landing = INEP if dataset == 'censo_escolar' else SINOPSES
            pattern = (r'microdados_censo_escolar_(\d{4})_?\.zip' if dataset == 'censo_escolar'
                       else r'(?:sinopse_estatistica_censo_escolar|sinopses_estatisticas_censo_escolar|sinopse_estatistica_educacao_basica)_(20\d{2})\.zip')
            with HTTPClient().open(landing, timeout=90) as response:
                html = response.read().decode('utf-8')
            links = {}
            for url in re.findall(r'https://download\.inep\.gov\.br/[^"<>\s]+\.zip', html):
                url = unescape(url)
                match = re.fullmatch(pattern, Path(urlsplit(url).path).name)
                if match and urlsplit(url).hostname == 'download.inep.gov.br':
                    links[int(match.group(1))] = url
            evidence.append(dict(dataset=dataset, checked_at_utc=now(), landing_url=landing,
                                 year_urls={str(y): links.get(y) for y in years}))
            for year in years:
                if year not in links:
                    missing.append(dict(dataset=dataset, year=year, reason='Sin enlace público en INEP'))
                    continue
                artifacts.append(Artifact(dataset, 'INEP', 'shared',
                    Path(dataset) / str(year) / Path(urlsplit(links[year]).path).name,
                    links[year], landing, True, year))
        else:
            directory = f'/dissemin/publicos/{system}/200801_/Dados'
            query = {'tipo_arquivo[]': [prefix], 'modalidade[]': ['1'],
                     'fonte[]': [system], 'ano[]': list(map(str, years)),
                     'mes[]': [f'{m:02d}' for m in range(1, 13)], 'uf[]': args.ufs}
            endpoint = 'https://datasus.saude.gov.br/wp-content/ftp.php'
            listing = []
            # Large multi-year queries can return a truncated/error record.
            # Each annual request covers at most 324 public state/month files.
            for year in years:
                annual_query = dict(query, **{'ano[]': [str(year)]})
                request = Request(endpoint, data=urlencode(annual_query, doseq=True).encode(),
                                  headers={'User-Agent': 'Mozilla/5.0'})
                last_error = None
                for attempt in range(args.retries):
                    try:
                        with HTTPClient().opener.open(request, timeout=120) as response:
                            annual_listing = json.load(response)
                        if not isinstance(annual_listing, list) or any(
                            not isinstance(item, dict) or 'arquivo' not in item or 'endereco' not in item
                            for item in annual_listing
                        ):
                            raise ValueError(f'Listado DATASUS no válido: {str(annual_listing)[:160]}')
                        listing.extend(annual_listing)
                        print(f'Catálogo {dataset} {year}: {len(annual_listing)} archivos', flush=True)
                        break
                    except Exception as exc:
                        last_error = exc
                        time.sleep(min(2 ** attempt, 15))
                else:
                    raise RuntimeError(f'No se pudo resolver listado DATASUS: {last_error}')
            names = {item['arquivo'] for item in listing}
            evidence.append(dict(dataset=dataset, checked_at_utc=now(), landing_url=DATASUS,
                                 listing_url='ftp://ftp.datasus.gov.br' + directory,
                                 listing_api=endpoint, query=query,
                                 matching_remote_filenames=sorted(names)))
            for year in years:
                for uf in args.ufs:
                    for month in range(1, 13):
                        name = f'{prefix}{uf}{year % 100:02d}{month:02d}.dbc'
                        if name not in names:
                            missing.append(dict(dataset=dataset, year=year, uf=uf, month=month,
                                                reason='No publicado en directorio FTP oficial', filename=name))
                            continue
                        artifacts.append(Artifact(dataset, 'Ministério da Saúde / DATASUS', 'shared',
                            Path(dataset) / str(year) / uf / name,
                            'ftp://ftp.datasus.gov.br' + directory + '/' + name,
                            DATASUS, True, year))
    return artifacts, evidence, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-root', type=Path, default=DEFAULT_ROOT)
    parser.add_argument('--datasets', nargs='+', choices=list(SOURCES), default=list(SOURCES))
    parser.add_argument('--years', nargs=2, type=int, metavar=('DESDE', 'HASTA'))
    parser.add_argument('--ufs', nargs='+', choices=UFS, default=UFS)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--retries', type=int, default=4)
    parser.add_argument('--transport', choices=['https-proxy', 'ftp'], default='https-proxy',
                        help='Salud: lotes del botón Download oficial (predeterminado) o FTP directo')
    parser.add_argument('--manifest-name', default='download_manifest.csv',
                        help='Nombre del manifiesto CSV dentro de metadata (permite separar ejecuciones heredadas)')
    parser.add_argument('--list', action='store_true', help='Lista las fuentes y sus períodos; no conecta ni escribe')
    parser.add_argument('--dry-run', action='store_true', help='Resuelve disponibilidad oficial sin descargar ni escribir')
    parser.add_argument('--full-archive-check', action=argparse.BooleanOptionalAction, default=True,
                        help='Verifica CRC de todos los miembros ZIP (activado por defecto)')
    args = parser.parse_args()
    if args.list:
        for name, (system, prefix, start, end) in SOURCES.items():
            landing = INEP if name == 'censo_escolar' else SINOPSES if name == 'sinopses_educacao_basica' else DATASUS
            print(f'{name}: {system} {prefix} {start}–{end}; {landing}')
        return 0
    if not 1 <= args.workers <= 16:
        parser.error('--workers debe estar entre 1 y 16')
    if args.retries < 1:
        parser.error('--retries debe ser positivo')
    if Path(args.manifest_name).name != args.manifest_name or not args.manifest_name.endswith('.csv'):
        parser.error('--manifest-name debe ser un nombre CSV sin directorios')
    if args.years and args.years[0] > args.years[1]:
        parser.error('El año inicial debe ser menor o igual al final')
    args.datasets = list(dict.fromkeys(args.datasets))
    args.ufs = list(dict.fromkeys(args.ufs))
    root = args.output_root.expanduser().resolve()
    if root.is_relative_to(VOLUME.resolve()) and not VOLUME.is_mount():
        raise RuntimeError(f'El volumen requerido no está montado: {VOLUME}')
    artifacts, evidence, missing = resolve(args)
    counts = {name: sum(a.dataset_id == name for a in artifacts) for name in args.datasets}
    print(json.dumps(dict(available=counts, missing=len(missing), output_root=str(root)), ensure_ascii=False), flush=True)
    if args.dry_run:
        print(json.dumps(missing, ensure_ascii=False))
        return 0
    root.mkdir(parents=True, exist_ok=True)
    locks = []
    for dataset in sorted(args.datasets):
        lock = (root / f'.download.{dataset}.lock').open('a+')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f'Ya hay una descarga activa de {dataset} en este destino')
        locks.append(lock)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run_dir = root / 'metadata' / 'runs' / stamp
    run_dir.mkdir(parents=True)
    atomic_json(run_dir / 'sources.json', evidence)
    atomic_json(run_dir / 'not_published.json', missing)
    atomic_json(run_dir / 'plan.json', dict(initiated_at_utc=now(), available=counts,
                years=args.years, ufs=args.ufs, datasets=args.datasets,
                verification='Local SHA256, remote SIZE/MDTM for FTP; TLS+ETag for INEP; ZIP CRC',
                artifacts=[dict(dataset_id=a.dataset_id, path=a.relative_path.as_posix(), url=a.url) for a in artifacts]))
    manifest_path = root / 'metadata' / args.manifest_name
    manifest = Manifest(manifest_path, now()[:10])
    previous = {}
    prior_manifests = set((root / 'metadata').glob('*manifest*.csv'))
    if manifest_path.exists():
        prior_manifests.add(manifest_path)
    for prior_manifest in sorted(prior_manifests):
        with prior_manifest.open(newline='', encoding='utf-8') as handle:
            previous.update({row['relative_path']: row for row in csv.DictReader(handle)})
    stats = dict(downloaded=0, verified_existing=0, failed=0, bytes=0, planned=len(artifacts), missing=len(missing))
    log_path = run_dir / 'events.jsonl'

    def transfer(artifact, prepared=None):
        started = time.monotonic()
        destination = root / artifact.relative_path
        if not destination.resolve().is_relative_to(root):
            raise ValueError('El destino resuelto sale de la raíz autorizada')
        probe = None
        client = BrazilClient(retries=args.retries)
        try:
            if prepared is not None:
                probe, digest, status = prepared
            elif destination.exists():
                validate_file(destination, full_archive_check=args.full_archive_check)
                if destination.suffix.lower() == '.dbc':
                    validate_dbc(destination)
                digest = sha256_file(destination)
                row = previous.get(artifact.relative_path.as_posix())
                if row:
                    if row['sha256'] != digest or int(row['bytes']) != destination.stat().st_size:
                        raise ValueError('Archivo existente no coincide con manifiesto; se conserva sin sobrescribir')
                else:
                    probe = client.probe(artifact.url)
                    if probe.size != destination.stat().st_size:
                        raise ValueError('Archivo existente sin manifiesto no coincide con tamaño remoto; se conserva')
                status = 'verified_existing'
            else:
                probe, digest = client.download(artifact, destination, refresh=False,
                                                full_archive_check=args.full_archive_check)
                status = 'downloaded'
            size = destination.stat().st_size
            with WRITE_LOCK:
                # Threads and independent dataset processes must serialize CSV replacement.
                with (root / 'metadata' / '.manifest.lock').open('a+') as manifest_lock:
                    fcntl.flock(manifest_lock, fcntl.LOCK_EX)
                    manifest.append(artifact, destination, root, status=status, digest=digest, probe=probe)
                    fcntl.flock(manifest_lock, fcntl.LOCK_UN)
                stats[status] += 1
                stats['bytes'] += size
                event = dict(at_utc=now(), status=status, path=artifact.relative_path.as_posix(),
                             bytes=size, sha256=digest, seconds=round(time.monotonic() - started, 2))
                with log_path.open('a', encoding='utf-8') as log:
                    log.write(json.dumps(event, ensure_ascii=False) + '\n')
                finished = stats['downloaded'] + stats['verified_existing'] + stats['failed']
                if finished % 20 == 0 or artifact.dataset_id == 'censo_escolar':
                    print(f'[{finished}/{len(artifacts)}] {status} {artifact.relative_path} | {stats["bytes"] / 1024**3:.2f} GiB', flush=True)
                atomic_json(run_dir / 'summary.json', dict(stats, updated_at_utc=now()))
            return True
        except Exception as exc:
            with WRITE_LOCK:
                stats['failed'] += 1
                event = dict(at_utc=now(), status='failed', path=artifact.relative_path.as_posix(),
                             source_url=artifact.url, error=str(exc))
                with log_path.open('a', encoding='utf-8') as log:
                    log.write(json.dumps(event, ensure_ascii=False) + '\n')
                print('ERROR ' + json.dumps(event, ensure_ascii=False), flush=True)
                atomic_json(run_dir / 'summary.json', dict(stats, updated_at_utc=now()))
            return False

    def transfer_bundle(group):
        pending = [a for a in group if not (root / a.relative_path).exists()]
        unrecorded = {a.relative_path.as_posix() for a in group
                      if (root / a.relative_path).exists()
                      and a.relative_path.as_posix() not in previous}
        prepared = {}
        if pending or unrecorded:
            try:
                # Include already present files in the official ZIP membership,
                # preserving a stable national-month package on future reruns.
                prepared = prepare_bundle(group, root, args.retries, adopt_existing=unrecorded)
            except Exception as exc:
                with WRITE_LOCK:
                    for artifact in group:
                        stats['failed'] += 1
                        with log_path.open('a', encoding='utf-8') as log:
                            log.write(json.dumps(dict(at_utc=now(), status='failed',
                                path=artifact.relative_path.as_posix(), source_url=artifact.url,
                                error=f'Lote HTTPS: {exc}'), ensure_ascii=False) + '\n')
                    print(f'ERROR LOTE {group[0].dataset_id} {group[0].relative_path.stem[-4:]}: {exc}', flush=True)
                    atomic_json(run_dir / 'summary.json', dict(stats, updated_at_utc=now()))
                return False
        for artifact in group:
            transfer(artifact, prepared.get(artifact.relative_path.as_posix()))
        return True

    order = {'sih_rd': 0, 'sia_ps': 1, 'censo_escolar': 2, 'sinopses_educacao_basica': 3}
    artifacts.sort(key=lambda a: (order[a.dataset_id], a.relative_path.as_posix()))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        groups = {}
        futures = []
        for artifact in artifacts:
            if args.transport == 'https-proxy' and artifact.url.startswith('ftp:'):
                key = (artifact.dataset_id, artifact.year, artifact.relative_path.stem[-2:])
                groups.setdefault(key, []).append(artifact)
            else:
                futures.append(pool.submit(transfer, artifact))
        futures.extend(pool.submit(transfer_bundle, group) for group in groups.values())
        for future in as_completed(futures):
            future.result()
    result = dict(stats, finished_at_utc=now(), manifest=str(manifest_path), run_directory=str(run_dir))
    atomic_json(run_dir / 'summary.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    for lock in locks:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
    return 1 if stats['failed'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
