"""Version 16 (30 November 2026): plates re-drawn for the corresponding author's review of 8 November 2026.
English only (the journal files are English); data, scales and layout are those of envío A (build_envA_figures.py).

1. Wording. 'Strict autism' becomes 'autism-specific code' in every label (figures 1b, 1e, 3b, 3c, 4b, 4d and
   appendix figures S3d, S4a, S5b): the REM row that records autism alone, as opposed to the family of pervasive
   developmental disorders. 'Strict hospitalisation' (activity type) is a different term and is unchanged.
   Figure 1e uses the short form 'A05, autism-specific code' and figure S3d a three-line axis label, so that the
   new wording touches neither the Law 21.545 marker nor the panel letter.
2. Figure 1c. The group titles are moved left by the same amount so that the longest one ('Per 100 000 residents,
   age-adjusted') ends where the row labels end, instead of running over the axis and the zero line.

Everything else is inherited: figure 1c REM rows from the autism-specific-code models (model ids still say
strict_autism), Law 21.545 marker at 10 March 2023, white legend backgrounds in figure 4 and S5.

Run next to the version-14 sources (v12_figstyle.py, build_v12_main_figures.py, build_v10_supp_figures.py,
build_envA_figures.py, build_v14_chile_only.py) so that their data paths resolve:
    python3 build_v16_figures.py <output_dir>
Outputs: <output_dir>/figures/en/Figure_{1,3,4,S3,S4,S5}.(png|svg|pdf), Figure_{1,3,4}.tif (RGB, 600 dpi, LZW) and
<output_dir>/qa (150 dpi previews, v16_figures_qa.json).
"""
import sys
from pathlib import Path
import build_envA_figures as ENVA          # registers v12_figstyle as v10_figstyle and loads MAIN and SUPP
import build_v14_chile_only as CHILE
FS, MAIN, SUPP = ENVA.FS, ENVA.MAIN, ENVA.SUPP

RENAME = {
    'A05 strict-autism programme entries': 'A05 entries, autism-specific code',                      # 1b
    'A05 strict-autism entries': 'A05 entries, autism-specific code',                                # 4b, S5b (1e: see BY_FIGURE)
    'Strict-autism entries': 'Entries, autism-specific code',                                        # 3b
    'Strict-autism clinical discharges': 'Clinical discharges, autism-specific code',                # 3b
    'Primary care, strict autism': 'Primary care, autism-specific code',                             # 3c
    'Specialty care, strict autism': 'Specialty care, autism-specific code',                         # 3c
    'A05: strict-autism entries per 100 000\nresident person-years, 2021–24':
        'A05 entries (autism-specific code) per\n100 000 resident person-years, 2021–24',            # 4d
    'A05 strict-autism entries per 100 000\nresidents, WHO age-standardised':
        'A05 entries, autism-specific code,\nper 100 000 residents,\nWHO age-standardised',          # S3d (three lines: clears the panel letter)
    'A05 strict-autism entries (n)': 'A05 entries, autism-specific code (n)',                        # S4a
}
# Figure 1e keeps a label of the former length so that the Law 21.545 marker does not run through the legend text.
BY_FIGURE = {('Figure_1e', 'A05 strict-autism entries'): 'A05, autism-specific code'}
USED = set()
CURRENT = {'figure': None}


def text_v16(en, es, lang):
    if lang != 'en':
        return es
    if CURRENT['figure'] == 'Figure_1' and en == 'A05 strict-autism entries':      # second A05 label of figure 1 = panel e
        USED.add(('Figure_1e', en))
        return BY_FIGURE[('Figure_1e', en)]
    if en in RENAME:
        USED.add(en)
        return RENAME[en]
    assert 'strict autism' not in en.lower() and 'strict-autism' not in en.lower(), ('label not renamed', en)
    return en


def fix_forest_titles(fig):
    """Figure 1c: shift the three group titles left together until the longest ends at the right edge of the row labels."""
    axes = [a for a in fig.axes if a.get_xlabel() == 'Annual percent change (95% CI)']
    assert len(axes) == 1
    ax = axes[0]
    heads = [t for t in ax.texts if t.get_fontweight() == 'bold']
    assert len(heads) == 3, [t.get_text() for t in heads]
    fig.canvas.draw(); r = fig.canvas.get_renderer()
    labels_right = max(l.get_window_extent(r).x1 for l in ax.get_yticklabels() if l.get_text())
    over = max(h.get_window_extent(r).x1 for h in heads) - labels_right
    if over > 0:
        dx = over / ax.get_window_extent(r).width
        for h in heads:
            x, y = h.get_position(); h.set_position((x - dx, y))
        fig.canvas.draw()
    left = min(h.get_window_extent(r).x0 for h in heads)
    spine = ax.get_window_extent(r).x0
    right = max(h.get_window_extent(r).x1 for h in heads)
    assert left > 0.004 * fig.bbox.width and right < spine, (left, right, spine)
    print(f'    1c group titles: shifted {max(over, 0) / fig.dpi * 25.4:.2f} mm left; end {(spine - right) / fig.dpi * 25.4:.2f} mm before the axis')


def save_fig1(fig, name, lang):
    for ax in fig.axes:
        if ax.get_xlabel() == 'Annual percent change (95% CI)':
            ax.set_xlim(-5, 90); ax.set_xticks([0, 20, 40, 60, 80])       # as in envío A
    fix_forest_titles(fig)
    ENVA._orig_save(fig, name, lang)


def main(out_dir):
    out = Path(out_dir).resolve()
    FS.BASE = out; FS.QA = out/'qa'                 # FS.save writes to BASE/figures/<lang> and QA; data paths are unaffected
    MAIN.text = text_v16; SUPP.text = text_v16
    start = len(FS.QA_LOG)
    MAIN.load_forest = ENVA.load_forest_strict; MAIN.save = save_fig1
    CURRENT['figure'] = 'Figure_1'
    MAIN.fig1('en')
    CURRENT['figure'] = None
    MAIN.load_forest = ENVA._orig_forest; MAIN.save = ENVA._orig_save
    MAIN.fig3('en')
    MAIN.save = ENVA.save_white_legends; SUPP.save = ENVA.save_white_legends
    MAIN.fig4('en'); SUPP.figS5('en')
    MAIN.save = ENVA._orig_save; SUPP.save = ENVA._orig_save
    ENVA.figS3('en')
    CHILE.figS4('en')
    missing = (set(RENAME) | set(BY_FIGURE)) - USED
    assert not missing, ('labels not found', missing)
    from PIL import Image
    for k in (1, 3, 4):
        im = Image.open(out/'figures/en'/f'Figure_{k}.png').convert('RGBA')
        bg = Image.new('RGB', im.size, (255, 255, 255)); bg.paste(im, mask=im.split()[3])
        bg.save(out/'figures/en'/f'Figure_{k}.tif', compression='tiff_lzw', dpi=(600, 600))
    bad = 0
    for rec in FS.QA_LOG[start:]:
        bad += len(rec['overlaps']) + len(rec['out_of_canvas'])
        print(f"QA {rec['figure']}: {rec['width_mm']} x {rec['height_mm']} mm; fonts {min(rec['font_sizes_pt'])}-"
              f"{max(rec['font_sizes_pt'])} pt; overlaps {rec['overlaps']}; out of canvas {rec['out_of_canvas']}")
    FS.write_qa('v16_figures_qa.json')
    return bad


if __name__ == '__main__':
    main(sys.argv[1])
