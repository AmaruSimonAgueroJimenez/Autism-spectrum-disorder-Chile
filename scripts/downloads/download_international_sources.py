#!/usr/bin/env python3
"""Ejecuta los descargadores oficiales para la comparación con Chile.

Los datos permanecen fuera del repositorio. Cada descargador conserva su propio
catálogo, manifiesto y estado de acceso; las fuentes restringidas nunca se
presentan como microdatos descargados.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time


HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = Path('/Volumes/Datos/Asesorias_Data/Autism/Internacional')
COUNTRIES = {
    'brasil': ('download_brazil_sources.py', 'Brasil'),
    'mexico': ('download_mexico_sources.py', 'Mexico'),
    'colombia': ('download_colombia_sources.py', 'Colombia'),
}


def read_json_if_present(path: Path):
    """Un archivo de progreso puede desaparecer al finalizar una descarga."""
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None


def brazil_latest_runs(target: Path) -> list[dict]:
    """Incluye el último plan de cada fuente, aunque aún no tenga resumen."""
    selected = {}
    seen = set()
    for path in sorted((target / 'metadata/runs').glob('*/plan.json'), reverse=True):
        plan = read_json_if_present(path)
        if plan is None:
            continue
        datasets = [name for name in plan.get('datasets', []) if name not in seen]
        if not datasets:
            continue
        seen.update(datasets)
        selected[path.parent.name] = {
            'run_directory': str(path.parent),
            'latest_for_datasets': datasets,
            'planned_available_files': {name: plan.get('available', {}).get(name)
                                        for name in datasets},
            'not_published': [entry for entry in
                              (read_json_if_present(path.parent / 'not_published.json') or [])
                              if entry.get('dataset') in datasets],
            'run_summary': read_json_if_present(path.parent / 'summary.json'),
        }
    return list(selected.values())


def show_status(root: Path, countries: list[str]) -> None:
    """Muestra archivos registrados y bytes de rangos completos, sin usar red."""
    for country in countries:
        _, folder = COUNTRIES[country]
        target = root / folder
        rows = {}
        manifests = [target / 'manifest.csv', *sorted((target / 'metadata').glob('*.csv'))]
        for manifest in manifests:
            if manifest.is_file():
                with manifest.open(encoding='utf-8', newline='') as handle:
                    reader = csv.DictReader(handle)
                    if not {'relative_path', 'bytes', 'sha256'}.issubset(reader.fieldnames or []):
                        continue
                    for row in reader:
                        rows[row['relative_path']] = row
        data_rows = {name: row for name, row in rows.items()
                     if Path(name).suffix.lower() in ('.zip', '.dbc', '.csv')}
        if country == 'colombia':
            manifest = target / 'manifest.json'
            if manifest.is_file():
                entries = json.loads(manifest.read_text(encoding='utf-8'))['artifacts']
                data_rows = {entry['relative_path']: entry for entry in entries
                             if entry.get('kind') == 'aggregate_data'
                             and entry.get('status') in ('downloaded', 'existing_verified')}
            else:
                # CSV responses move into place only after a complete fetch.
                data_rows = {str(p.relative_to(target)): {'bytes': p.stat().st_size}
                             for p in (target / 'data').glob('*.csv')}
        partial_bytes = 0
        partial_files = 0
        for state_file in target.rglob('*.ranges.json'):
            state = read_json_if_present(state_file)
            if state is None:
                continue
            expected, prefix = int(state['expected_bytes']), int(state['prefix_bytes'])
            chunk = int(state['chunk_size'])
            partial_bytes += prefix + sum(min(chunk, expected - int(start))
                                          for start in state['completed'])
            partial_files += 1
        for part in target.rglob('*.part'):
            if not part.name.endswith('.ranges.part'):
                try:
                    size = part.stat().st_size
                except FileNotFoundError:
                    continue
                partial_bytes += size
                partial_files += 1
        summary = {'country': folder, 'output_root': str(target),
                   'data_files_saved': len(data_rows),
                   'data_bytes_saved': sum(int(row['bytes']) for row in data_rows.values()),
                   'partial_files': partial_files, 'partial_bytes_received': partial_bytes}
        if country == 'brasil':
            summary['latest_runs'] = brazil_latest_runs(target)
        elif country == 'mexico':
            summary['latest_run'] = read_json_if_present(target / 'last_run.json')
        elif country == 'colombia' and (target / 'download_summary.json').is_file():
            s = json.loads((target / 'download_summary.json').read_text(encoding='utf-8'))
            summary['unavailable_years'] = s.get('unavailable_requested_years', [])
            summary['errors'] = s.get('errors', [])
        print(json.dumps(summary, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--countries', nargs='+', choices=COUNTRIES, default=list(COUNTRIES))
    parser.add_argument('--output-root', type=Path, default=DEFAULT_ROOT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--list', action='store_true', help='Mostrar fuentes, sin descargar.')
    mode.add_argument('--dry-run', action='store_true', help='Consultar disponibilidad sin descargar las bases.')
    mode.add_argument('--status', action='store_true', help='Mostrar el progreso local sin acceder a internet.')
    args = parser.parse_args(argv)
    root = args.output_root.expanduser().resolve()
    if root == DEFAULT_ROOT and not os.path.ismount('/Volumes/Datos'):
        parser.error('El volumen /Volumes/Datos no está montado. Conéctelo o indique --output-root.')
    countries = list(dict.fromkeys(args.countries))
    if args.status:
        show_status(root, countries)
        return 0
    missing = [str(HERE / COUNTRIES[c][0]) for c in countries if not (HERE / COUNTRIES[c][0]).is_file()]
    if missing:
        parser.error('Faltan descargadores: ' + ', '.join(missing))
    started = datetime.now(timezone.utc).isoformat()
    results = []
    for country in countries:
        script, folder = COUNTRIES[country]
        cmd = [sys.executable, str(HERE / script), '--output-root', str(root / folder)]
        if args.list:
            cmd.append('--list')
        elif args.dry_run:
            cmd.append('--dry-run')
        print(f'\n{folder}: {"catálogo" if args.list else "comprobación" if args.dry_run else "descarga"}', flush=True)
        begin = time.monotonic()
        result = subprocess.run(cmd, check=False)
        results.append({'country': country, 'returncode': result.returncode,
                        'elapsed_seconds': round(time.monotonic() - begin, 1),
                        'output_root': str(root / folder)})
    if not args.list and not args.dry_run:
        root.mkdir(parents=True, exist_ok=True)
        receipt = {'started_at_utc': started, 'finished_at_utc': datetime.now(timezone.utc).isoformat(),
                   'results': results,
                   'note': 'El código de salida indica ejecución técnica. Consulte el estado de acceso y los manifiestos de cada país para distinguir datos, documentación y fuentes restringidas.'}
        destination = root / 'last_download_run.json'
        temporary = destination.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(destination)
    failures = [r['country'] for r in results if r['returncode']]
    if failures:
        print('\nEjecución incompleta: ' + ', '.join(failures), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
