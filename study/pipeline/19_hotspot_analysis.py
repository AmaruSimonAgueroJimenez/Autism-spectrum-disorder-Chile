#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""19_hotspot_analysis.py — step 19 of the study pipeline: the Ñuble–Biobío hotspot, in time and territory.

The study found a cluster of twelve communes of the Ñuble and Biobío regions with a high age–sex
standardised ratio of hospital episodes carrying an eligible F84 code (module 15b, Figure S6). This module
asks the follow-up question: recording rose everywhere, so did the cluster rise more than the country and
more than the territory around it, and where are its episodes recorded? Ñuble and Biobío are treated as one
territory throughout: Ñuble was a province of Biobío until September 2018, the two share referral hospitals
and historical series exist only for the combined territory.

Everything here is descriptive and ecological. Counts are administrative recognition, never prevalence or
incidence. The cluster was selected on the outcome it is then followed on, so its trend is read next to
units that were not selected that way (regions and health services) and next to clusters redefined on the
early and the late half of the window.

Inputs (all inside the repository; the data disk is not needed):
  study/outputs/tidy/hotspot_grd_*.csv, hotspot_deis_*.csv, hotspot_establishments.csv,
  hotspot_comuna_health_service.csv                      written by 18_hotspot_extract.py
  study/outputs/tidy/spatial_lisa.csv                    published cluster (module 15b), which defines the hotspot
  study/outputs/tidy/comuna_crosswalk.csv, grd_fixed_panel_hospitals.csv, grd_hospital_year.csv
  study/outputs/tidy/rem_pathway_tidy.csv, rem_establishment_year.csv, fonasa_beneficiaries_comuna_year.csv
  data/censo_proyecciones_ano_edad_genero.parquet        INE projections, 2017 census base, 2002–2035
  data/comunas.shp                                        commune polygons

Territorial units:
  seven exclusive units   hot_nuble, hot_conce (the cluster by region), rest_nuble, rest_biobio, maule,
                          araucania, rest_chile; every commune belongs to exactly one
  composites              hotspot, rest_nuble_biobio, nuble_biobio, neighbours, outside_nuble_biobio, chile
  not selected on outcome the 16 regions and the 29 health services
  alternative clusters    alt_nominal (published High–High at pseudo-p ≤ 0.05 without the multiplicity
                          threshold), alt_early and alt_late (High–High of 2019–2021 and of 2022–2024)

Standardisation. For each indicator the expected count of a commune and year applies the national rates of
that same year, by sex and five-year age group, to the commune's denominator, and is rescaled so that the
national expected count equals the national observed count of the year. Three denominators are used:
residents (INE), FONASA beneficiaries, and all GRD episodes of residents (utilisation). The standardised
ratio (observed over expected) of the country is therefore 1 in every year, and a unit that follows the
national relative trend has a flat ratio; a rising ratio means the unit rose faster than the country.

Decomposition. With E_res the expected count from residents, E_ep the expected count from the national
share of episodes carrying the code by age band and sex, and E_h the expected count from the share observed
in each hospital by age band and sex, the ratio per resident factors exactly as
    O / E_res = (E_ep / E_res) × (E_h / E_ep) × (O / E_h)
that is, use of the reporting network × recording level of the hospitals used × what remains for residents
within those hospitals. The middle term cannot separate coding practice from case mix or from the population
a hospital serves.

Disclosure rule (the rule of the site). No published table pairs a commune with a count of one to four
events, and none lets such a count be recovered by subtraction: commune counts by year are not written at
all, commune counts by window are blanked in both halves of the window when either half is small, and a
control checks that no single commune is a linear combination of the published groups of communes. Tables
of groups of communes, health services, regions and hospitals carry complete counts, as elsewhere on the
site. Episode-level rows never leave study/outputs/ (ignored by git).

Outputs (docs/study/data/hotspot/, tracked by git):
  units.csv, communes.csv, unit_year.csv, unit_year_agesex.csv, commune_period.csv, commune_year_local.csv,
  moran.csv, models.csv, decomposition.csv, within_hospital.csv, hospital_year.csv, hospital_quarter.csv,
  flows.csv, profile.csv, rem_unit_year.csv, deis_unit_year.csv, geometry.geojson, geometry_chile.geojson,
  hospitals_points.csv, controls.csv, facts.json, README.md

Usage: python3 study/pipeline/19_hotspot_analysis.py [--permutations 999] [--skip-spatial]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
REPO = STUDY.parent
TIDY = STUDY / "outputs" / "tidy"
PUBLIC = REPO / "docs" / "study" / "data" / "hotspot"
sys.path.insert(0, str(REPO / "scripts"))
from epi_helpers import AGE_GROUPS, REGION_NAMES, REGION_ORDER, empirical_bayes_ratio, load_population, poisson_limits  # noqa: E402

MODULE = "19_hotspot_analysis"
SCRIPT = "study/pipeline/19_hotspot_analysis.py"
SEED = 20260905            # same seed as module 15b
PERMUTATIONS = 999
FDR_Q = 0.05
SMALL = 5                  # a commune count of one to four events is never published
YEARS_GRD = list(range(2019, 2025))
YEARS_REM = list(range(2021, 2026))
YEARS_DEIS = list(range(2002, 2025))
EARLY, LATE = [2019, 2020, 2021], [2022, 2023, 2024]
ZONE_REGIONS = [7, 16, 8, 9]
ALBERS = "+proj=aea +lat_1=-20 +lat_2=-52 +lat_0=-36 +lon_0=-71 +datum=WGS84 +units=m +no_defs"
CONTINENTAL_BOX = (-76.5, -56.6, -66.0, -17.3)
NON_CONTINENTAL = [5104, 5201, 12201, 12202]
NAME_FIX = {"Los Angeles": "Los Ángeles", "Pitrufquen": "Pitrufquén"}
SERVICE_FIX = {"Del Maule": "Maule", "Del Libertador B.O'Higgins": "O'Higgins", "Del Reloncaví": "Reloncaví", "Los Rios": "Los Ríos"}
# Three communes are grouped with a health service of their own region. Navidad and Rapa Nui depend on a
# service based in another region (Valparaíso San Antonio and Metropolitano Oriente) and Antártica has no
# establishment; left as catalogued, each could be isolated by subtracting the health-service table from the
# regional table the site already publishes.
SERVICE_OF_OWN_REGION = {6205: "O'Higgins", 5201: "Valparaíso San Antonio", 12202: "Magallanes"}
AGE_BANDS = ["0-4", "5-9", "10-14", "15-19", "20-29", "30-44", "45-64", "65+"]
DEIS_BANDS = ["0-9", "10-19", "20-39", "40-59", "60+"]

UNIT7 = ["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio", "maule", "araucania", "rest_chile"]
COMPOSITES = {
    "hotspot": ["hot_nuble", "hot_conce"],
    "rest_nuble_biobio": ["rest_nuble", "rest_biobio"],
    "nuble_biobio": ["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio"],
    "neighbours": ["maule", "araucania"],
    "outside_nuble_biobio": ["maule", "araucania", "rest_chile"],
    "chile": UNIT7,
}
UNIT_LABELS = {
    "hot_nuble": ("Cluster in Ñuble", "Conglomerado en Ñuble"),
    "hot_conce": ("Cluster in Greater Concepción", "Conglomerado en el Gran Concepción"),
    "rest_nuble": ("Rest of Ñuble", "Resto de Ñuble"),
    "rest_biobio": ("Rest of Biobío", "Resto de Biobío"),
    "maule": ("Maule", "Maule"),
    "araucania": ("La Araucanía", "La Araucanía"),
    "rest_chile": ("Rest of Chile", "Resto de Chile"),
    "hotspot": ("Cluster (12 communes)", "Conglomerado (12 comunas)"),
    "rest_nuble_biobio": ("Rest of Ñuble–Biobío", "Resto de Ñuble–Biobío"),
    "nuble_biobio": ("Ñuble–Biobío", "Ñuble–Biobío"),
    "neighbours": ("Maule and La Araucanía", "Maule y La Araucanía"),
    "outside_nuble_biobio": ("Chile outside Ñuble–Biobío", "Chile fuera de Ñuble–Biobío"),
    "chile": ("Chile", "Chile"),
    "alt_nominal": ("Published High–High at p ≤ 0.05", "Alto–Alto publicado con p ≤ 0,05"),
    "alt_early": ("High–High of 2019–2021", "Alto–Alto de 2019–2021"),
    "alt_late": ("High–High of 2022–2024", "Alto–Alto de 2022–2024"),
}
T0 = time.time()


def log(msg: str) -> None:
    print(f"[{time.time() - T0:7.1f}s] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------
WRITTEN: dict[str, tuple[list[str], int]] = {}      # public table -> (columns, rows), for the data dictionary


def write_csv(df: pd.DataFrame, name: str) -> Path:
    PUBLIC.mkdir(parents=True, exist_ok=True)
    path = PUBLIC / name
    WRITTEN[name] = (list(df.columns), len(df))
    fd, tmp = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    try:
        df.to_csv(tmp, index=False, float_format="%.8g")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    log(f"wrote {name} ({len(df):,} rows)")
    return path


def sir_frame(observed, expected) -> pd.DataFrame:
    """Standardised ratio with exact Poisson limits, conditional on the expected count."""
    observed = np.asarray(observed, dtype=float)
    expected = np.asarray(expected, dtype=float)
    lo, hi = poisson_limits(observed)
    with np.errstate(divide="ignore", invalid="ignore"):
        return pd.DataFrame({"sir": np.where(expected > 0, observed / expected, np.nan),
                             "sir_lo": np.where(expected > 0, lo / expected, np.nan),
                             "sir_hi": np.where(expected > 0, hi / expected, np.nan)})


def mask_commune_windows(period: pd.DataFrame, dependent: list[str]) -> pd.DataFrame:
    """Disclosure rule for the commune table by window (rows: commune × window × basis).

    A count of one to four events is blanked together with everything computed from it. The full window is
    the sum of its two halves, so when either half is small both halves are blanked: otherwise the small
    half could be recovered by subtraction from the full window, which the site already publishes.
    `small_cell` marks every blanked row; it does not say which half was the small one."""
    out = period.copy()
    small = (out.observed > 0) & (out.observed < SMALL)
    half_small = set(out.loc[small & out.window.isin(["early", "late"]), "cut_comuna"])
    blank = small | (out.window.isin(["early", "late"]) & out.cut_comuna.isin(half_small))
    out["small_cell"] = blank
    for col in ["observed"] + dependent:
        out[col] = out[col].astype(float)
        out.loc[blank, col] = np.nan
    return out


def isolated_communes(units: pd.DataFrame, communes: list[int]) -> list[int]:
    """Communes whose counts could be recovered exactly from the published groups of communes.

    Each unit is a row of a 0/1 membership matrix M (units × communes). The count of a commune is a linear
    combination of unit counts exactly when its indicator vector lies in the row space of M, that is, when
    the projector onto that row space leaves it unchanged."""
    index = {c: i for i, c in enumerate(communes)}
    names = sorted(units.unit.unique())
    M = np.zeros((len(names), len(communes)))
    for k, name in enumerate(names):
        M[k, [index[c] for c in units.loc[units.unit == name, "cut_comuna"]]] = 1.0
    projector = np.linalg.pinv(M) @ M
    return [c for c, i in index.items() if abs(projector[i, i] - 1.0) < 1e-8]


class Controls:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, name, expected, observed, note="", tol=0.0, es=""):
        """Record a check: `note` says in English what it verifies and `es` says it in Spanish."""
        ok = True if expected is None else abs(float(expected) - float(observed)) <= tol
        self.rows.append({"control": name, "expected": expected, "observed": observed, "match": bool(ok), "note": note, "note_es": es})
        if not ok:
            log(f"  CONTROL MISMATCH {name}: expected {expected}, observed {observed} ({note})")

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows)


CTL = Controls()


