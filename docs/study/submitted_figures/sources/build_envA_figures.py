"""Envío A (version 12, Chile only, journal length), 27 October 2026: version-12 plates re-drawn with two
corrections that version 14 had already made, and nothing else.

1. The Law 21.545 marker sits at its publication date, 10 March 2023 (version 12 placed it in October 2023,
   while every legend says March 2023). Affects figures 1 (b, e) and 4 (a, b) and appendix figures S3 (d) and
   S5 (c). Figure 3 and figure S4 already carry the corrected marker in version 14 (build_v14_chile_only.py,
   Chile only) and are copied from there.
2. Figure 1c: the REM rows use the strict-autism models, the definition of panels 1b and 1e, of figure 3,
   table S2C and figure S8b. Version 12 drew them from the F84-family models (variant sin_rett), whose A05
   stable panel has 432 establishments, not the 258 of the row label. The strict P6 primary-care interval
   reaches 84.5, so the axis of panel c runs to 90.

Data, scales, labels and layout are otherwise the version-12 ones (build_v12_main_figures.fig1/fig4 and
build_v10_supp_figures.figS3/figS5). Outputs: figures/en|es and technical/qa of this build folder.
Run: python3 build_envA_figures.py
"""
import sys
import v12_figstyle as FS
sys.modules.setdefault('v10_figstyle', FS)
assert sys.modules['v10_figstyle'] is FS, 'v10_figstyle was imported before the alias'
import pandas as pd
import build_v12_main_figures as MAIN
import build_v10_supp_figures as SUPP

_orig_forest = MAIN.load_forest


def load_forest_strict():
    """Version-12 rows with the REM rows taken from the strict-autism models (same model identifiers)."""
    rows = _orig_forest()
    strict = pd.read_csv(FS.TIDY/'models_summary.csv', low_memory=False).query("variant=='strict_autism'")

    def by_id(sub):
        z = strict[strict.model_id.str.contains(sub, regex=False)]
        assert len(z) == 1, (sub, z.model_id.tolist())
        r = z.iloc[0]
        return float(r.apc), float(r.apc_lo), float(r.apc_hi), int(r.df_resid)

    ids = {'A05 entries per resident, males, 2021–25': 'a05_entry:strict_autism:HOMBRE:age_adjusted:2021-2025',
           'A05 entries per resident, females, 2021–25': 'a05_entry:strict_autism:MUJER:age_adjusted:2021-2025',
           'A05 entries, stable 258 establishments, 2021–25': 'a05_entry:strict_autism:stable_pop:none:2021-2025',
           'P6 under control, primary care, 2021–25': 'p6_primary:strict_autism:none:2021-2025',
           'P6 under control, specialty care, 2021–25': 'p6_specialty:strict_autism:none:2021-2025'}
    out, done = [], set()
    for grp, en, es, vals, col, mk in rows:
        if grp == 'rem':
            vals = by_id(ids[en]); done.add(en)
        out.append((grp, en, es, vals, col, mk))
    assert done == set(ids), done
    for grp, en, es, vals, col, mk in out:
        if grp == 'rem':
            print(f'    1c {en}: {vals[0]:.1f} ({vals[1]:.1f} to {vals[2]:.1f}), df {vals[3]}')
    return out


_orig_save = MAIN.save


def save_fig1(fig, name, lang):
    """Widen the forest axis of panel c (strict P6 primary care reaches 84.5) before the version-12 save."""
    for ax in fig.axes:
        if ax.get_xlabel() in ('Annual percent change (95% CI)', 'Cambio porcentual anual (IC 95%)'):
            ax.set_xlim(-5, 90); ax.set_xticks([0, 20, 40, 60, 80])
    _orig_save(fig, name, lang)


S3_LAW_LABEL_Y = {0.25: 0.12}   # version 14 did the same: the March 2023 marker puts the 0.25 label on the females line


def figS3(lang):
    original = SUPP.law_line
    SUPP.law_line = lambda ax, lang, y=0.97, **kw: FS.law_line(ax, lang, y=S3_LAW_LABEL_Y.get(y, y), **kw)
    try:
        SUPP.figS3(lang)
    finally:
        SUPP.law_line = original


def save_white_legends(fig, name, lang):
    """The March 2023 marker now runs through the upper-left legends of figure 4a and figure S5c; a white,
    borderless legend background keeps the dotted line from crossing the legend text (layout otherwise unchanged)."""
    for ax in fig.axes:
        leg = ax.get_legend()
        if leg is not None:
            leg.set_frame_on(True); fr = leg.get_frame()
            fr.set_facecolor('white'); fr.set_edgecolor('none'); fr.set_alpha(1.0); leg.set_zorder(5)
    _orig_save(fig, name, lang)


def main():
    start = len(FS.QA_LOG)
    print('Law 21.545 marker at x = %.4f (10 March 2023)' % FS.LAW_YEAR)
    MAIN.load_forest = load_forest_strict
    MAIN.save = save_fig1
    try:
        for lang in ('en', 'es'):
            MAIN.fig1(lang)
    finally:
        MAIN.load_forest = _orig_forest
        MAIN.save = _orig_save
    MAIN.save = save_white_legends
    _supp_save = SUPP.save
    SUPP.save = save_white_legends
    try:
        for lang in ('en', 'es'):
            MAIN.fig4(lang)
            SUPP.figS5(lang)
    finally:
        MAIN.save = _orig_save
        SUPP.save = _supp_save
    for lang in ('en', 'es'):
        figS3(lang)
    bad = 0
    for r in FS.QA_LOG[start:]:
        n = len(r['overlaps']) + len(r['out_of_canvas'])
        bad += n
        print(f"QA {r['figure']} [{r['language']}]: {r['width_mm']} x {r['height_mm']} mm; fonts "
              f"{min(r['font_sizes_pt'])}-{max(r['font_sizes_pt'])} pt; overlaps {r['overlaps']}; "
              f"out of canvas {r['out_of_canvas']}")
    FS.write_qa('envA_figures_qa.json')
    return bad


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
