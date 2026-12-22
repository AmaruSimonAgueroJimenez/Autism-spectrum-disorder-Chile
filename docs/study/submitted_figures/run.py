#!/usr/bin/env python3
"""Rebuild the figures of the submitted manuscript from the public tables of this repository.

The scripts in `sources/` are the ones that drew the submitted plates. They expect the layout of the build in
which they ran: a build folder named `version14` holding `technical/sources`, `technical/data` and
`technical/qa`, next to the pipeline's `study/outputs/tidy`. Neither is versioned. This runner recreates that
layout in a scratch folder (`_build/`) from the public copies of the same tables in `docs/study/data/` and the
four small files in `data/`, runs the scripts unchanged and collects the plates in `out/`.

One input is not public: the commune-level table behind figure 4d and figure S7, which contains small cells.
Its public extract, `docs/study/data/communes_public.csv` (no commune identifiers, counts of 1 to 4 masked),
holds exactly the communes that figure 4d displays, so the runner writes it under the file name the script
reads. Figures S6 and S7 need the complete commune table or the commune polygons and are not built here; their
public versions are drawn by `docs/study/figuras_suplementarias.py`.

Usage:  python3 docs/study/submitted_figures/run.py            # tables, figures 1-4, S1-S5, S8, S9
        python3 docs/study/submitted_figures/run.py --main     # tables and figures 1-4 only
Requires numpy, pandas, matplotlib and Pillow (requirements-analysis.txt).
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent                      # docs/study/submitted_figures
PUBLIC = HERE.parent / 'data'                               # docs/study/data
BUILD = HERE / '_build'
VERSION = BUILD / 'docs' / 'version14'                      # the folder name the style module checks
SOURCES, DATA, TIDY = VERSION / 'technical' / 'sources', VERSION / 'technical' / 'data', BUILD / 'study' / 'outputs' / 'tidy'
OUT = HERE / 'out'
COMMUNES = 'S4_common_window_analytic_communes_PRIVATE.csv'  # name read by the scripts; the runner fills it with the public extract


def prepare():
    if BUILD.exists():
        shutil.rmtree(BUILD)
    for d in (SOURCES, DATA, VERSION / 'technical' / 'qa', TIDY, OUT):
        d.mkdir(parents=True, exist_ok=True)
    for f in sorted(PUBLIC.iterdir()):
        if f.is_file() and f.suffix in ('.csv', '.json'):
            shutil.copy2(f, DATA / f.name)
            shutil.copy2(f, TIDY / f.name)
    shutil.copy2(PUBLIC / 'facts_v10.json', DATA / 'facts.json')          # same file, under the name the scripts read
    for f in sorted((HERE / 'data').iterdir()):
        if f.name.startswith('flow_'):                                    # figure S1 audits; the two interval tables are rebuilt below
            shutil.copy2(f, DATA / f.name)
    pub = pd.read_csv(PUBLIC / 'communes_public.csv')
    pub.assign(cut_region=pub.metropolitan.astype(bool).map({True: 13, False: 0})).to_csv(DATA / COMMUNES, index=False)
    for f in sorted((HERE / 'sources').glob('*.py')):
        shutil.copy2(f, SOURCES / f.name)


def run(*args):
    print('$', ' '.join(str(a) for a in args), flush=True)
    subprocess.run([sys.executable, *[str(a) for a in args]], cwd=SOURCES, check=True, env={**os.environ, 'MPLBACKEND': 'Agg'})


def same_table(a, b):
    x, y = pd.read_csv(a), pd.read_csv(b)
    return list(x.columns) == list(y.columns) and x.round(6).equals(y.round(6))


def main(only_main=False):
    prepare()
    # 1. Fold changes with 95% intervals (figure 1d, results, appendix B1) and age-specific changes (figure 1f).
    run('tabulate_fold_change_intervals.py')
    for name in ('f80_f89_fold_changes.csv', 'grd_age_change_intervals.csv'):
        ok = same_table(DATA / name, HERE / 'data' / name)
        print(f'  {name}: rebuilt table {"equals" if ok else "DIFFERS FROM"} data/{name}')
        assert ok, name
    # 2. Figures 1, 3 and 4 (and appendix S3, S4, S5), English, as submitted.
    run('build_v16_figures.py', OUT)
    # 3. Figure 2, unchanged since version 12.
    code = ("import sys; from pathlib import Path; import build_envA_figures as E; "
            "E.FS.BASE = Path(sys.argv[1]); E.FS.QA = E.FS.BASE / 'qa'; E.MAIN.fig2('en')")
    run('-c', code, OUT)
    if not only_main:
        # 4. Appendix figure S1 (processing of the selected records) and the plates unchanged since version 10.
        run('build_v16_figS1.py', DATA, OUT)
        code = ("import sys; from pathlib import Path; import build_envA_figures as E; "
                "E.FS.BASE = Path(sys.argv[1]); E.FS.QA = E.FS.BASE / 'qa'; "
                "[getattr(E.SUPP, 'fig' + k)('en') for k in ('S2', 'S8', 'S9')]")
        run('-c', code, OUT)
    made = sorted(p.name for p in (OUT / 'figures' / 'en').glob('Figure_*.png'))
    print('plates in', OUT / 'figures' / 'en', ':', ', '.join(made))


if __name__ == '__main__':
    main(only_main='--main' in sys.argv[1:])