# ---------------------------------------------------------------------------
# Geography, units and population
# ---------------------------------------------------------------------------
def load_definition() -> dict:
    xw = pd.read_csv(TIDY / "comuna_crosswalk.csv")
    xw["cut_comuna"] = xw.cut_comuna.astype(int)
    xw["cut_region"] = xw.cut_region.astype(int)
    xw["name"] = xw.comuna_name_ine.replace(NAME_FIX)
    xw["region"] = xw.cut_region.map(REGION_NAMES)
    lisa = pd.read_csv(TIDY / "spatial_lisa.csv")
    pub = lisa[(lisa.indicator == "grd_episodes") & (lisa.variant == "sin_rett") & (lisa.value_type == "sir_eb") &
               (lisa.weights == "queen")].copy()
    assert len(pub) == 342, len(pub)
    hot = sorted(pub.loc[pub.lisa_class == "HH", "cut_comuna"].astype(int))
    assert len(hot) == 12 and all(c // 1000 in (8, 16) for c in hot), hot
    nominal = sorted(pub.loc[(pub.lisa_quadrant == "HH") & (pub.lisa_p_sim <= 0.05) &
                             pub.cut_region.isin([8, 16]), "cut_comuna"].astype(int))
    service = pd.read_csv(TIDY / "hotspot_comuna_health_service.csv")
    service["health_service"] = service.health_service.str.replace("Servicio de Salud ", "", regex=False).replace(SERVICE_FIX)
    xw = xw.merge(service[["cut_comuna", "health_service"]], on="cut_comuna", how="left")
    xw["health_service"] = xw.cut_comuna.map(SERVICE_OF_OWN_REGION).fillna(xw.health_service)
    assert xw.health_service.notna().all() and xw.health_service.nunique() == 29, xw.health_service.nunique()
    assert (xw.groupby("health_service").cut_region.nunique() == 1).all(), "a health-service unit spans two regions"

    def unit7(c: int) -> str:
        r = c // 1000
        if c in hot:
            return "hot_nuble" if r == 16 else "hot_conce"
        return {16: "rest_nuble", 8: "rest_biobio", 7: "maule", 9: "araucania"}.get(r, "rest_chile")

    xw["unit7"] = xw.cut_comuna.map(unit7)
    xw = xw.merge(pub[["cut_comuna", "lisa_class", "lisa_quadrant", "lisa_p_sim", "gi_class", "gi_z", "sir_eb", "observed", "expected"]]
                  .rename(columns={"lisa_class": "published_lisa_class", "lisa_quadrant": "published_quadrant",
                                   "lisa_p_sim": "published_p", "gi_class": "published_gi_class", "gi_z": "published_gi_z",
                                   "sir_eb": "published_sir_eb", "observed": "published_observed",
                                   "expected": "published_expected"}), on="cut_comuna", how="left")
    CTL.add("published_cluster_communes", 12, len(hot), "High–High communes of spatial_lisa.csv (GRD episodes, without Rett, EB ratio, queen)",
            es="comunas Alto–Alto de spatial_lisa.csv (episodios GRD, sin Rett, razón EB, contigüidad reina)")
    CTL.add("published_cluster_in_nuble", 7, sum(c // 1000 == 16 for c in hot), "cluster communes in Ñuble", es="comunas del conglomerado en Ñuble")
    return dict(xw=xw, hot=hot, nominal=nominal, published=pub)


def build_units(defn: dict, alt: dict[str, list[int]] | None = None) -> pd.DataFrame:
    """Long membership table unit → commune. A commune belongs to several units of different types."""
    xw = defn["xw"]
    rows = []
    for u in UNIT7:
        for c in xw.loc[xw.unit7 == u, "cut_comuna"]:
            rows.append(("exclusive", u, c))
    for u, parts in COMPOSITES.items():
        for c in xw.loc[xw.unit7.isin(parts), "cut_comuna"]:
            rows.append(("composite", u, c))
    for r in REGION_ORDER:
        for c in xw.loc[xw.cut_region == r, "cut_comuna"]:
            rows.append(("region", f"region_{r:02d}", c))
    for hs, g in xw.dropna(subset=["health_service"]).groupby("health_service"):
        for c in g.cut_comuna:
            rows.append(("health_service", "hs_" + hs, c))
    for c in defn["nominal"]:
        rows.append(("alternative", "alt_nominal", c))
    for name, communes in (alt or {}).items():
        for c in communes:
            rows.append(("alternative", name, c))
    return pd.DataFrame(rows, columns=["unit_type", "unit", "cut_comuna"])


def unit_catalogue(units: pd.DataFrame, defn: dict, pop_total: pd.DataFrame) -> pd.DataFrame:
    xw = defn["xw"].set_index("cut_comuna")
    p24 = pop_total[pop_total.year == 2024].set_index("cut_comuna").population
    rows = []
    for (utype, unit), g in units.groupby(["unit_type", "unit"], sort=False):
        if unit in UNIT_LABELS:
            en, es = UNIT_LABELS[unit]
        elif utype == "region":
            es = REGION_NAMES[int(unit.split("_")[1])]
            en = "Metropolitan" if es == "Metropolitana" else es          # as on the English pages of the site
        else:
            en = es = unit[3:]                              # health service
        regions = sorted(set(xw.cut_region.reindex(g.cut_comuna)))
        rows.append({"unit": unit, "unit_type": utype, "label_en": en, "label_es": es, "n_communes": len(g),
                     "population_2024": int(p24.reindex(g.cut_comuna).sum()),
                     "in_zone": bool(set(regions) <= set(ZONE_REGIONS)), "regions": "|".join(str(r) for r in regions)})
    return pd.DataFrame(rows)


def aggregate_units(commune_year: pd.DataFrame, units: pd.DataFrame, value_cols: list[str], keys: list[str]) -> pd.DataFrame:
    merged = units.merge(commune_year, on="cut_comuna", how="inner")
    return merged.groupby(["unit_type", "unit"] + keys, sort=False)[value_cols].sum().reset_index()


# ---------------------------------------------------------------------------
# Indirect standardisation
# ---------------------------------------------------------------------------
def indirect(counts: pd.DataFrame, denom: pd.DataFrame, value: str, by: list[str], universe: list[int],
             years: list[int], rescale: bool = True, pooled_reference: bool = False) -> pd.DataFrame:
    """Expected counts by commune and year under national stratum-specific rates.

    `counts` and `denom` are long tables with year, cut_comuna and the strata in `by`. Events of linked
    communes whose stratum has no denominator (unknown age or sex) enter the observed count and are
    spread by the yearly rescaling. With `pooled_reference` the rates are those of the whole window, so the
    expected count follows the denominator only: it is the base of annual-change models, not a ratio to
    the country of the same year."""
    c = counts[(counts.cut_comuna > 0) & counts.year.isin(years)]
    d = denom[(denom.cut_comuna > 0) & denom.year.isin(years)]
    ref_keys = by if pooled_reference else ["year"] + by
    num = c.groupby(ref_keys, observed=True)[value].sum()
    den = d.groupby(ref_keys, observed=True)["denom"].sum()
    rate = (num.reindex(den.index).fillna(0.0) / den).rename("ref")
    e = d.join(rate, on=ref_keys)
    e["expected"] = e["denom"] * e.ref.fillna(0.0)
    grid = pd.MultiIndex.from_product([years, universe], names=["year", "cut_comuna"])
    out = pd.DataFrame(index=grid)
    out["expected"] = e.groupby(["year", "cut_comuna"]).expected.sum()
    out["denom"] = e.groupby(["year", "cut_comuna"])["denom"].sum()
    out["observed"] = c.groupby(["year", "cut_comuna"])[value].sum()
    out = out.fillna(0.0).reset_index()
    if rescale and not pooled_reference:
        tot = out.groupby("year")[["observed", "expected"]].sum()
        factor = (tot.observed / tot.expected.where(tot.expected > 0)).fillna(1.0)
        out["expected"] = out.expected * out.year.map(factor)
    return out


# ---------------------------------------------------------------------------
# GRD: commune × year observed and expected
# ---------------------------------------------------------------------------
def load_grd() -> dict:
    f84 = pd.read_csv(TIDY / "hotspot_grd_f84_cells.csv")
    allc = pd.read_csv(TIDY / "hotspot_grd_all_cells.csv")
    pers = pd.read_csv(TIDY / "hotspot_grd_persons_cells.csv")
    flow = pd.read_csv(TIDY / "hotspot_grd_flow_cells.csv", dtype={"COD_HOSPITAL": str})
    month = pd.read_csv(TIDY / "hotspot_grd_monthly_cells.csv", dtype={"COD_HOSPITAL": str})
    prof = pd.read_csv(TIDY / "hotspot_grd_profile_cells.csv", dtype={"level": str})
    for d in (f84, allc):
        d["fixed65"] = d.fixed65.astype(str).str.lower().eq("true")
    CTL.add("grd_eligible_total", 25323, int(f84.n_eligible.sum()), "eligible episodes 2019–2024 (appendix: 25 323)",
            es="episodios elegibles 2019–2024 (apéndice: 25 323)")
    CTL.add("grd_eligible_linked", 25321, int(f84.loc[f84.cut_comuna > 0, "n_eligible"].sum()),
            "eligible episodes assigned to a commune of residence (appendix: 25 321)",
            es="episodios elegibles asignados a una comuna de residencia (apéndice: 25 321)")
    return dict(f84=f84, all=allc, persons=pers, flow=flow, month=month, profile=prof)


GRD_INDICATORS = {
    # name: (numerator column, filter on activity, filter on fixed65)
    "grd_eligible": ("n_eligible", None, None),
    "grd_fixed65": ("n_eligible", None, True),
    "grd_principal": ("n_eligible_principal", None, None),
    "grd_hospitalisation": ("n_eligible", "hospitalisation", None),
    "grd_cma": ("n_eligible", "cma", None),
    "grd_family": ("n_family", None, None),
}


def select_cells(df: pd.DataFrame, activity, fixed) -> pd.DataFrame:
    out = df
    if activity is not None:
        out = out[out.activity == activity]
    if fixed is not None:
        out = out[out.fixed65 == fixed]
    return out


def grd_commune_year(grd: dict, pop: pd.DataFrame, fonasa: pd.DataFrame, universe: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Commune × year × indicator: observed and expected under each denominator; and the strata table."""
    strata = ["sex", "age_group"]
    pop_d = pop[pop.year.isin(YEARS_GRD)].rename(columns={"population": "denom"})[["year", "cut_comuna"] + strata + ["denom"]]
    fon_d = fonasa[fonasa.year.isin(YEARS_GRD)].rename(columns={"beneficiaries": "denom"})[["year", "cut_comuna"] + strata + ["denom"]]
    rows, cells = [], []
    for name, (col, activity, fixed) in GRD_INDICATORS.items():
        num = select_cells(grd["f84"], activity, fixed).groupby(["year", "cut_comuna"] + strata, observed=True)[col].sum().rename("count").reset_index()
        epi = (select_cells(grd["all"], activity, fixed).groupby(["year", "cut_comuna"] + strata, observed=True).n_episodes.sum()
               .rename("denom").reset_index())
        res = indirect(num, pop_d, "count", strata, universe, YEARS_GRD)
        fix = indirect(num, pop_d, "count", strata, universe, YEARS_GRD, pooled_reference=True)
        fon = indirect(num, fon_d, "count", strata, universe, YEARS_GRD)
        ep = indirect(num, epi, "count", strata, universe, YEARS_GRD)
        out = res.rename(columns={"expected": "exp_resident", "denom": "population"})
        out["exp_resident_fixed"] = fix.expected.values
        out["exp_fonasa"] = fon.expected.values
        out["fonasa"] = fon["denom"].values
        out["exp_episode"] = ep.expected.values
        out["episodes"] = ep["denom"].values
        out["indicator"] = name
        rows.append(out)
        c = num[num.cut_comuna > 0].merge(epi.rename(columns={"denom": "episodes"}), on=["year", "cut_comuna"] + strata, how="outer")
        c["indicator"] = name
        cells.append(c)
    # persons: each valid identifier once per year, at its first eligible episode
    pnum = grd["persons"].rename(columns={"n_persons": "count"})
    res = indirect(pnum, pop_d, "count", strata, universe, YEARS_GRD)
    fix = indirect(pnum, pop_d, "count", strata, universe, YEARS_GRD, pooled_reference=True)
    fon = indirect(pnum, fon_d, "count", strata, universe, YEARS_GRD)
    out = res.rename(columns={"expected": "exp_resident", "denom": "population"})
    out["exp_resident_fixed"] = fix.expected.values
    out["exp_fonasa"] = fon.expected.values
    out["fonasa"] = fon["denom"].values
    out["exp_episode"] = np.nan
    out["episodes"] = np.nan
    out["indicator"] = "grd_persons"
    rows.append(out)
    c = pnum[pnum.cut_comuna > 0][["year", "cut_comuna"] + strata + ["count"]].copy()
    c["episodes"] = np.nan
    c["indicator"] = "grd_persons"
    cells.append(c)
    return pd.concat(rows, ignore_index=True), pd.concat(cells, ignore_index=True)


def hospital_expected(flow: pd.DataFrame, universe: list[int]) -> pd.DataFrame:
    """Commune × year: expected eligible episodes from the national share by age band and sex (E_ep) and from
    the share of each hospital by age band and sex (E_h); both use every episode of the flow table."""
    f = flow[flow.year.isin(YEARS_GRD)].copy()
    nat = f.groupby(["year", "age_band", "sex"], observed=True)[["n_eligible", "n_episodes"]].sum()
    nat["r_nat"] = nat.n_eligible / nat.n_episodes
    hosp = f.groupby(["year", "COD_HOSPITAL", "age_band", "sex"], observed=True)[["n_eligible", "n_episodes"]].sum()
    hosp["r_hosp"] = hosp.n_eligible / hosp.n_episodes
    f = f.join(nat.r_nat, on=["year", "age_band", "sex"]).join(hosp.r_hosp, on=["year", "COD_HOSPITAL", "age_band", "sex"])
    f["exp_episode_band"] = f.n_episodes * f.r_nat
    f["exp_hospital"] = f.n_episodes * f.r_hosp
    out = f[f.cut_comuna > 0].groupby(["year", "cut_comuna"])[["n_eligible", "exp_episode_band", "exp_hospital"]].sum()
    grid = pd.MultiIndex.from_product([YEARS_GRD, universe], names=["year", "cut_comuna"])
    return out.reindex(grid).fillna(0.0).reset_index().rename(columns={"n_eligible": "observed_flow"})


# ---------------------------------------------------------------------------
# Spatial statistics by window
# ---------------------------------------------------------------------------
def load_shapes():
    import geopandas as gpd
    from shapely.geometry import box
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        shp = gpd.read_file(REPO / "data" / "comunas.shp")
    shp = shp.loc[shp.cod_comuna > 0, ["cod_comuna", "geometry"]].rename(columns={"cod_comuna": "cut_comuna"})
    shp = shp.to_crs(4326)
    shp["geometry"] = shp.geometry.make_valid()
    shp["geometry"] = shp.geometry.intersection(box(*CONTINENTAL_BOX))
    shp = shp[~shp.geometry.is_empty].copy().to_crs(ALBERS)
    shp["cut_comuna"] = shp.cut_comuna.astype(int)
    return shp.dissolve(by="cut_comuna", as_index=False)


def spatial_weights(shapes):
    import libpysal
    cont = shapes[~shapes.cut_comuna.isin(NON_CONTINENTAL)].sort_values("cut_comuna").reset_index(drop=True)
    wq = libpysal.weights.Queen.from_dataframe(cont, use_index=False)
    islands = list(wq.islands)
    if islands:
        wk1 = libpysal.weights.KNN.from_dataframe(cont, k=1, use_index=False)
        wq = libpysal.weights.attach_islands(wq, wk1)
    wq.transform = "r"
    CTL.add("spatial_graph_communes", 342, len(cont), "communes in the queen contiguity graph (module 15b: 342)",
            es="comunas en el grafo de contigüidad reina (módulo 15b: 342)")
    CTL.add("spatial_graph_islands", 4, len(islands), "communes without a queen neighbour, attached to their nearest neighbour",
            es="comunas sin vecina por contigüidad reina, unidas a su vecina más cercana")
    return cont.cut_comuna.tolist(), wq


def bh_reject(pvals: np.ndarray) -> tuple[np.ndarray, float]:
    from statsmodels.stats.multitest import multipletests
    rej, _, _, _ = multipletests(pvals, alpha=FDR_Q, method="fdr_bh")
    return rej, (float(np.max(pvals[rej])) if rej.any() else 0.0)


def local_statistics(values: pd.Series, order: list[int], w, permutations: int) -> tuple[pd.DataFrame, dict]:
    import esda
    x = values.reindex(order).astype(float).to_numpy()
    x = np.where(np.isfinite(x), x, np.nanmean(x))
    np.random.seed(SEED)
    mg = esda.Moran(x, w, permutations=permutations)
    lm = esda.Moran_Local(x, w, permutations=permutations, seed=SEED)
    quadrant = np.array([{1: "HH", 2: "LH", 3: "LL", 4: "HL"}[int(q)] for q in lm.q])
    p = np.asarray(lm.p_sim, dtype=float)
    rej, crit = bh_reject(p)
    g = esda.G_Local(x, w, permutations=permutations, star=True, seed=SEED)
    gp = np.asarray(g.p_sim, dtype=float)
    grej, _ = bh_reject(gp)
    gz = np.asarray(g.Zs, dtype=float)
    local = pd.DataFrame({"cut_comuna": order, "quadrant": quadrant, "lisa_p": p, "lisa_bh": rej,
                          "lisa_class": np.where(rej, quadrant, "ns"),
                          "lisa_nominal": np.where(p <= 0.05, quadrant, "ns"),
                          "gi_z": gz, "gi_p": gp,
                          "gi_class": np.where(grej & (gz > 0), "hot", np.where(grej & (gz < 0), "cold", "ns")),
                          "gi_nominal": np.where((gp <= 0.05) & (gz > 0), "hot", np.where((gp <= 0.05) & (gz < 0), "cold", "ns"))})
    glob = {"morans_i": float(mg.I), "expected_i": float(mg.EI), "p_sim": float(mg.p_sim), "z_sim": float(mg.z_sim),
            "n": len(order), "permutations": permutations, "seed": SEED, "bh_critical_p": crit}
    return local, glob


def spatial_windows(cy: pd.DataFrame, order: list[int], w, permutations: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """EB-smoothed ratios, global Moran, LISA and Gi* for each year and for the early, late and full windows,
    with residents and with GRD episodes of residents as denominators."""
    base = cy[cy.indicator == "grd_eligible"]
    windows = {str(y): [y] for y in YEARS_GRD}
    windows.update({"early": EARLY, "late": LATE, "full": YEARS_GRD})
    local_rows, moran_rows = [], []
    for wname, years in windows.items():
        sel = base[base.year.isin(years)].groupby("cut_comuna")[["observed", "exp_resident", "exp_episode"]].sum()
        for basis, col in (("resident", "exp_resident"), ("episode", "exp_episode")):
            if basis == "episode" and wname not in ("early", "late", "full"):
                continue
            eb = empirical_bayes_ratio(sel.observed.values, sel[col].values)
            eb.index = sel.index
            sr = sir_frame(sel.observed.values, sel[col].values)
            sr.index = sel.index
            local, glob = local_statistics(eb.sir_eb, order, w, permutations)
            local = local.merge(pd.DataFrame({"cut_comuna": sel.index, "observed": sel.observed.values, "expected": sel[col].values,
                                              "sir": sr.sir.values, "sir_lo": sr.sir_lo.values, "sir_hi": sr.sir_hi.values,
                                              "sir_eb": eb.sir_eb.values, "eb_weight": eb.eb_weight.values}), on="cut_comuna", how="left")
            local["window"] = wname
            local["basis"] = basis
            local_rows.append(local)
            moran_rows.append({"window": wname, "basis": basis, "years": f"{min(years)}-{max(years)}", "value": "EB-smoothed ratio",
                               "n_high_high_bh": int((local.lisa_class == "HH").sum()),
                               "n_high_high_nominal": int((local.lisa_nominal == "HH").sum()), **glob})
        log(f"  spatial window {wname}")
    return pd.concat(local_rows, ignore_index=True), pd.DataFrame(moran_rows)


def hot_trajectory(local: pd.DataFrame, zone: list[int]) -> pd.DataFrame:
    """Yearly Gi* of the zone's communes summarised: years flagged, first year, and the trend of the z score."""
    yearly = local[(local.basis == "resident") & local.window.isin([str(y) for y in YEARS_GRD]) & local.cut_comuna.isin(zone)].copy()
    yearly["year"] = yearly.window.astype(int)
    rows = []
    for c, g in yearly.groupby("cut_comuna"):
        g = g.sort_values("year")
        hot = (g.gi_nominal == "hot").to_numpy()
        tau, p = stats.kendalltau(g.year, g.gi_z)
        n_early, n_late = int(hot[:3].sum()), int(hot[3:].sum())
        if hot.sum() == 0:
            cat = "never"
        elif n_early >= 2 and n_late >= 2:
            cat = "persistent"
        elif n_early <= 1 and n_late >= 2 and not hot[0]:
            cat = "emerging"
        elif n_early >= 2 and n_late <= 1:
            cat = "receding"
        else:
            cat = "sporadic"
        rows.append({"cut_comuna": c, "years_hot": int(hot.sum()), "years_hot_early": n_early, "years_hot_late": n_late,
                     "first_year_hot": int(g.year[hot].min()) if hot.any() else np.nan,
                     "gi_z_2019": float(g.gi_z.iloc[0]), "gi_z_2024": float(g.gi_z.iloc[-1]),
                     "kendall_tau": float(tau), "kendall_p": float(p), "trajectory": cat})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Models: does the ratio of a unit change over time?
# ---------------------------------------------------------------------------
def poisson_cluster(df: pd.DataFrame, unit_col: str, levels: list[str], offset_col: str, spec: str) -> list[dict]:
    """Poisson model of commune–year counts with log expected count as offset, one level and one time term per
    unit, and standard errors clustered by commune. `spec` is 'linear' (years since 2019) or 'period'
    (2022–2024 against 2019–2021). The expected count already carries the national trend of each year, so the
    time term of a unit is its change relative to the country."""
    import statsmodels.api as sm
    d = df[(df[offset_col] > 0) & df[unit_col].isin(levels)].copy()
    d["t"] = (d.year - 2019).astype(float) if spec == "linear" else d.year.isin(LATE).astype(float)
    X = pd.DataFrame(index=d.index)
    for u in levels:
        X[f"a_{u}"] = (d[unit_col] == u).astype(float)
    for u in levels:
        X[f"b_{u}"] = (d[unit_col] == u).astype(float) * d.t
    fit = sm.GLM(d.observed.astype(float), X, family=sm.families.Poisson(), offset=np.log(d[offset_col].astype(float))).fit(
        cov_type="cluster", cov_kwds={"groups": d.cut_comuna.to_numpy()})
    params, cov = fit.params, fit.cov_params()
    z = stats.norm.ppf(0.975)
    mult = 5.0 if spec == "linear" else 1.0
    rows = []

    def add(unit, term, est, se, reference=""):
        rows.append({"unit": unit, "term": term, "reference": reference, "estimate": float(np.exp(est)),
                     "lo": float(np.exp(est - z * se)), "hi": float(np.exp(est + z * se)),
                     "p_value": float(2 * stats.norm.sf(abs(est / se))) if se > 0 else np.nan,
                     "n_obs": int(len(d)), "n_communes": int(d.cut_comuna.nunique()), "events": float(d.observed.sum())})

    for u in levels:
        a, b = f"a_{u}", f"b_{u}"
        add(u, "ratio_at_start", params[a], np.sqrt(cov.loc[a, a]))
        add(u, "annual_change" if spec == "linear" else "late_vs_early", params[b], np.sqrt(cov.loc[b, b]))
        if spec == "linear":
            add(u, "change_2019_2024", mult * params[b], mult * np.sqrt(cov.loc[b, b]))
            est = params[a] + mult * params[b]
            se = np.sqrt(cov.loc[a, a] + mult ** 2 * cov.loc[b, b] + 2 * mult * cov.loc[a, b])
            add(u, "ratio_at_end", est, se)
    for u in levels:
        for ref in levels:
            if u == ref:
                continue
            bu, br = f"b_{u}", f"b_{ref}"
            est = mult * (params[bu] - params[br])
            se = mult * np.sqrt(cov.loc[bu, bu] + cov.loc[br, br] - 2 * cov.loc[bu, br])
            add(u, "relative_change_2019_2024" if spec == "linear" else "relative_late_vs_early", est, se, reference=ref)
    return rows


def fit_models(cy: pd.DataFrame, xw: pd.DataFrame) -> pd.DataFrame:
    unit7 = xw.set_index("cut_comuna").unit7
    four = {"hot_nuble": "hotspot", "hot_conce": "hotspot", "rest_nuble": "rest_nuble_biobio", "rest_biobio": "rest_nuble_biobio",
            "maule": "neighbours", "araucania": "neighbours", "rest_chile": "rest_chile"}
    two = {u: ("nuble_biobio" if u in COMPOSITES["nuble_biobio"] else "outside_nuble_biobio") for u in UNIT7}
    rows = []
    for indicator, offsets in (("grd_eligible", ["exp_resident", "exp_fonasa", "exp_episode"]), ("grd_fixed65", ["exp_resident", "exp_episode"]),
                               ("grd_persons", ["exp_resident"]), ("grd_principal", ["exp_resident"]),
                               ("grd_hospitalisation", ["exp_resident"])):
        d = cy[cy.indicator == indicator].copy()
        d["unit7"] = d.cut_comuna.map(unit7)
        d["unit4"] = d.unit7.map(four)
        d["unit2"] = d.unit7.map(two)
        for offset in offsets:
            for grouping, col, levels in (("four units", "unit4", ["hotspot", "rest_nuble_biobio", "neighbours", "rest_chile"]),
                                          ("seven units", "unit7", UNIT7), ("two units", "unit2", ["nuble_biobio", "outside_nuble_biobio"])):
                for spec in ("linear", "period"):
                    for r in poisson_cluster(d, col, levels, offset, spec):
                        rows.append({"indicator": indicator, "denominator": offset.replace("exp_", ""), "grouping": grouping, "spec": spec, **r})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Hospitals
# ---------------------------------------------------------------------------
def hospital_tables(grd: dict, defn: dict, units: pd.DataFrame) -> dict[str, pd.DataFrame]:
    flow, month = grd["flow"], grd["month"]
    names = pd.read_csv(TIDY / "grd_hospital_year.csv", dtype={"COD_HOSPITAL": str}).drop_duplicates("COD_HOSPITAL").set_index("COD_HOSPITAL").hospital_name
    fixed = pd.read_csv(TIDY / "grd_fixed_panel_hospitals.csv", dtype=str).set_index("COD_HOSPITAL")
    est = pd.read_csv(TIDY / "hotspot_establishments.csv", dtype={"code": str}).drop_duplicates("code").set_index("code")
    xw = defn["xw"].set_index("cut_comuna")
    young = ["0-4", "5-9", "10-14", "15-19"]
    f = flow.copy()
    nat = f.groupby(["year", "age_band", "sex"], observed=True)[["n_eligible", "n_episodes"]].sum()
    f = f.join((nat.n_eligible / nat.n_episodes).rename("r_nat"), on=["year", "age_band", "sex"])
    f["expected"] = f.n_episodes * f.r_nat
    f["u20"] = f.age_band.isin(young)
    hy = f.groupby(["COD_HOSPITAL", "year"]).agg(n_episodes=("n_episodes", "sum"), n_eligible=("n_eligible", "sum"),
                                                  n_eligible_principal=("n_eligible_principal", "sum"), depth_sum=("depth_sum", "sum"),
                                                  expected=("expected", "sum")).reset_index()
    u20 = f[f.u20].groupby(["COD_HOSPITAL", "year"]).agg(n_episodes_u20=("n_episodes", "sum"), n_eligible_u20=("n_eligible", "sum")).reset_index()
    hy = hy.merge(u20, on=["COD_HOSPITAL", "year"], how="left").fillna({"n_episodes_u20": 0, "n_eligible_u20": 0})
    hy["depth_mean"] = hy.depth_sum / hy.n_episodes
    hy["hospital"] = hy.COD_HOSPITAL.map(names).fillna(hy.COD_HOSPITAL)
    hy["cut_comuna"] = hy.COD_HOSPITAL.map(est.cut_comuna)
    hy["commune"] = hy.cut_comuna.map(xw["name"])
    hy["cut_region"] = hy.cut_comuna.map(xw.cut_region)
    hy["unit7"] = hy.cut_comuna.map(xw.unit7)
    hy["health_service"] = hy.cut_comuna.map(xw.health_service)
    hy["fixed65"] = hy.COD_HOSPITAL.map(fixed.in_fixed_panel).astype(str).str.lower().eq("true")
    hy["first_year"] = hy.COD_HOSPITAL.map(hy.groupby("COD_HOSPITAL").year.min())
    nat_y = hy.groupby("year")[["n_eligible", "n_episodes", "n_eligible_u20", "n_episodes_u20"]].sum()
    hy["national_rate"] = hy.year.map(1e5 * nat_y.n_eligible / nat_y.n_episodes)
    hy["national_rate_u20"] = hy.year.map(1e5 * nat_y.n_eligible_u20 / nat_y.n_episodes_u20)
    hy["rate"] = 1e5 * hy.n_eligible / hy.n_episodes
    hy["rate_u20"] = 1e5 * hy.n_eligible_u20 / hy.n_episodes_u20.where(hy.n_episodes_u20 > 0)
    sr = sir_frame(hy.n_eligible.values, hy.expected.values)
    hy["ratio_age_sex"], hy["ratio_lo"], hy["ratio_hi"] = sr.sir.values, sr.sir_lo.values, sr.sir_hi.values
    hospital_year = hy.drop(columns=["depth_sum"]).sort_values(["COD_HOSPITAL", "year"])

    points = (hy.drop_duplicates("COD_HOSPITAL")[["COD_HOSPITAL", "hospital", "cut_comuna", "commune", "cut_region", "unit7", "health_service",
                                                 "fixed65", "first_year"]]
              .assign(latitude=lambda d: d.COD_HOSPITAL.map(est.latitude), longitude=lambda d: d.COD_HOSPITAL.map(est.longitude)))

    # quarterly series of hospital groups (discharge month)
    m = month[month.month > 0].copy()
    m["quarter"] = (m.month - 1) // 3 + 1
    zone_hosp = hy[hy.cut_region.isin([8, 16])].drop_duplicates("COD_HOSPITAL").set_index("COD_HOSPITAL")
    entrants = set(zone_hosp.index[~zone_hosp.fixed65])

    def group(code: str) -> str:
        if code in entrants:
            return "Lota, Tomé and Penco–Lirquén (joined 2023–2024)"
        if code in zone_hosp.index:
            return zone_hosp.hospital[code]
        return "Hospitals outside Ñuble–Biobío"

    m["group"] = m.COD_HOSPITAL.map(group)
    q = m.groupby(["group", "year", "quarter"]).agg(n_episodes=("n_episodes", "sum"), n_eligible=("n_eligible", "sum"),
                                                     depth_sum=("depth_sum", "sum")).reset_index()
    allq = m.groupby(["year", "quarter"]).agg(n_episodes=("n_episodes", "sum"), n_eligible=("n_eligible", "sum"),
                                              depth_sum=("depth_sum", "sum")).reset_index().assign(group="Chile")
    q = pd.concat([q, allq], ignore_index=True)
    q["depth_mean"] = q.depth_sum / q.n_episodes
    q["rate"] = 1e5 * q.n_eligible / q.n_episodes
    quarter = q.drop(columns=["depth_sum"]).sort_values(["group", "year", "quarter"])

    # flows: where the residents of each unit are recorded
    fl = flow[flow.cut_comuna > 0].groupby(["year", "COD_HOSPITAL", "cut_comuna"])[["n_episodes", "n_eligible"]].sum().reset_index()
    fl = units[units.unit.isin(UNIT7 + ["hotspot", "nuble_biobio"])].merge(fl, on="cut_comuna")
    top = (fl[fl.unit.isin(["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio"])].groupby("COD_HOSPITAL").n_eligible.sum()
           .sort_values(ascending=False))
    keep = set(top.index[top >= 20])
    fl["hospital"] = np.where(fl.COD_HOSPITAL.isin(keep), fl.COD_HOSPITAL.map(names), "Other hospitals")
    fl["COD_HOSPITAL"] = np.where(fl.COD_HOSPITAL.isin(keep), fl.COD_HOSPITAL, "other")
    flows = fl.groupby(["unit", "year", "COD_HOSPITAL", "hospital"])[["n_episodes", "n_eligible"]].sum().reset_index()
    return dict(hospital_year=hospital_year, quarter=quarter, flows=flows, points=points)


def mantel_haenszel(strata: pd.DataFrame) -> dict:
    """Mantel–Haenszel risk ratio over strata with columns a, n1 (exposed) and b, n0 (unexposed);
    variance of Greenland and Robins (1985)."""
    s = strata[(strata.n1 > 0) & (strata.n0 > 0)].copy()
    N = s.n1 + s.n0
    num = (s.a * s.n0 / N).sum()
    den = (s.b * s.n1 / N).sum()
    if num <= 0 or den <= 0:
        return dict(rr=np.nan, lo=np.nan, hi=np.nan, strata=len(s), events_exposed=float(s.a.sum()), events_unexposed=float(s.b.sum()))
    var = (((s.a + s.b) * s.n1 * s.n0 - s.a * s.b * N) / N ** 2).sum() / (num * den)
    rr = num / den
    z = stats.norm.ppf(0.975)
    return dict(rr=float(rr), lo=float(rr * np.exp(-z * np.sqrt(var))), hi=float(rr * np.exp(z * np.sqrt(var))), strata=int(len(s)),
                events_exposed=float(s.a.sum()), events_unexposed=float(s.b.sum()),
                episodes_exposed=float(s.n1.sum()), episodes_unexposed=float(s.n0.sum()))


def within_hospital(flow: pd.DataFrame, units: pd.DataFrame) -> pd.DataFrame:
    """Within the same hospital, year, age band and sex: are episodes of residents of a unit more likely to
    carry the code than episodes of every other resident treated there?"""
    f = flow[flow.cut_comuna > 0]
    keys = ["year", "COD_HOSPITAL", "age_band", "sex"]
    total = f.groupby(keys, observed=True)[["n_eligible", "n_episodes"]].sum()
    rows = []
    for unit in ["hotspot", "hot_nuble", "hot_conce", "rest_nuble", "rest_biobio", "nuble_biobio"]:
        members = units.loc[units.unit == unit, "cut_comuna"]
        exp = f[f.cut_comuna.isin(members)].groupby(keys, observed=True)[["n_eligible", "n_episodes"]].sum()
        s = total.join(exp, rsuffix="_x", how="inner").fillna(0)
        s = pd.DataFrame({"a": s.n_eligible_x, "n1": s.n_episodes_x, "b": s.n_eligible - s.n_eligible_x,
                          "n0": s.n_episodes - s.n_episodes_x}).reset_index()
        for label, years in (("2019–2021", EARLY), ("2022–2024", LATE), ("2019–2024", YEARS_GRD)):
            for ages, bands in (("all ages", AGE_BANDS + ["unknown"]), ("under 20", AGE_BANDS[:4])):
                sel = s[s.year.isin(years) & s.age_band.isin(bands)]
                rows.append({"unit": unit, "period": label, "ages": ages, **mantel_haenszel(sel)})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Clinical and administrative profile of eligible episodes
# ---------------------------------------------------------------------------
def profile_table(grd: dict, units: pd.DataFrame) -> pd.DataFrame:
    prof = grd["profile"]
    prof = prof[prof.cut_comuna > 0]
    wanted = ["hotspot", "hot_nuble", "hot_conce", "rest_nuble_biobio", "neighbours", "rest_chile", "chile"]
    p = units[units.unit.isin(wanted)].merge(prof, on="cut_comuna")
    p["period"] = np.where(p.year.isin(EARLY), "2019–2021", "2022–2024")
    sums = p[p.dimension.isin(["los_days_sum", "depth_sum"])].groupby(["unit", "period", "dimension"])[["n_eligible", "value_sum"]].sum().reset_index()
    sums["level"] = "mean"
    sums["share"] = sums.value_sum / sums.n_eligible
    sums["total"] = sums.n_eligible
    cat = p[~p.dimension.isin(["los_days_sum", "depth_sum"])].copy()
    # keep the most frequent levels of long dimensions nationally and pool the rest
    for dim, top in (("principal_code3", 14), ("specialty", 12), ("provenance", 8), ("insurance", 8), ("admission_type", 6)):
        order = cat[(cat.dimension == dim) & (cat.unit == "chile")].groupby("level").n_eligible.sum().sort_values(ascending=False)
        keep = set(order.index[:top])
        sel = (cat.dimension == dim) & ~cat.level.isin(keep)
        cat.loc[sel, "level"] = "Other"
    c = cat.groupby(["unit", "period", "dimension", "level"]).n_eligible.sum().reset_index()
    base = p[p.dimension == "position"].groupby(["unit", "period"]).n_eligible.sum().rename("total").reset_index()
    c = c.merge(base, on=["unit", "period"])
    c["share"] = c.n_eligible / c.total
    out = pd.concat([c, sums[["unit", "period", "dimension", "level", "n_eligible", "total", "share"]]], ignore_index=True)
    # persons and repeat contacts
    pers = units[units.unit.isin(wanted)].merge(grd["persons"][grd["persons"].cut_comuna > 0], on="cut_comuna")
    pers["period"] = np.where(pers.year.isin(EARLY), "2019–2021", "2022–2024")
    g = pers.groupby(["unit", "period"])[["n_persons", "n_episodes_of_persons", "n_persons_repeat"]].sum().reset_index()
    rep = pd.concat([
        g.assign(dimension="persons", level="episodes per person-year", n_eligible=g.n_episodes_of_persons, total=g.n_persons,
                 share=g.n_episodes_of_persons / g.n_persons),
        g.assign(dimension="persons", level="person-years with more than one episode", n_eligible=g.n_persons_repeat, total=g.n_persons,
                 share=g.n_persons_repeat / g.n_persons)])[["unit", "period", "dimension", "level", "n_eligible", "total", "share"]]
    return pd.concat([out, rep], ignore_index=True).sort_values(["dimension", "unit", "period", "level"])


# ---------------------------------------------------------------------------
# REM: community programmes, located at the reporting establishment
# ---------------------------------------------------------------------------
REM_SERIES = {
    # name: (codes, month filter, first year, last year, basis of the expected count)
    "a05_autism": (["05990022"], None, 2021, 2025, "age_sex"),
    "a05_family": (["05990022", "05990023", "05990025", "05990026"], None, 2021, 2025, "age_sex"),
    "a05_broad_pre2021": (["06902600"], None, 2019, 2020, "all_ages"),
    "p2_december": (["P2500500"], 12, 2021, 2025, "under_20"),
    "p6_primary_autism": (["P6241010"], 12, 2021, 2025, "all_ages"),
    "p6_specialty_autism": (["P6241060"], 12, 2021, 2025, "all_ages"),
    "p6_primary_broad_pre2021": (["P6223000"], 12, 2019, 2020, "all_ages"),
    "a28_primary": (["29101629"], None, 2023, 2025, "all_ages"),
    "a28_hospital": (["29101651"], None, 2023, 2025, "all_ages"),
    "a03_mchat_rf": (["09600213", "09600214", "09600215"], None, 2023, 2024, "under_5"),
    "a03_mchat_rf_high": (["09600215"], None, 2023, 2024, "under_5"),
    "a03_control_18m": (["03500404"], None, 2019, 2024, "under_5"),
}
A05_SEX_AGE_COLUMNS = {("HOMBRE", g): f"col{4 + 2 * i:02d}" for i, g in enumerate(AGE_GROUPS)}
A05_SEX_AGE_COLUMNS.update({("MUJER", g): f"col{5 + 2 * i:02d}" for i, g in enumerate(AGE_GROUPS)})


def rem_tables(defn: dict, units: pd.DataFrame, pop: pd.DataFrame, universe: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    xw = defn["xw"]
    rt = pd.read_csv(TIDY / "rem_pathway_tidy.csv", dtype=str, low_memory=False)
    check = pd.read_csv(TIDY / "rem_a05_age_sex_annual.csv")
    check = check[(check.flow == "entry") & (check.category == "autism") & (check.age_group != "total")]
    declared = {(("HOMBRE" if s == "Hombres" else "MUJER"), g): c.lower() for s, g, c in zip(check.sex, check.age_group, check.source_col)}
    assert declared == A05_SEX_AGE_COLUMNS, "the A05 age and sex columns differ from rem_a05_age_sex_annual.csv"
    rt["year"] = rt.year.astype(int)
    rt["month"] = pd.to_numeric(rt.month, errors="coerce")
    rt["value"] = pd.to_numeric(rt.total_known, errors="coerce")
    deis2cut = dict(zip(xw.deis_code.astype(str).str.zfill(5), xw.cut_comuna))
    rt["cut_comuna"] = rt.id_comuna_5d.astype(str).str.zfill(5).map(deis2cut)
    CTL.add("rem_rows_unlinked", 0, int(rt.cut_comuna.isna().sum()), "REM rows whose establishment commune does not link to the crosswalk",
            es="filas REM cuya comuna del establecimiento no enlaza con la tabla de equivalencias")
    rt = rt.dropna(subset=["cut_comuna"]).copy()
    rt["cut_comuna"] = rt.cut_comuna.astype(int)
    stable = pd.read_csv(TIDY / "rem_establishment_year.csv", dtype={"code": str, "IdEstablecimiento": str}, low_memory=False)
    pop_total = pop.groupby(["year", "cut_comuna"]).population.sum().rename("denom").reset_index()
    young_groups = {"under_20": AGE_GROUPS[:4], "under_5": AGE_GROUPS[:1]}
    rows, cells = [], []
    for name, (codes, month, y0, y1, basis) in REM_SERIES.items():
        years = list(range(y0, y1 + 1))
        sub = rt[rt.code.isin(codes) & rt.year.isin(years)]
        if month is not None:
            sub = sub[sub.month == month]
        tot = sub.groupby(["year", "cut_comuna"]).value.sum().rename("count").reset_index()
        est = (sub[sub.value > 0].groupby(["year", "cut_comuna"]).IdEstablecimiento.nunique().rename("n_establishments").reset_index())
        if basis == "age_sex":
            parts = []
            for (sex, group), col in A05_SEX_AGE_COLUMNS.items():
                v = pd.to_numeric(sub[col], errors="coerce").fillna(0.0)
                parts.append(pd.DataFrame({"year": sub.year.values, "cut_comuna": sub.cut_comuna.values, "sex": sex,
                                           "age_group": group, "count": v.values}))
            strata = pd.concat(parts, ignore_index=True).groupby(["year", "cut_comuna", "sex", "age_group"])["count"].sum().reset_index()
            den = pop[pop.year.isin(years)].rename(columns={"population": "denom"})[["year", "cut_comuna", "sex", "age_group", "denom"]]
            exp = indirect(strata, den, "count", ["sex", "age_group"], universe, years, rescale=False)
            obs = tot.set_index(["year", "cut_comuna"])["count"].reindex(pd.MultiIndex.from_frame(exp[["year", "cut_comuna"]])).fillna(0.0).values
            exp["observed"] = obs                           # the total column of the form, as in the study
            scale = exp.groupby("year")["observed"].sum() / exp.groupby("year")["expected"].sum()
            exp["expected"] = exp.expected * exp.year.map(scale)
            cells.append(strata.assign(indicator=name))
        else:
            den = pop_total if basis == "all_ages" else (pop[pop.age_group.isin(young_groups[basis])].groupby(["year", "cut_comuna"])
                                                         .population.sum().rename("denom").reset_index())
            exp = indirect(tot.assign(stratum="all"), den[den.year.isin(years)].assign(stratum="all"), "count", ["stratum"], universe, years)
        exp = exp.merge(est, on=["year", "cut_comuna"], how="left").fillna({"n_establishments": 0})
        # stable panel: establishments that report the code in every year of the series
        st = stable[stable.code.isin(codes) & stable.year.isin(years)]
        if len(st):
            value_col = "december_value" if month == 12 else "annual_total"
            present = st[pd.to_numeric(st[value_col], errors="coerce").notna()].groupby("IdEstablecimiento").year.nunique()
            keep = set(present.index[present == len(years)])
            sp = sub[sub.IdEstablecimiento.isin(keep)].groupby(["year", "cut_comuna"]).value.sum().rename("observed_stable").reset_index()
            exp = exp.merge(sp, on=["year", "cut_comuna"], how="left").fillna({"observed_stable": 0.0})
            exp["n_stable_establishments"] = exp.cut_comuna.map(sub[sub.IdEstablecimiento.isin(keep)].groupby("cut_comuna").IdEstablecimiento.nunique()).fillna(0)
        else:
            exp["observed_stable"] = np.nan
            exp["n_stable_establishments"] = np.nan
        exp["indicator"] = name
        exp["expected_basis"] = basis
        rows.append(exp.rename(columns={"denom": "population"}))
    cy = pd.concat(rows, ignore_index=True)
    agg = aggregate_units(cy, units, ["observed", "expected", "population", "n_establishments", "observed_stable",
                                                                    "n_stable_establishments"], ["indicator", "expected_basis", "year"])
    sr = sir_frame(agg.observed.values, agg.expected.values)
    agg = pd.concat([agg, sr], axis=1)
    strata = pd.concat(cells, ignore_index=True).merge(defn["xw"][["cut_comuna", "unit7"]], on="cut_comuna")
    strata = strata.groupby(["indicator", "unit7", "year", "sex", "age_group"])["count"].sum().reset_index().rename(columns={"unit7": "unit"})
    return agg, strata


# ---------------------------------------------------------------------------
# DEIS: discharges with an eligible F84 code as principal diagnosis, 2002–2024
# ---------------------------------------------------------------------------
def deis_tables(units: pd.DataFrame, universe: list[int]) -> pd.DataFrame:
    f = pd.read_csv(TIDY / "hotspot_deis_f84_cells.csv")
    a = pd.read_csv(TIDY / "hotspot_deis_all_cells.csv")
    raw = pd.read_parquet(REPO / "data" / "censo_proyecciones_ano_edad_genero.parquet")
    raw = raw.rename(columns={"año": "year", "población": "population", "edad": "age"})
    raw = raw[raw.year.isin(YEARS_DEIS)]
    band = pd.cut(raw.age, bins=[0, 10, 20, 40, 60, np.inf], right=False, labels=DEIS_BANDS).astype(str)
    popb = raw.assign(age_band=band.values, cut_comuna=raw.cut_comuna.astype(int), year=raw.year.astype(int)).groupby(
        ["year", "cut_comuna", "age_band"]).population.sum().rename("denom").reset_index()
    num = f[f.year.isin(YEARS_DEIS)].groupby(["year", "cut_comuna", "age_band"]).n_eligible.sum().rename("count").reset_index()
    res = indirect(num, popb, "count", ["age_band"], universe, YEARS_DEIS)
    dis = a[a.year.isin(YEARS_DEIS)].rename(columns={"n_discharges": "denom"})
    ep = indirect(num, dis, "count", ["age_band"], universe, YEARS_DEIS)
    out = res.rename(columns={"expected": "exp_resident", "denom": "population"})
    out["exp_discharge"] = ep.expected.values
    out["discharges"] = ep["denom"].values
    agg = aggregate_units(out, units[units.unit_type.isin(["exclusive", "composite", "region"])],
                          ["observed", "exp_resident", "exp_discharge", "population", "discharges"], ["year"])
    unlinked = f[(f.cut_comuna == -1) & f.year.isin(YEARS_DEIS)].groupby("year").n_eligible.sum()
    agg["national_unlinked"] = agg.year.map(unlinked).fillna(0)
    CTL.add("deis_eligible_2024", 678, int(f.loc[f.year == 2024, "n_eligible"].sum()), "principal-diagnosis discharges with an eligible F84 code, 2024",
            es="egresos con un código F84 elegible como diagnóstico principal, 2024")
    return agg


# ---------------------------------------------------------------------------
# Geometry for the maps of the chapter
# ---------------------------------------------------------------------------
def lighten(frame, tolerance: float, min_area_km2: float):
    """Drop islets below `min_area_km2` (the largest part of each unit is always kept) and simplify; for drawing only."""
    parts = frame.explode(index_parts=False).reset_index(drop=True)
    parts["_area"] = parts.geometry.area / 1e6
    key = [c for c in ("cut_comuna", "cut_region") if c in parts.columns][0]
    largest = parts.groupby(key)["_area"].transform("max")
    parts = parts[(parts["_area"] >= min_area_km2) | (parts["_area"] == largest)]
    out = parts.dissolve(by=key, as_index=False)
    out["geometry"] = out.geometry.simplify(tolerance).make_valid()
    return out.drop(columns="_area")


def export_geometry(shapes, defn: dict) -> None:
    xw = defn["xw"].set_index("cut_comuna")
    z = lighten(shapes[shapes.cut_comuna.map(xw.cut_region).isin(ZONE_REGIONS)][["cut_comuna", "geometry"]], 400.0, 3.0)
    z["name"] = z.cut_comuna.map(xw.name)
    z["cut_region"] = z.cut_comuna.map(xw.cut_region)
    z["region"] = z.cut_comuna.map(xw.region)
    z["unit7"] = z.cut_comuna.map(xw.unit7)
    z["layer"] = "commune"
    country = shapes.copy()
    country["cut_region"] = country.cut_comuna.map(xw.cut_region)
    country = lighten(country.dissolve(by="cut_region", as_index=False)[["cut_region", "geometry"]], 5000.0, 400.0)
    country["region"] = country.cut_region.map(REGION_NAMES)
    country["layer"] = "region"
    out = pd.concat([z[["layer", "cut_comuna", "name", "cut_region", "region", "unit7", "geometry"]],
                     country[["layer", "cut_region", "region", "geometry"]]], ignore_index=True)
    import geopandas as gpd
    out = gpd.GeoDataFrame(out, geometry="geometry", crs=ALBERS).to_crs(4326)
    # every continental commune, coarser: for maps of the whole country
    nat = lighten(shapes[["cut_comuna", "geometry"]], 1500.0, 25.0)
    nat["name"] = nat.cut_comuna.map(xw.name)
    nat["cut_region"] = nat.cut_comuna.map(xw.cut_region)
    nat["unit7"] = nat.cut_comuna.map(xw.unit7)
    nat = gpd.GeoDataFrame(nat[["cut_comuna", "name", "cut_region", "unit7", "geometry"]], geometry="geometry", crs=ALBERS).to_crs(4326)
    PUBLIC.mkdir(parents=True, exist_ok=True)
    for frame, name, precision in ((out, "geometry.geojson", 4), (nat, "geometry_chile.geojson", 3)):
        path = PUBLIC / name
        tmp = path.with_suffix(".tmp")
        frame.to_file(tmp, driver="GeoJSON", COORDINATE_PRECISION=precision)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        log(f"wrote {name} ({len(frame)} features, {path.stat().st_size / 1024:.0f} kB)")


# ---------------------------------------------------------------------------
# Data dictionary of the public tables
# ---------------------------------------------------------------------------
COMMON = {
    "unit": "identifier of the territory (see units.csv)",
    "unit_type": "exclusive (the seven territories that partition the country), composite (sums of them), region, health_service or alternative (the cluster defined otherwise)",
    "unit7": "the exclusive territory the commune belongs to: hot_nuble, hot_conce, rest_nuble, rest_biobio, maule, araucania or rest_chile",
    "year": "calendar year (of discharge for GRD and DEIS, of the report for REM)",
    "cut_comuna": "commune code (CUT, current division with Ñuble as a region)",
    "cut_region": "region code",
    "name": "commune name",
    "indicator": "series counted (listed under the table)",
    "observed": "observed count",
    "population": "residents of the denominator (INE projections based on the 2017 census, 30 June)",
    "COD_HOSPITAL": "hospital code of the GRD file",
    "hospital": "hospital name",
    "health_service": "health service; Navidad, Rapa Nui and Antártica are grouped with a service of their own region (see the rule below)",
    "fixed65": "true when the hospital is one of the 65 present in the GRD file in every year from 2019 to 2024",
    "first_year": "first year of the hospital in the GRD file",
    "n_episodes": "all GRD episodes",
    "n_eligible": "episodes with an eligible F84 code (F84 other than F84.2) in any diagnostic position",
    "sir": "standardised ratio, observed over expected (country of the same year = 1)",
    "sir_lo": "lower limit of the exact Poisson 95% interval of the ratio",
    "sir_hi": "upper limit of the exact Poisson 95% interval of the ratio",
    "quadrant": "quadrant of the Moran scatterplot: HH, HL, LH or LL (own value, neighbours' value)",
    "lisa_p": "pseudo p-value of the local Moran statistic (999 permutations)",
    "lisa_class": "quadrant when the local Moran statistic holds at a false discovery rate of 5% (Benjamini–Hochberg), otherwise ns",
    "lisa_nominal": "quadrant when the pseudo p-value is at most 0.05, otherwise ns",
    "gi_z": "z score of Getis–Ord Gi* (the commune and its neighbours against the country)",
    "gi_p": "pseudo p-value of Gi* (999 permutations)",
    "gi_class": "hot or cold when Gi* holds at a false discovery rate of 5%, otherwise ns",
    "gi_nominal": "hot or cold when the pseudo p-value of Gi* is at most 0.05, otherwise ns",
    "period": "2019–2021, 2022–2024 or 2019–2024",
}
DICTIONARY = {
    "units.csv": ("The territories compared, one row each.", {
        "label_en": "name in English", "label_es": "name in Spanish", "n_communes": "communes in the territory",
        "population_2024": "residents in 2024", "in_zone": "true when every commune is in Maule, Ñuble, Biobío or La Araucanía",
        "regions": "region codes the territory touches, separated by |"}),
    "communes.csv": ("The 346 communes with the territories they belong to and their local trajectory. No counts.", {
        "region": "region name", "published_lisa_class": "class of the commune in the published analysis of the study (module 15b)",
        "published_quadrant": "quadrant in the published analysis", "published_p": "pseudo p-value in the published analysis",
        "published_gi_class": "Gi* class in the published analysis", "published_sir_eb": "smoothed ratio 2019–2024 in the published analysis",
        "non_continental": "true for the four communes left out of the spatial graph", "population_2024": "residents in 2024",
        "in_zone": "true for communes of Maule, Ñuble, Biobío and La Araucanía",
        "alt_nominal": "true for the communes of Ñuble and Biobío that are High–High at p ≤ 0.05 in the published analysis",
        "alt_early": "true for the communes of Ñuble and Biobío that are High–High at p ≤ 0.05 with 2019–2021 alone",
        "alt_late": "true for the communes of Ñuble and Biobío that are High–High at p ≤ 0.05 with 2022–2024 alone",
        "years_hot": "years from 2019 to 2024 in which the commune is flagged by Gi* at p ≤ 0.05 (communes of the four regions only)",
        "years_hot_early": "the same, 2019–2021", "years_hot_late": "the same, 2022–2024", "first_year_hot": "first year flagged",
        "gi_z_2019": "Gi* z score in 2019", "gi_z_2024": "Gi* z score in 2024",
        "kendall_tau": "Kendall's tau of the yearly Gi* z score against the year", "kendall_p": "its p-value",
        "trajectory": "persistent (flagged in both halves), emerging (only from 2021 on), receding (only in 2019–2021), sporadic (isolated years) or never"}),
    "unit_year.csv": ("Observed and expected counts and standardised ratios by territory, series and year. Indicators: grd_eligible "
                      "(eligible episodes, the main series), grd_fixed65 (the same in the 65 stable hospitals), grd_principal (code as principal "
                      "diagnosis), grd_hospitalisation, grd_cma (major ambulatory surgery), grd_family (F84 including F84.2) and grd_persons "
                      "(persons within the year).", {
        "exp_resident": "expected count from the national rates of the year by sex and five-year age group applied to residents",
        "exp_resident_fixed": "the same with the national rates of the whole window instead of those of each year",
        "exp_fonasa": "expected count with FONASA beneficiaries as denominator",
        "exp_episode": "expected count with all GRD episodes of residents as denominator, by sex and five-year age group",
        "exp_episode_band": "the same by sex and age band (the bands of the hospital tables); main series only",
        "exp_hospital": "expected count from the share of episodes carrying the code in each hospital, by sex and age band; main series only",
        "fonasa": "FONASA beneficiaries", "episodes": "all GRD episodes of residents",
        "sir_resident": "ratio per resident", "sir_resident_lo": "lower 95% limit", "sir_resident_hi": "upper 95% limit",
        "sir_fonasa": "ratio per FONASA beneficiary", "sir_fonasa_lo": "lower 95% limit", "sir_fonasa_hi": "upper 95% limit",
        "sir_episode": "ratio per GRD episode of residents", "sir_episode_lo": "lower 95% limit", "sir_episode_hi": "upper 95% limit"}),
    "unit_year_agesex.csv": ("Counts and denominators by exclusive territory, year, sex and five-year age group, for direct standardisation. "
                             "Includes the REM entries a05_autism and a05_family.", {
        "sex": "HOMBRE (male) or MUJER (female)", "age_group": "five-year age group, 80+ open", "count": "count of the series",
        "beneficiaries": "FONASA beneficiaries (GRD series)", "episodes": "all GRD episodes of residents (GRD series)"}),
    "commune_period.csv": ("The commune table: counts, ratios and local statistics by commune for the whole window (full), 2019–2021 (early) "
                           "and 2022–2024 (late), per resident and per GRD episode of residents. Counts of one to four are blank, and both halves "
                           "are blank when either is small.", {
        "window": "full, early or late", "basis": "resident or episode (the denominator of the expected count)",
        "expected": "expected count", "sir_eb": "ratio smoothed by empirical Bayes (Marshall), the value mapped and tested",
        "eb_weight": "weight of the commune's own ratio in the smoothed ratio",
        "small_cell": "true when the row is blank under the small-number rule"}),
    "commune_year_local.csv": ("Local statistics of the yearly smoothed ratio per resident for the communes of Maule, Ñuble, Biobío and "
                               "La Araucanía. No counts.", {}),
    "moran.csv": ("Global Moran's I of the smoothed ratio by window, with the number of High–High communes.", {
        "window": "a year, early, late or full", "basis": "resident or episode", "years": "years of the window", "value": "variable tested",
        "n_high_high_bh": "High–High communes at a false discovery rate of 5%", "n_high_high_nominal": "High–High communes at p ≤ 0.05",
        "morans_i": "Moran's I", "expected_i": "its expectation under no spatial association", "p_sim": "pseudo p-value",
        "z_sim": "z score from the permutations", "n": "communes in the graph", "permutations": "permutations", "seed": "random seed",
        "bh_critical_p": "largest p-value accepted by the Benjamini–Hochberg rule in that window"}),
    "models.csv": ("Poisson models with the expected count as offset and errors clustered by commune. grouping: two units (Ñuble–Biobío and "
                   "the rest), four units (cluster, rest of Ñuble–Biobío, Maule and La Araucanía, rest of Chile) or seven units. spec: linear "
                   "(a level and a yearly trend per territory) or period (2022–2024 against 2019–2021).", {
        "denominator": "resident, fonasa or episode", "grouping": "set of territories", "spec": "linear or period",
        "term": "ratio_at_start (2019), ratio_at_end (2024), annual_change, change_2019_2024 (five annual changes), late_vs_early, "
                "relative_change_2019_2024 and relative_late_vs_early (the change of the territory over that of the reference)",
        "reference": "territory of comparison for the relative terms", "estimate": "ratio estimated",
        "lo": "lower 95% limit", "hi": "upper 95% limit", "p_value": "p-value against 1", "n_obs": "commune-years in the model",
        "n_communes": "communes (clusters)", "events": "events in the model"}),
    "decomposition.csv": ("The ratio per resident of the main series as the product of three factors.", {
        "exp_resident": "expected count from residents", "exp_episode_band": "expected count from the GRD episodes of residents",
        "exp_hospital": "expected count from the hospitals used",
        "sir_resident": "ratio per resident", "sir_resident_lo": "lower 95% limit", "sir_resident_hi": "upper 95% limit",
        "utilisation": "exp_episode_band over exp_resident: use of the reporting hospitals",
        "hospital_level": "exp_hospital over exp_episode_band: recording level of the hospitals used",
        "within_hospital": "observed over exp_hospital: residents within those hospitals",
        "within_hospital_lo": "lower 95% limit", "within_hospital_hi": "upper 95% limit"}),
    "within_hospital.csv": ("Mantel–Haenszel risk ratio of carrying the code for the residents of a territory against the other patients of the "
                            "same hospital, year, age band and sex.", {
        "ages": "all ages or under 20", "rr": "risk ratio", "lo": "lower 95% limit (Greenland–Robins variance)", "hi": "upper 95% limit",
        "strata": "strata with residents and other patients", "events_exposed": "eligible episodes of residents",
        "events_unexposed": "eligible episodes of other patients", "episodes_exposed": "episodes of residents",
        "episodes_unexposed": "episodes of other patients"}),
    "hospital_year.csv": ("The hospitals of the GRD file by year. The commune is where the hospital is, not where patients live.", {
        "n_eligible_principal": "eligible episodes with the code as principal diagnosis",
        "expected": "eligible episodes expected from the national share by age band and sex",
        "n_episodes_u20": "episodes of patients under 20", "n_eligible_u20": "eligible episodes of patients under 20",
        "depth_mean": "mean number of diagnoses coded per episode", "commune": "commune of the hospital",
        "national_rate": "eligible episodes per 100 000 episodes in the country", "national_rate_u20": "the same under 20",
        "rate": "eligible episodes per 100 000 episodes", "rate_u20": "the same under 20",
        "ratio_age_sex": "recording ratio: n_eligible over expected (country of the same year = 1)",
        "ratio_lo": "lower 95% limit", "ratio_hi": "upper 95% limit"}),
    "hospital_quarter.csv": ("Quarterly series of the hospitals of Ñuble and Biobío, of the hospitals outside and of the country.", {
        "group": "hospital or group of hospitals", "quarter": "quarter of discharge", "depth_mean": "mean number of diagnoses coded per episode",
        "rate": "eligible episodes per 100 000 episodes"}),
    "flows.csv": ("Where the residents of each territory are recorded: episodes by territory of residence, year and hospital.", {
        "COD_HOSPITAL": "hospital code, or other for the hospitals with few eligible episodes of residents of Ñuble and Biobío"}),
    "hospitals_points.csv": ("Location of the hospitals of the GRD file.", {
        "commune": "commune of the hospital", "latitude": "latitude (WGS84)", "longitude": "longitude (WGS84)"}),
    "profile.csv": ("Composition of the eligible episodes by territory of residence and period. dimension: activity, admission_type, age_band, "
                    "chapter and principal_code3 (of the principal diagnosis), depth_bin and depth_sum (diagnoses coded), insurance, los_bin and "
                    "los_days_sum (length of stay), persons, position (of the F84 code), provenance, sex, specialty and subcode.", {
        "dimension": "characteristic", "level": "category of the characteristic, or mean for depth_sum and los_days_sum",
        "total": "eligible episodes of the territory and period (person-years for the dimension persons)",
        "share": "n_eligible over total (the mean for depth_sum and los_days_sum)"}),
    "rem_unit_year.csv": ("Community series (REM) by territory of the reporting establishment. Indicators: a05_autism (entries to the "
                          "mental-health programme under the autism-specific code), a05_family (the same for the F84 family without Rett), "
                          "a05_broad_pre2021 (broader code of 2019–2020), p2_december (children and adolescents in follow-up in December), "
                          "p6_primary_autism and p6_specialty_autism (people under control in December), p6_primary_broad_pre2021, a28_primary and "
                          "a28_hospital (rehabilitation entries with an autism condition), a03_mchat_rf (M-CHAT-R/F screenings), a03_mchat_rf_high "
                          "(high-risk results) and a03_control_18m (18-month check-ups). The year 2025 is provisional.", {
        "expected_basis": "denominator of the expected count: age_sex (residents by age and sex), all_ages, under_20 or under_5",
        "expected": "expected count, rescaled so that the country is 1 in every year",
        "n_establishments": "establishments that report the series", "observed_stable": "count in the establishments that report in every year",
        "n_stable_establishments": "those establishments"}),
    "deis_unit_year.csv": ("Discharges with an eligible F84 code as principal diagnosis from every hospital of the country (DEIS), by territory "
                           "of residence, 2002–2024.", {
        "exp_resident": "expected count per resident (age band and sex)", "exp_discharge": "expected count per discharge of residents",
        "discharges": "all discharges of residents", "national_unlinked": "eligible discharges of the country without a usable commune"}),
    "controls.csv": ("Checks of this module against the published figures of the study and against its own rules.", {
        "control": "name of the check", "expected": "expected value", "observed": "observed value", "match": "true when the check holds",
        "note": "what it checks", "note_es": "the same in Spanish"}),
}


def write_readme(geometry: bool) -> None:
    """README.md of the public folder: what each table holds and what each column means."""
    lines = ["# docs/study/data/hotspot: the Ñuble–Biobío cluster in time and territory", "",
             "Public tables written by `study/pipeline/19_hotspot_analysis.py` from the aggregates of `18_hotspot_extract.py`. They are",
             "what `docs/study/figuras_hotspot.py` and the chapters `docs/hotspot.qmd` and `docs/hotspot_es.qmd` read, so the chapter can be",
             "rebuilt from a clone without the microdata. Do not edit them by hand: run the module again.", "",
             "Every count is administrative recognition (hospital episodes, programme entries, follow-up stocks), never prevalence or",
             "incidence. Hospital episodes are located by the commune of residence and community series by the reporting establishment.", "",
             "## The small-number rule", "",
             "No table here pairs a commune with a count of one to four events, and none lets such a count be recovered by subtraction:", "",
             "- commune counts by year are not written;",
             "- in `commune_period.csv` a count of one to four is blank, and both halves of the window are blank when either is small,",
             "  because the full window is their sum;",
             "- no single commune is a linear combination of the territories published by year. For that reason Navidad and Rapa Nui,",
             "  whose networks depend on a health service based in another region, and Antártica, which has no establishment, are grouped",
             "  with a health service of their own region;",
             "- territories, health services, regions and hospitals carry complete counts, as elsewhere on the site.", "",
             "`controls.csv` records these checks and `tests/test_hotspot_chapter.py` repeats them on the files.", "",
             "## Tables", ""]
    for name in sorted(WRITTEN):
        columns, rows = WRITTEN[name]
        about, own = DICTIONARY[name]
        missing = [c for c in columns if c not in own and c not in COMMON]
        if missing:
            raise SystemExit(f"the data dictionary has no description for {name}: {missing}")
        lines += [f"### `{name}` ({rows:,} rows)", "", about, "", "| Column | Meaning |", "|---|---|"]
        lines += [f"| `{c}` | {own.get(c, COMMON.get(c))} |" for c in columns]
        lines.append("")
    lines += ["### `geometry.geojson` and `geometry_chile.geojson`", "",
              "Simplified commune polygons for drawing only (EPSG:4326, rounded coordinates; apply `make_valid()` on read). The first holds the",
              "communes of Maule, Ñuble, Biobío and La Araucanía (layer `commune`) and the outlines of the 16 regions (layer `region`); the",
              "second holds every continental commune, coarser. Derived from `data/comunas.shp`, which git ignores for its size.", "",
              "### `facts.json`", "",
              "The twelve communes of the cluster, the alternative clusters, the ratio per resident of the main territories by year, the seed,",
              "the permutations and the small-number threshold of the run.", ""]
    if not geometry:
        lines += ["The geometry files were reused from an earlier run.", ""]
    path = PUBLIC / "README.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    os.chmod(path, 0o644)
    log(f"wrote README.md ({len(WRITTEN)} tables described)")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--permutations", type=int, default=PERMUTATIONS)
    parser.add_argument("--skip-spatial", action="store_true", help="reuse the spatial tables already published (faster reruns)")
    args = parser.parse_args()

    defn = load_definition()
    xw = defn["xw"]
    universe = sorted(xw.cut_comuna)
    pop = load_population(REPO / "data" / "censo_proyecciones_ano_edad_genero.parquet", list(range(2019, 2026)))
    pop = pop[["year", "cut_comuna", "sex", "age_group", "population"]]
    pop_total = pop.groupby(["year", "cut_comuna"]).population.sum().reset_index()
    CTL.add("population_2024", 20086377, int(pop_total.loc[pop_total.year == 2024, "population"].sum()), "INE projection, 30 June 2024",
            es="proyección del INE, 30 de junio de 2024")
    fon = pd.read_csv(TIDY / "fonasa_beneficiaries_comuna_year.csv", low_memory=False)
    fon = fon[(fon.match_method != "unmatched") & fon.sex.isin(["HOMBRE", "MUJER"]) & fon.age_band_5y.notna()]
    fon = (fon.assign(cut_comuna=fon.cut_comuna.astype(int)).rename(columns={"age_band_5y": "age_group"})
           .groupby(["year", "cut_comuna", "sex", "age_group"]).beneficiaries.sum().reset_index())
    grd = load_grd()
    log("inputs loaded")

    # ---- commune × year, three denominators -------------------------------------------------------
    cy, cells = grd_commune_year(grd, pop, fon, universe)
    hx = hospital_expected(grd["flow"], universe)
    cy = cy.merge(hx.assign(indicator="grd_eligible"), on=["year", "cut_comuna", "indicator"], how="left")
    main_rows = cy.indicator == "grd_eligible"
    CTL.add("flow_observed_equals_cells", 0, int((cy.loc[main_rows, "observed"].values != cy.loc[main_rows, "observed_flow"].values).sum()),
            "commune × year cells where the flow table and the age–sex table disagree on eligible episodes",
            es="celdas comuna × año en que la tabla de flujos y la tabla por edad y sexo difieren en episodios elegibles")
    nat = cy[main_rows].groupby("year")[["observed", "exp_resident", "exp_fonasa", "exp_episode", "exp_episode_band", "exp_hospital"]].sum()
    for col in ["exp_resident", "exp_fonasa", "exp_episode", "exp_episode_band", "exp_hospital"]:
        CTL.add(f"national_ratio_is_one_{col}", 0.0, float((nat.observed / nat[col] - 1).abs().max()), "largest yearly departure from 1", tol=2e-3,
                es="mayor desviación anual respecto de 1")
    log("commune × year standardisation done")

    # ---- spatial windows and alternative clusters --------------------------------------------------
    reuse = (args.skip_spatial and (PUBLIC / "moran.csv").is_file() and (TIDY / "hotspot_local_full.csv").is_file()
             and (PUBLIC / "geometry.geojson").is_file() and (PUBLIC / "geometry_chile.geojson").is_file())
    if reuse:
        local = pd.read_csv(TIDY / "hotspot_local_full.csv", dtype={"window": str})
        moran = pd.read_csv(PUBLIC / "moran.csv", dtype={"window": str})
        log("spatial tables and geometry reused")
    else:
        shapes = load_shapes()
        order, wq = spatial_weights(shapes)
        local, moran = spatial_windows(cy, order, wq, args.permutations)
        local.to_csv(TIDY / "hotspot_local_full.csv", index=False)       # complete (unmasked), git-ignored
        export_geometry(shapes, defn)
    full = local[(local.window == "full") & (local.basis == "resident")]
    mine = set(full.loc[full.lisa_class == "HH", "cut_comuna"])
    CTL.add("recomputed_cluster_overlap", 12, len(mine & set(defn["hot"])),
            f"published cluster communes that this module also flags (this run flags {len(mine)}: {sorted(mine)})", tol=12,
            es=f"comunas del conglomerado publicado que este módulo también señala (esta ejecución señala {len(mine)}: {sorted(mine)})")
    pub = defn["published"].set_index("cut_comuna")
    both = full.set_index("cut_comuna").join(pub[["observed", "sir_eb"]], rsuffix="_published")
    CTL.add("recomputed_observed_equals_published", 0, int((both.observed != both.observed_published).sum()),
            "communes whose 2019–2024 count differs from spatial_lisa.csv",
            es="comunas cuyo recuento 2019–2024 difiere de spatial_lisa.csv")
    CTL.add("recomputed_eb_ratio_vs_published", 0.0, float((both.sir_eb - both.sir_eb_published).abs().max()),
            "largest absolute difference in the EB ratio (the study rescales once over the window, this module by year)", tol=0.05,
            es="mayor diferencia absoluta en la razón EB (el estudio reescala una vez sobre la ventana y este módulo por año)")
    zone = sorted(xw.loc[xw.cut_region.isin(ZONE_REGIONS), "cut_comuna"])
    in_nb = lambda s: sorted(c for c in s if c // 1000 in (8, 16))                                   # noqa: E731
    alt = {"alt_early": in_nb(local.loc[(local.window == "early") & (local.basis == "resident") & (local.lisa_nominal == "HH"), "cut_comuna"]),
           "alt_late": in_nb(local.loc[(local.window == "late") & (local.basis == "resident") & (local.lisa_nominal == "HH"), "cut_comuna"])}
    units = build_units(defn, alt)
    recoverable = isolated_communes(units, universe)
    CTL.add("communes_recoverable_from_groups", 0, len(recoverable),
            f"single communes whose counts are a linear combination of the published groups of communes {recoverable}",
            es=f"comunas cuyos recuentos son una combinación lineal de los grupos de comunas publicados {recoverable}")
    catalogue = unit_catalogue(units, defn, pop_total)
    write_csv(catalogue, "units.csv")

    # ---- unit × year ---------------------------------------------------------------------------------
    value_cols = ["observed", "exp_resident", "exp_resident_fixed", "exp_fonasa", "exp_episode", "exp_episode_band", "exp_hospital",
                  "population", "fonasa", "episodes"]
    uy = aggregate_units(cy, units, value_cols, ["indicator", "year"])
    for basis in ("resident", "fonasa", "episode"):
        sr = sir_frame(uy.observed.values, uy[f"exp_{basis}"].values)
        uy[f"sir_{basis}"], uy[f"sir_{basis}_lo"], uy[f"sir_{basis}_hi"] = sr.sir.values, sr.sir_lo.values, sr.sir_hi.values
    not_main = uy.indicator != "grd_eligible"
    uy.loc[not_main, ["exp_episode_band", "exp_hospital"]] = np.nan
    uy.loc[uy.indicator == "grd_persons", ["exp_episode", "episodes", "sir_episode", "sir_episode_lo", "sir_episode_hi"]] = np.nan
    write_csv(uy, "unit_year.csv")

    # ---- unit × year × sex × age (exclusive units only) -----------------------------------------
    cells = cells.merge(xw[["cut_comuna", "unit7"]], on="cut_comuna", how="inner")
    cells = cells[cells.sex.isin(["HOMBRE", "MUJER"]) & cells.age_group.isin(AGE_GROUPS)]
    strata = cells.groupby(["indicator", "unit7", "year", "sex", "age_group"])[["count", "episodes"]].sum(min_count=1).reset_index()
    pu = pop.merge(xw[["cut_comuna", "unit7"]], on="cut_comuna").groupby(["unit7", "year", "sex", "age_group"]).population.sum().reset_index()
    fu = fon.merge(xw[["cut_comuna", "unit7"]], on="cut_comuna").groupby(["unit7", "year", "sex", "age_group"]).beneficiaries.sum().reset_index()
    grid = pu[pu.year.isin(YEARS_GRD)].merge(pd.DataFrame({"indicator": list(GRD_INDICATORS) + ["grd_persons"]}), how="cross")
    agesex = grid.merge(strata, on=["indicator", "unit7", "year", "sex", "age_group"], how="left").merge(
        fu, on=["unit7", "year", "sex", "age_group"], how="left").fillna({"count": 0.0}).rename(columns={"unit7": "unit"})

    # ---- REM ---------------------------------------------------------------------------------------
    rem_units, rem_strata = rem_tables(defn, units, pop, universe)
    write_csv(rem_units, "rem_unit_year.csv")
    rem_grid = pu[pu.year.isin(YEARS_REM)].rename(columns={"unit7": "unit"}).merge(
        pd.DataFrame({"indicator": ["a05_autism", "a05_family"]}), how="cross")
    rem_agesex = rem_grid.merge(rem_strata, on=["indicator", "unit", "year", "sex", "age_group"], how="left").fillna({"count": 0.0})
    write_csv(pd.concat([agesex, rem_agesex], ignore_index=True)[["indicator", "unit", "year", "sex", "age_group", "count", "population",
                                                                  "beneficiaries", "episodes"]], "unit_year_agesex.csv")

    # ---- communes: definition, periods, local statistics --------------------------------------------
    traj = hot_trajectory(local, zone)
    communes = xw[["cut_comuna", "name", "cut_region", "region", "health_service", "unit7", "published_lisa_class", "published_quadrant",
                   "published_p", "published_gi_class", "published_sir_eb", "non_continental"]].merge(
        pop_total[pop_total.year == 2024][["cut_comuna", "population"]].rename(columns={"population": "population_2024"}), on="cut_comuna")
    communes["in_zone"] = communes.cut_region.isin(ZONE_REGIONS)
    communes["alt_nominal"] = communes.cut_comuna.isin(defn["nominal"])
    communes["alt_early"] = communes.cut_comuna.isin(alt["alt_early"])
    communes["alt_late"] = communes.cut_comuna.isin(alt["alt_late"])
    communes = communes.merge(traj, on="cut_comuna", how="left")
    write_csv(communes, "communes.csv")

    period = local[local.window.isin(["early", "late", "full"])].copy()
    period = period.merge(xw[["cut_comuna", "name", "cut_region", "unit7"]], on="cut_comuna")
    complete = period[["cut_comuna", "window", "basis", "observed"]].copy()
    period = mask_commune_windows(period, ["sir", "sir_lo", "sir_hi", "sir_eb"])
    CTL.add("commune_counts_one_to_four_published", 0, int(((period.observed > 0) & (period.observed < SMALL)).sum()),
            "rows of commune_period.csv that show a count of one to four events",
            es="filas de commune_period.csv que muestran un recuento de uno a cuatro eventos")
    halves = period[period.window.isin(["early", "late"])].groupby(["cut_comuna", "basis"])["observed"].apply(lambda v: int(v.isna().sum()))
    CTL.add("commune_halves_recoverable_by_subtraction", 0, int((halves == 1).sum()),
            "commune × basis pairs with exactly one blank half-window, which the full window would give away",
            es="pares comuna × base con exactamente una mitad de la ventana en blanco, que la ventana completa dejaría al descubierto")
    CTL.add("commune_rows_blanked", None, int(period.small_cell.sum()),
            f"rows blanked in commune_period.csv, of {len(period)}; {int(((complete.observed > 0) & (complete.observed < SMALL)).sum())} of them hold one to four events",
            es=f"filas en blanco en commune_period.csv, de {len(period)}; {int(((complete.observed > 0) & (complete.observed < SMALL)).sum())} de ellas tienen de uno a cuatro eventos")
    write_csv(period[["cut_comuna", "name", "cut_region", "unit7", "window", "basis", "observed", "expected", "sir", "sir_lo", "sir_hi",
                      "sir_eb", "eb_weight", "small_cell", "quadrant", "lisa_p", "lisa_class", "lisa_nominal", "gi_z", "gi_p", "gi_class",
                      "gi_nominal"]], "commune_period.csv")
    yearly = local[local.window.isin([str(y) for y in YEARS_GRD]) & local.cut_comuna.isin(zone)].copy()
    yearly["year"] = yearly.window.astype(int)
    write_csv(yearly[["cut_comuna", "year", "quadrant", "lisa_p", "lisa_class", "lisa_nominal", "gi_z", "gi_p", "gi_class",
                      "gi_nominal"]], "commune_year_local.csv")
    write_csv(moran, "moran.csv")

    # ---- models ---------------------------------------------------------------------------------------
    models = fit_models(cy, xw)
    write_csv(models, "models.csv")

    # ---- decomposition ----------------------------------------------------------------------------------
    d = uy[uy.indicator == "grd_eligible"].copy()
    d["utilisation"] = d.exp_episode_band / d.exp_resident
    d["hospital_level"] = d.exp_hospital / d.exp_episode_band
    d["within_hospital"] = d.observed / d.exp_hospital
    lo, hi = poisson_limits(d.observed.values)
    d["within_hospital_lo"], d["within_hospital_hi"] = lo / d.exp_hospital, hi / d.exp_hospital
    d["product"] = d.utilisation * d.hospital_level * d.within_hospital
    CTL.add("decomposition_is_exact", 0.0, float((d["product"] - d.sir_resident).abs().max()), "largest |U × H × R − ratio per resident|", tol=1e-9,
            es="mayor |U × H × R − razón por residente|")
    write_csv(d[["unit_type", "unit", "year", "observed", "exp_resident", "exp_episode_band", "exp_hospital", "sir_resident", "sir_resident_lo",
                 "sir_resident_hi", "utilisation", "hospital_level", "within_hospital", "within_hospital_lo", "within_hospital_hi"]],
              "decomposition.csv")
    write_csv(within_hospital(grd["flow"], units), "within_hospital.csv")

    # ---- hospitals, profile, DEIS, geometry ----------------------------------------------------------
    ht = hospital_tables(grd, defn, units)
    write_csv(ht["hospital_year"], "hospital_year.csv")
    write_csv(ht["quarter"], "hospital_quarter.csv")
    write_csv(ht["flows"], "flows.csv")
    write_csv(ht["points"], "hospitals_points.csv")
    write_csv(profile_table(grd, units), "profile.csv")
    write_csv(deis_tables(units, universe), "deis_unit_year.csv")

    # ---- facts and controls ------------------------------------------------------------------------------
    u = uy[uy.indicator == "grd_eligible"].set_index(["unit", "year"])
    facts = {"module": MODULE, "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "cluster_communes": [{"cut_comuna": int(c), "name": xw.set_index("cut_comuna")["name"][c],
                                   "region": xw.set_index("cut_comuna")["region"][c]} for c in defn["hot"]],
             "alternative_clusters": {k: [int(c) for c in v] for k, v in {"alt_nominal": defn["nominal"], **alt}.items()},
             "ratio_resident": {unit: {str(y): round(float(u.sir_resident[(unit, y)]), 4) for y in YEARS_GRD}
                                for unit in ["hotspot", "hot_nuble", "hot_conce", "rest_nuble_biobio", "nuble_biobio", "neighbours", "rest_chile"]},
             "seed": SEED, "permutations": args.permutations, "small_cell_threshold": SMALL}
    (PUBLIC / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
    ctl = CTL.frame()
    write_csv(ctl, "controls.csv")
    write_readme(geometry=not reuse)
    log(f"controls: {int(ctl.match.sum())} of {len(ctl)} hold")
    if not ctl.match.all():
        print(ctl[~ctl.match].to_string(index=False))
    log("done")


if __name__ == "__main__":
    main()
