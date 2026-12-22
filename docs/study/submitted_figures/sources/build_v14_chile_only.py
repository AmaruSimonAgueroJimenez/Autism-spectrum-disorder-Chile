"""Version 14 (12 October 2026): Figure 3 and appendix figure S4 re-drawn unchanged from version 12.

Both plates are Chile only (REM community pathway; REM reporting detail) and have no Brazilian or
Mexican counterpart. They are re-drawn with the version-12 functions (build_v12_main_figures.fig3 and
build_v10_supp_figures.figS4) only so that the Law 21.545 marker sits at its publication date
(10 March 2023), which the version-14 style modules now encode; data, scales, labels and layout are
the version-12 ones. The scripts' __main__ blocks are not run, so no other plate is touched.

v10_figstyle.py still asserts the version-10 folder name, so it cannot be imported inside version14;
v12_figstyle.py is the same module (identical helpers, LAW_YEAR, TIDY/DATA paths and save()) with the
version-14 folder check, and is registered under the v10 name before build_v10_supp_figures (and the
build_v10_main_figures helpers it imports) are loaded.

Only adaptation: moving the marker from October to March 2023 places two of its 'Law 21.545 (context)'
text labels in figure S4 on data (panel a: the stable-panel line; panel d, Spanish: the legend). Those two
labels are lowered (axes height 0.30 -> 0.22 in panel a, 0.96 -> 0.40 in panel d) by wrapping law_line
for the figS4 call only; the marker line itself, every series and every other label are as in version 12.

Outputs: figures/en|es/Figure_3.(png|svg|pdf), Figure_S4.(png|svg|pdf) and the 150 dpi previews in
technical/qa. Run: python3 build_v14_chile_only.py
"""
import sys
import v12_figstyle as FS
sys.modules.setdefault('v10_figstyle', FS)
assert sys.modules['v10_figstyle'] is FS, 'v10_figstyle was imported before the alias'
import build_v12_main_figures as MAIN
import build_v10_supp_figures as SUPP

S4_LAW_LABEL_Y = {0.30: 0.22, 0.96: 0.40}   # version-12 label height -> version-14 label height (figure S4)


def _s4_law_line(ax, lang, y=0.97, **kw):
    return FS.law_line(ax, lang, y=S4_LAW_LABEL_Y.get(y, y), **kw)


def figS4(lang):
    original = SUPP.law_line
    SUPP.law_line = _s4_law_line
    try:
        SUPP.figS4(lang)
    finally:
        SUPP.law_line = original


def main():
    start = len(FS.QA_LOG)
    for lang in ('en', 'es'):
        MAIN.fig3(lang)
        figS4(lang)
    bad = 0
    for r in FS.QA_LOG[start:]:
        n = len(r['overlaps']) + len(r['out_of_canvas'])
        bad += n
        print(f"QA {r['figure']} [{r['language']}]: {r['width_mm']} x {r['height_mm']} mm; fonts "
              f"{min(r['font_sizes_pt'])}-{max(r['font_sizes_pt'])} pt; overlaps {len(r['overlaps'])}; "
              f"out of canvas {len(r['out_of_canvas'])}")
    print(f'Law 21.545 marker at x = {FS.LAW_YEAR:.4f} (10 March 2023)')
    return bad


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
