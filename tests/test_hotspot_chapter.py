"""The chapter on the Ñuble–Biobío cluster: its two pages, its code and its small-number rule.

`docs/hotspot.qmd` (English) and `docs/hotspot_es.qmd` (Spanish) are generated from
`docs/study/figuras_hotspot.py` and from the text in `scripts/build_hotspot_chapter.py`. These tests fail
when a page stops matching what the builder would write, when the two languages stop quoting the same
figures, or when a public table of `docs/study/data/hotspot/` breaks the rule of the site: no table pairs a
commune with a count of one to four events, and none lets such a count be recovered by subtraction.

    python scripts/build_hotspot_chapter.py         # regenerate the pages
    python study/pipeline/19_hotspot_analysis.py    # regenerate the public tables
"""
from pathlib import Path
import ast
import importlib.util
import re
import subprocess
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "docs" / "study" / "figuras_hotspot.py"
BUILDER = ROOT / "scripts" / "build_hotspot_chapter.py"
PAGES = {"en": ROOT / "docs" / "hotspot.qmd", "es": ROOT / "docs" / "hotspot_es.qmd"}
DATA = ROOT / "docs" / "study" / "data" / "hotspot"
FIGURES = [f"H{k}" for k in range(1, 9)]
TABLES = [f"H{k}" for k in range(1, 10)]
SMALL = 5


