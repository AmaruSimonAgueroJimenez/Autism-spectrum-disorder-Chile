# Figures of the submitted manuscript

This folder holds the scripts that drew the figures of the submitted manuscript, the small tables they need that
are not elsewhere in the repository, and a runner that rebuilds the figures from the public tables in
`docs/study/data/`.

`docs/study/figuras_principales.py` and `docs/study/figuras_suplementarias.py` draw the same panels as they stood in
version 10 of the manuscript. The submitted figures carry later changes:

- Figure 1: 95% intervals in panels d and f; the programme rows of panel c come from the models of the
  autism-specific code; the group titles of panel c are moved left.
- Figures 1, 3, 4, S3, S4 and S5: the Law 21.545 marker sits at its publication date, 10 March 2023, and the labels
  say "autism-specific code".
- Figure S1: the wording of one node.

## Contents

| Path | What it is |
|---|---|
| `run.py` | Rebuilds the two interval tables and the figures from the public tables |
| `sources/v12_figstyle.py`, `sources/v10_overlap_qa.py` | Style, export and layout checks shared by the figure scripts |
| `sources/build_v12_main_figures.py` | Figures 1 to 4 |
| `sources/build_v10_supp_figures.py`, `sources/build_v10_main_figures.py` | Appendix figures S2 to S5 and S7 to S9, and the loaders they share with the main figures |
| `sources/build_v14_chile_only.py`, `sources/build_envA_figures.py`, `sources/build_v16_figures.py` | The corrections applied on top, in that order; the last one writes the submitted figures 1, 3, 4, S3, S4 and S5 |
| `sources/build_v16_figS1.py` | Appendix figure S1 |
| `sources/tabulate_fold_change_intervals.py` | Fold changes with 95% intervals |
| `data/f80_f89_fold_changes.csv` | Fold change between 2019 and 2024 of each F80–F89 category, with its 95% interval and its ratio to autism (figure 1d, results, appendix) |
| `data/grd_age_change_intervals.csv` | Change between 2019 and 2024 by age group, with its 95% interval (figure 1f) |
| `data/flow_survey_source_audit.json`, `data/flow_p2_age_source_audit.json` | Count audits read by figure S1 |

The scripts are the files that ran. Two comment lines were edited, one that named a journal and one that named a
folder; no statement was changed.

## Rebuild

```sh
python3 docs/study/submitted_figures/run.py          # tables, figures 1-4, S1-S5, S8, S9
python3 docs/study/submitted_figures/run.py --main   # tables and figures 1-4 only
```

The scripts expect the folder layout of the build in which they ran, which is not versioned. The runner recreates
it in `_build/` from the public tables, runs the scripts unchanged and writes the plates to `out/figures/en/` (PNG
at 600 dpi, SVG and PDF) with previews and QA records in `out/qa/`. Both folders are ignored by git. It needs
numpy, pandas, matplotlib and Pillow.

## What was checked

Checked on 22 December 2026 with Python 3.13 and Matplotlib 3.11.2, against the submitted plates:

- Both interval tables are rebuilt identically from the public tables.
- Figures 1 and 3 are pixel-identical.
- Figure 4 is identical except for the stacking order of overlapping markers in panel d (0.02% of the pixels),
  because the public commune extract lists the communes in another order.
- Figure 2 uses the same code and tables. The submitted plate was rendered with Matplotlib 3.10.9; with 3.11.2 the
  marks coincide and the text is rasterised slightly differently.
- Appendix figures S1 to S5, S8 and S9 are drawn without error. They were not compared with the submitted appendix.

## The commune-level table

Figure 4d and figure S7 were drawn from the commune-level analytic table, which contains small cells and is not
published. `docs/study/data/communes_public.csv` is its public extract, without commune identifiers and with
counts of 1 to 4 masked. It holds the communes that figure 4d displays, and the runner feeds it to the script under
the file name the script reads. Figures S6 (commune polygons) and S7 (complete commune table) are not built here;
`docs/study/figuras_suplementarias.py` draws their public versions.