def load_builder():
    spec = importlib.util.spec_from_file_location("build_hotspot_chapter", BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def page_chunks(page):
    """The Python of every ```{python} chunk of a page, keyed by its label."""
    out = {}
    for block in re.findall(r"```\{python\}\n(.*?)```", page.read_text(encoding="utf-8"), re.S):
        label = re.search(r"#\|\s*label:\s*(\S+)", block)
        if label:
            out[label.group(1)] = block
    return out


def module_source(name):
    src = MODULE.read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(src, node)
    raise AssertionError(f"{name} not found in {MODULE.name}")


def normalise(source):
    """Compare the code itself, ignoring the one line a page changes to show the figure."""
    source = re.sub(r"save\(fig, ('Figure_[^']+'), lang(?:, close=False)?\)", r"save(fig, \1, lang)", source)
    source = re.sub(r"\n\s*return fig\b", "", source)
    return [line.rstrip() for line in source.strip().splitlines()]


class PagesCarryTheCode(unittest.TestCase):
    def test_the_pages_are_what_the_builder_writes(self):
        result = subprocess.run([sys.executable, str(BUILDER), "--check"], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_figure_and_table_is_drawn_by_the_code_of_the_module(self):
        for lang, page in PAGES.items():
            chunks = page_chunks(page)
            for fig_id in FIGURES:
                with self.subTest(language=lang, figure=fig_id):
                    chunk = chunks[f"figura-{fig_id.lower()}"]
                    start = chunk.index(f"def fig{fig_id}(lang):")
                    end = chunk.index("\nplt.close(", start)
                    self.assertEqual(normalise(chunk[start:end]), normalise(module_source(f"fig{fig_id}")))
                    self.assertTrue(chunk.rstrip().splitlines()[-1].startswith(f"fig{fig_id}('{lang}')"),
                                    f"the {lang} page does not show its own language for figure {fig_id}")
            for tab_id in TABLES:
                with self.subTest(language=lang, table=tab_id):
                    chunk = chunks[f"tabla-{tab_id.lower()}"]
                    start = chunk.index(f"def tab{tab_id}(lang):")
                    end = chunk.index("\nshow_table(", start)
                    self.assertEqual(normalise(chunk[start:end]), normalise(module_source(f"tab{tab_id}")))

    def test_every_chunk_parses(self):
        for lang, page in PAGES.items():
            blocks = re.findall(r"```\{python\}\n(.*?)```", page.read_text(encoding="utf-8"), re.S)
            self.assertTrue(blocks, f"{page.name} has no Python chunks")
            for i, block in enumerate(blocks, 1):
                with self.subTest(language=lang, chunk=i):
                    ast.parse("\n".join(l for l in block.splitlines() if not l.startswith("#|")))

    def test_both_languages_quote_the_same_figures(self):
        builder = load_builder()
        self.assertEqual(builder.names_quoted("en"), builder.names_quoted("es"))

    def test_the_spanish_text_has_no_dashes_used_as_punctuation(self):
        builder = load_builder()
        prose = "".join(b for b in builder.TEXT["es"] if isinstance(b, str)) + "".join(c[1] for c in builder.CAPTIONS.values())
        self.assertNotIn("—", prose, "the Spanish text uses commas or semicolons instead of dashes")

    def test_every_quoted_figure_exists(self):
        """Needs the analysis stack (geopandas, scipy, matplotlib) because it runs the module."""
        try:
            sys.path.insert(0, str(MODULE.parent))
            spec = importlib.util.spec_from_file_location("figuras_hotspot", MODULE)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except ImportError as exc:                                   # pragma: no cover - minimal environments
            self.skipTest(f"the analysis stack is not installed: {exc}")
        builder = load_builder()
        for lang in ("en", "es"):
            have = set(vars(module.quoted(lang)))
            missing = sorted(set(builder.names_quoted(lang)) - have)
            self.assertEqual(missing, [], f"the {lang} text quotes figures that quoted() does not compute")


class NoCommuneCountOfOneToFour(unittest.TestCase):
    """The rule of the site, checked on the files that are published."""

    def test_no_commune_table_shows_a_small_count(self):
        period = pd.read_csv(DATA / "commune_period.csv")
        small = (period.observed > 0) & (period.observed < SMALL)
        self.assertEqual(int(small.sum()), 0, "commune_period.csv shows counts of one to four events")
        blank = period.observed.isna()
        for col in ("sir", "sir_lo", "sir_hi", "sir_eb"):
            self.assertTrue(period.loc[blank, col].isna().all(), f"{col} is published where the count is blank")

    def test_a_small_half_cannot_be_recovered_from_the_full_window(self):
        period = pd.read_csv(DATA / "commune_period.csv")
        halves = period[period.window.isin(["early", "late"])]
        blanks = halves.assign(blank=halves.observed.isna()).groupby(["cut_comuna", "basis"]).blank.sum()
        self.assertEqual(int((blanks == 1).sum()), 0,
                         "a commune has one blank half next to a published half; the full window gives the blank one away")

    def test_no_table_pairs_a_commune_and_a_year_with_a_count(self):
        counts = {"observed", "count", "n_eligible", "n_eligible_principal", "n_persons"}
        for path in sorted(DATA.glob("*.csv")):
            cols = set(pd.read_csv(path, nrows=0).columns)
            if "cut_comuna" in cols and "year" in cols and "COD_HOSPITAL" not in cols:
                with self.subTest(table=path.name):
                    self.assertEqual(cols & counts, set(), f"{path.name} publishes commune counts by year")

    def test_no_commune_can_be_isolated_from_the_groups(self):
        """A commune count is a linear combination of the published group counts exactly when its indicator
        vector lies in the row space of the membership matrix of the groups."""
        communes = pd.read_csv(DATA / "communes.csv")
        groups = {}
        for unit, g in communes.groupby("unit7"):
            groups[unit] = set(g.cut_comuna)
        composites = {"hotspot": ["hot_nuble", "hot_conce"], "rest_nuble_biobio": ["rest_nuble", "rest_biobio"],
                      "nuble_biobio": ["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio"], "neighbours": ["maule", "araucania"],
                      "outside_nuble_biobio": ["maule", "araucania", "rest_chile"]}
        for name, parts in composites.items():
            groups[name] = set().union(*(groups[p] for p in parts))
        groups["chile"] = set(communes.cut_comuna)
        for region, g in communes.groupby("cut_region"):
            groups[f"region_{region}"] = set(g.cut_comuna)
        for service, g in communes.groupby("health_service"):
            groups[f"hs_{service}"] = set(g.cut_comuna)
        for alt in ("alt_nominal", "alt_early", "alt_late"):
            groups[alt] = set(communes.loc[communes[alt], "cut_comuna"])
        published = set(pd.read_csv(DATA / "units.csv").unit)
        self.assertEqual({k for k in groups if not k.startswith("region_")} - published, set(), "a group of this test is not a published unit")
        self.assertEqual(len(groups), len(published), "the published units and the groups rebuilt here differ in number")
        order = sorted(communes.cut_comuna)
        index = {c: i for i, c in enumerate(order)}
        matrix = np.zeros((len(groups), len(order)))
        for k, members in enumerate(groups.values()):
            matrix[k, [index[c] for c in members]] = 1.0
        projector = np.linalg.pinv(matrix) @ matrix
        isolated = [c for c, i in index.items() if abs(projector[i, i] - 1.0) < 1e-8]
        self.assertEqual(isolated, [], "the counts of these communes can be recovered from the published groups")
        self.assertGreaterEqual(min(len(m) for m in groups.values()), 2, "a published unit is a single commune")

    def test_the_checks_of_the_analysis_module_hold(self):
        controls = pd.read_csv(DATA / "controls.csv")
        failed = controls.loc[~controls.match.astype(bool), "control"].tolist()
        self.assertEqual(failed, [], "these checks of 19_hotspot_analysis.py do not hold")
        self.assertTrue(controls.note_es.notna().all(), "a check has no Spanish description")


if __name__ == "__main__":
    unittest.main()
