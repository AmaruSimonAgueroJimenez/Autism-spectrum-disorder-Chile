#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""18_hotspot_extract.py — step 18 of the study pipeline: extraction for the Ñuble–Biobío hotspot follow-up.

The territorial analysis of the study (module 15b, Figure S6) found a cluster of communes with a high
age–sex standardised ratio of hospital episodes carrying an eligible F84 code in the Ñuble and Biobío
regions. This module prepares what is needed to ask whether that cluster rose faster than the country and
than the neighbouring regions, and where its episodes are recorded. It reads the microdata once and writes
aggregated tables only; no episode-level row is ever written.

It depends on pandas and numpy alone (no scipy, no statsmodels), so it can run in a minimal environment
next to the data disk. Rates, models and spatial statistics belong to `19_hotspot_analysis.py`.

Sources (read-only, never copied):
  GRD   <data root>/GRD/GRD_PUBLICO_{2019..2024}.csv            sep='|', one row per episode
  DEIS  <data root>/DEIS/Egresos/{2001..2024}.csv               sep=';', one row per discharge, principal diagnosis
  CAT   <data root>/Autism/DEIS/Establecimientos/establecimientos_salud_vigentes.csv   official establishment catalogue
The data root is `ASESORIAS_DATA_ROOT` (default `/Volumes/Datos/Asesorias_Data`) or `--data-root`.
`--grd-dir` points at another folder holding the same GRD files; `.csv` and `.csv.gz` are both accepted.

Definitions (identical to `01_grd_core.py`, re-implemented so the module is self-contained):
  * episode            one row of the published GRD file; no row is removed.
  * eligible episode   an F84 code other than F84.2 (Rett syndrome) in any of DIAGNOSTICO1..35 after
                       normalisation (no dots or spaces, upper case). `con_rett` keeps the whole F84 family.
  * position           principal = DIAGNOSTICO1; secondary = DIAGNOSTICO2..35.
  * activity           hospitalisation, cma (major ambulatory surgery) or other, from TIPO_ACTIVIDAD.
  * fixed65            the 65 hospitals present in every year 2019–2022 (`grd_fixed_panel_hospitals.csv`).
  * age                floor((FECHA_INGRESO − FECHA_NACIMIENTO) / 365.25); <0 or >110 is unknown.
  * residence          COMUNA as recorded in GRD, linked by normalised name to `comuna_crosswalk.csv`
                       (exact name or documented alias, never fuzzy matching); cut_comuna = -1 when unlinked.
  * person             a valid identifier within one year (CIP_ENCRIPTADO 2019–2023, ID_BENEFICIARIO 2024),
                       placed at the commune, age and sex of its first eligible episode of that year, so
                       that persons add up across communes. Persons are never linked across years.

Outputs (atomic writes into `study/outputs/tidy/`, which git ignores; commune cells are complete here and
are masked only when `19_hotspot_analysis.py` publishes them):
  hotspot_grd_f84_cells.csv        year × commune × sex × age group × activity × fixed65: eligible episodes
  hotspot_grd_all_cells.csv        same keys: all GRD episodes (utilisation denominator)
  hotspot_grd_persons_cells.csv    year × commune × sex × age group: persons, and their eligible episodes
  hotspot_grd_flow_cells.csv       year × hospital × commune × age band × sex × activity: all and eligible episodes
  hotspot_grd_chapter_cells.csv    year × commune × ICD-10 chapter of the principal diagnosis × age band:
                                   all episodes and eligible episodes
  hotspot_grd_monthly_cells.csv    year × discharge month × hospital × commune: all and eligible episodes
  hotspot_grd_profile_cells.csv    year × commune × dimension × level: eligible episodes (position, subcode,
                                   specialty, admission type, provenance, insurance, coding depth, length of stay)
  hotspot_grd_extract_controls.csv expected (published study totals) against observed
  hotspot_deis_f84_cells.csv       year × commune of residence × sex × age band × sector: principal F84 discharges
  hotspot_deis_all_cells.csv       year × commune of residence × age band: all discharges (denominator)
  hotspot_establishments.csv       public establishments: code, name, commune, health service, coordinates
  hotspot_comuna_health_service.csv  commune → health service (the service of most of its public establishments)
  hotspot_extract_runlog.json      provenance of the files read and timings

Usage:
  python3 study/pipeline/18_hotspot_extract.py                         # GRD 2019–2024, DEIS 2001–2024 and the catalogue
  python3 study/pipeline/18_hotspot_extract.py --sources grd --grd-dir /path/with/GRD_PUBLICO_YYYY.csv.gz
  python3 study/pipeline/18_hotspot_extract.py --sources deis --deis-years 2001 2002 2003
A run over some years only (`--grd-years`, `--deis-years`) replaces those years in the tables already written
and keeps the others, so the extraction can be done in several short runs.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
REPO = STUDY.parent
TIDY = STUDY / "outputs" / "tidy"
MODULE = "18_hotspot_extract"
SCRIPT = "study/pipeline/18_hotspot_extract.py"

# `study/config.py` holds the same values; it is not imported because importing it creates the
# manuscript folders as a side effect.
DEFAULT_DATA_ROOT = "/Volumes/Datos/Asesorias_Data"
YEARS_GRD = list(range(2019, 2025))
YEARS_DEIS = list(range(2001, 2025))
F84_FAMILY = {"F84", "F840", "F841", "F842", "F843", "F844", "F845", "F848", "F849"}
F84_ELIGIBLE = F84_FAMILY - {"F842"}
DIAGS = [f"DIAGNOSTICO{i}" for i in range(1, 36)]
ID_CANDIDATES = ["CIP_ENCRIPTADO", "ID_BENEFICIARIO"]
INVALID_ID_VALUES = {"", "0", "-1", "NA", "NAN", "NULL", "DESCONOCIDO", "SIN INFORMACION", "SIN INFORMACIÓN"}
AGE_GROUPS = [f"{i}-{i + 4}" for i in range(0, 80, 5)] + ["80+"]
AGE_BANDS = ["0-4", "5-9", "10-14", "15-19", "20-29", "30-44", "45-64", "65+"]
AGE_BAND_EDGES = [0, 5, 10, 15, 20, 30, 45, 65, np.inf]
DEPTH_BINS = [("1", 1, 1), ("2", 2, 2), ("3", 3, 3), ("4-5", 4, 5), ("6-7", 6, 7), ("8-10", 8, 10), ("11+", 11, 10 ** 6)]
LOS_BINS = [("0", 0, 0), ("1", 1, 1), ("2-3", 2, 3), ("4-7", 4, 7), ("8-14", 8, 14), ("15-30", 15, 30), ("31+", 31, 10 ** 6)]
ICD_CHAPTERS = [
    ("A00", "B99", "I Infectious"), ("C00", "D48", "II Neoplasms"), ("D50", "D89", "III Blood"),
    ("E00", "E90", "IV Endocrine"), ("F00", "F99", "V Mental"), ("G00", "G99", "VI Nervous"),
    ("H00", "H59", "VII Eye"), ("H60", "H95", "VIII Ear"), ("I00", "I99", "IX Circulatory"),
    ("J00", "J99", "X Respiratory"), ("K00", "K93", "XI Digestive"), ("L00", "L99", "XII Skin"),
    ("M00", "M99", "XIII Musculoskeletal"), ("N00", "N99", "XIV Genitourinary"), ("O00", "O99", "XV Pregnancy"),
    ("P00", "P96", "XVI Perinatal"), ("Q00", "Q99", "XVII Congenital"), ("R00", "R99", "XVIII Symptoms"),
    ("S00", "T98", "XIX Injury"), ("V01", "Y98", "XX External"), ("Z00", "Z99", "XXI Health services"),
    ("U00", "U99", "XXII Special"),
]
# Published totals of the study (study/config.py CONTROLS and outputs/tidy/grd_territory.csv).
CONTROL_RECORDS = {2019: 1151475, 2020: 781912, 2021: 816909, 2022: 932839, 2023: 1039587, 2024: 1085813}
CONTROL_F84_FAMILY = {2019: 2385, 2020: 1633, 2021: 2399, 2022: 3912, 2023: 6473, 2024: 8818}
CONTROL_F84_ELIGIBLE = {2019: 2334, 2020: 1609, 2021: 2367, 2022: 3859, 2023: 6423, 2024: 8731}
CONTROL_F84_PRINCIPAL = {2019: 241, 2020: 163, 2021: 189, 2022: 304, 2023: 366, 2024: 401}
COMUNA_ALIASES = {"COIHAIQUE": "COYHAIQUE", "CON CON": "CONCON", "AISEN": "AYSEN", "AYSEN": "AYSEN",
                  "MARCHIGUE": "MARCHIHUE", "PAIHUANO": "PAIGUANO"}
T0 = time.time()


def log(msg: str) -> None:
    print(f"[{time.time() - T0:7.1f}s] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------
def atomic_write_csv(df: pd.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    try:
        df.to_csv(tmp, index=False)
        try:
            os.replace(tmp, path)
        except PermissionError:                 # folders where a file may be rewritten but not replaced or deleted
            shutil.copyfile(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return path


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def normalize_name(value: object) -> str:
    """Same folding as `scripts/epi_helpers.normalize_name` (accents, case, punctuation, known aliases)."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    text = strip_accents(str(value)).upper().replace("'", " ").replace("-", " ")
    text = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", text)).strip()
    return COMUNA_ALIASES.get(text, text)


def comuna_lookup() -> dict[str, int]:
    """Explicit name → CUT link from `comuna_crosswalk.csv` (exact names and documented aliases only)."""
    xw = pd.read_csv(TIDY / "comuna_crosswalk.csv", dtype=str)
    lookup: dict[str, int] = {}
    for r in xw.itertuples():
        lookup[r.comuna_norm] = int(r.cut_comuna)
        if isinstance(r.aliases_norm, str) and r.aliases_norm.strip():
            for alias in r.aliases_norm.split("|"):
                alias = alias.strip()
                if alias and alias not in lookup:
                    lookup[alias] = int(r.cut_comuna)
    return lookup


def normalise_codes(series: pd.Series) -> np.ndarray:
    out = (series.fillna("").astype(object).str.replace(".", "", regex=False).str.replace(" ", "", regex=False)
           .str.strip().str.upper())
    return out.to_numpy(dtype=object)


def classify_activity(raw: str) -> str:
    key = strip_accents(raw or "").upper().strip()
    if key == "HOSPITALIZACION":
        return "hospitalisation"
    if key.startswith("CIRUGIA MAYOR AMBULATORIA"):
        return "cma"
    return "other"


def parse_dates(series: pd.Series) -> pd.Series:
    """Only the two formats observed in GRD (YYYY-MM-DD and DD-MM-YYYY); anything else is NaT."""
    s = series.fillna("").astype(object).str.strip()
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    iso = s.str.match(r"^\d{4}-\d{2}-\d{2}$").to_numpy(dtype=bool)
    dmy = s.str.match(r"^\d{2}-\d{2}-\d{4}$").to_numpy(dtype=bool)
    if iso.any():
        out.loc[iso] = pd.to_datetime(s.loc[iso], format="%Y-%m-%d", errors="coerce")
    if dmy.any():
        out.loc[dmy] = pd.to_datetime(s.loc[dmy], format="%d-%m-%Y", errors="coerce")
    return out


def chapter_of(code3: str) -> str:
    for start, end, label in ICD_CHAPTERS:
        if start <= code3 <= end:
            return label
    return "Other or invalid"


def bin_label(values: np.ndarray, bins: list[tuple[str, int, int]], missing: str = "unknown") -> np.ndarray:
    out = np.full(len(values), missing, dtype=object)
    for label, lo, hi in bins:
        out[(values >= lo) & (values <= hi)] = label
    return out


def clean_text(series: pd.Series) -> np.ndarray:
    return series.fillna("").astype(object).str.strip().str.upper().replace("", "(blank)").to_numpy(dtype=object)


def source_record(path: Path) -> dict:
    stat = path.stat()
    return {"path": str(path), "bytes": stat.st_size,
            "mtime_utc": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(timespec="seconds")}


# ---------------------------------------------------------------------------
# GRD
# ---------------------------------------------------------------------------
GRD_EXTRA = ["SEXO", "FECHA_NACIMIENTO", "COMUNA", "PREVISION", "TIPO_PROCEDENCIA", "TIPO_INGRESO",
             "ESPECIALIDAD_MEDICA", "TIPO_ACTIVIDAD", "FECHA_INGRESO", "FECHAALTA"]


def find_grd(grd_dir: Path, year: int) -> Path:
    for name in (f"GRD_PUBLICO_{year}.csv", f"GRD_PUBLICO_{year}.csv.gz"):
        if (grd_dir / name).is_file():
            return grd_dir / name
    raise FileNotFoundError(f"GRD_PUBLICO_{year}.csv[.gz] not found in {grd_dir}; is the data disk mounted?")


def read_grd_year(year: int, grd_dir: Path, lookup: dict[str, int], fixed: set[str], chunksize: int) -> dict:
    path = find_grd(grd_dir, year)
    header = pd.read_csv(path, sep="|", nrows=0).columns.tolist()
    id_cols = [c for c in ID_CANDIDATES if c in header]
    if len(id_cols) != 1:
        raise ValueError(f"{path.name}: expected exactly one identifier column, found {id_cols}")
    id_col = id_cols[0]
    usecols = ["COD_HOSPITAL", id_col] + GRD_EXTRA + DIAGS
    missing = sorted(set(usecols) - set(header))
    if missing:
        raise ValueError(f"{path.name}: missing columns {missing}")

    t0 = time.perf_counter()
    all_parts, flow_parts, chap_parts, month_parts, f84_parts = [], [], [], [], []
    n_rows = 0
    chapter_cache: dict[str, str] = {}
    comuna_cache: dict[str, int] = {}
    unmatched: dict[str, int] = {}
    for chunk in pd.read_csv(path, sep="|", usecols=usecols, dtype=str, chunksize=chunksize, encoding="utf-8",
                             encoding_errors="replace"):
        n = len(chunk)
        n_rows += n
        hosp = chunk["COD_HOSPITAL"].fillna("").astype(object).str.strip().to_numpy(dtype=object)
        raw_act = chunk["TIPO_ACTIVIDAD"].fillna("").astype(object).str.strip()
        act_map = {v: classify_activity(v) for v in raw_act.unique()}
        activity = raw_act.map(act_map).to_numpy(dtype=object)
        raw_sex = chunk["SEXO"].fillna("").astype(object).str.strip().str.upper()
        sex = raw_sex.map({"HOMBRE": "HOMBRE", "MUJER": "MUJER", "1": "HOMBRE", "2": "MUJER"}).fillna("unknown").to_numpy(dtype=object)
        birth = parse_dates(chunk["FECHA_NACIMIENTO"])
        adm = parse_dates(chunk["FECHA_INGRESO"])
        dis = parse_dates(chunk["FECHAALTA"])
        age = np.floor((adm - birth).dt.days.to_numpy(dtype=float) / 365.25)
        age = np.where((age < 0) | (age > 110), np.nan, age)
        age_group = pd.cut(age, bins=list(range(0, 85, 5)) + [np.inf], right=False, labels=AGE_GROUPS).astype(object)
        age_group = np.where(pd.isna(age_group), "unknown", age_group).astype(object)
        age_band = pd.cut(age, bins=AGE_BAND_EDGES, right=False, labels=AGE_BANDS).astype(object)
        age_band = np.where(pd.isna(age_band), "unknown", age_band).astype(object)
        # residence
        raw_com = chunk["COMUNA"].fillna("").astype(object).str.strip()
        for v in raw_com.unique():
            if v not in comuna_cache:
                comuna_cache[v] = lookup.get(normalize_name(v), -1)
        cut = raw_com.map(comuna_cache).to_numpy(dtype=np.int64)
        # diagnoses: depth over all rows; normalised codes only where needed
        diag_raw = chunk[DIAGS]
        nonempty = np.zeros((n, len(DIAGS)), dtype=bool)
        cand = np.zeros(n, dtype=bool)
        for j, col in enumerate(DIAGS):
            s = diag_raw[col]
            present = s.notna().to_numpy()
            if present.any():
                stripped = s[present].astype(object).str.replace(".", "", regex=False).str.replace(" ", "", regex=False).str.strip()
                ne = (stripped != "").to_numpy()
                nonempty[np.flatnonzero(present)[ne], j] = True
                hit = stripped.str.upper().str.startswith("F84").to_numpy()
                cand[np.flatnonzero(present)[hit]] = True
        depth = nonempty.sum(axis=1).astype(int)
        principal = normalise_codes(chunk["DIAGNOSTICO1"])
        code3 = np.array([c[:3] for c in principal], dtype=object)
        for c in np.unique(code3):
            if c not in chapter_cache:
                chapter_cache[c] = chapter_of(c) if re.fullmatch(r"[A-Z]\d{2}", c or "") else "Other or invalid"
        chapter = np.array([chapter_cache[c] for c in code3], dtype=object)
        month = dis.dt.month.fillna(0).astype(int).to_numpy()
        is_fixed = np.isin(hosp, list(fixed))

        base = pd.DataFrame({"COD_HOSPITAL": hosp, "cut_comuna": cut, "sex": sex, "age_group": age_group,
                             "age_band": age_band, "activity": activity, "fixed65": is_fixed, "depth": depth,
                             "chapter": chapter, "month": month})
        # eligible episodes of this chunk
        elig_any = np.zeros(n, dtype=bool); elig_pri = np.zeros(n, dtype=bool)
        fam_any = np.zeros(n, dtype=bool); fam_pri = np.zeros(n, dtype=bool); f840 = np.zeros(n, dtype=bool)
        if cand.any():
            idx = np.flatnonzero(cand)
            sub = np.empty((len(idx), len(DIAGS)), dtype=object)
            for j, col in enumerate(DIAGS):
                sub[:, j] = normalise_codes(diag_raw[col].iloc[idx])
            pri_e = np.isin(sub[:, 0], list(F84_ELIGIBLE)); sec_e = np.isin(sub[:, 1:], list(F84_ELIGIBLE)).any(axis=1)
            pri_f = np.isin(sub[:, 0], list(F84_FAMILY)); sec_f = np.isin(sub[:, 1:], list(F84_FAMILY)).any(axis=1)
            elig_any[idx] = pri_e | sec_e; elig_pri[idx] = pri_e
            fam_any[idx] = pri_f | sec_f; fam_pri[idx] = pri_f
            f840[idx] = (sub == "F840").any(axis=1)
            keep = fam_any[idx]
            if keep.any():
                kidx = idx[keep]; ksub = sub[keep]
                ids = chunk[id_col].fillna("").astype(object).str.strip()
                los = (dis - adm).dt.days.to_numpy(dtype=float)[kidx]
                subcodes = ["|".join(sorted({c for c in row if c in F84_FAMILY})) for row in ksub]
                f84_parts.append(pd.DataFrame({
                    "year": year, "COD_HOSPITAL": hosp[kidx], "cut_comuna": cut[kidx], "comuna_raw": raw_com.to_numpy(dtype=object)[kidx],
                    "sex": sex[kidx], "age": age[kidx], "age_group": age_group[kidx], "age_band": age_band[kidx],
                    "activity": activity[kidx], "fixed65": is_fixed[kidx], "depth": depth[kidx], "chapter": chapter[kidx],
                    "code3": code3[kidx], "month": month[kidx],
                    "elig_any": elig_any[kidx], "elig_principal": elig_pri[kidx], "elig_secondary": sec_e[keep],
                    "fam_any": fam_any[kidx], "fam_principal": fam_pri[kidx], "f840_any": f840[kidx], "subcodes": subcodes,
                    "id": ids.to_numpy(dtype=object)[kidx],
                    "id_valid": (~ids.str.upper().isin(INVALID_ID_VALUES)).to_numpy(dtype=bool)[kidx],
                    "adm": adm.to_numpy()[kidx], "los": los,
                    "specialty": clean_text(chunk["ESPECIALIDAD_MEDICA"])[kidx],
                    "admission_type": clean_text(chunk["TIPO_INGRESO"])[kidx],
                    "provenance": clean_text(chunk["TIPO_PROCEDENCIA"])[kidx],
                    "insurance": clean_text(chunk["PREVISION"])[kidx],
                }))
        base["elig_any"] = elig_any; base["elig_principal"] = elig_pri
        # aggregates of every episode
        all_parts.append(base.groupby(["cut_comuna", "sex", "age_group", "activity", "fixed65"], observed=True)
                         .size().rename("n_episodes").reset_index())
        flow_parts.append(base.groupby(["COD_HOSPITAL", "cut_comuna", "age_band", "sex", "activity"], observed=True)
                          .agg(n_episodes=("depth", "size"), depth_sum=("depth", "sum"),
                               n_eligible=("elig_any", "sum"), n_eligible_principal=("elig_principal", "sum")).reset_index())
        chap_parts.append(base.groupby(["cut_comuna", "chapter", "age_band"], observed=True)
                          .agg(n_episodes=("depth", "size"), n_eligible=("elig_any", "sum")).reset_index())
        month_parts.append(base.groupby(["month", "COD_HOSPITAL", "cut_comuna"], observed=True)
                           .agg(n_episodes=("depth", "size"), depth_sum=("depth", "sum"), n_eligible=("elig_any", "sum")).reset_index())
        for v, k in raw_com[cut == -1].value_counts().items():
            unmatched[v] = unmatched.get(v, 0) + int(k)

    def collapse(parts, keys):
        d = pd.concat(parts, ignore_index=True)
        return d.groupby(keys, observed=True).sum(numeric_only=True).reset_index().assign(year=year)

    out = dict(year=year, n_rows=n_rows, id_col=id_col, source=source_record(path),
               all=collapse(all_parts, ["cut_comuna", "sex", "age_group", "activity", "fixed65"]),
               flow=collapse(flow_parts, ["COD_HOSPITAL", "cut_comuna", "age_band", "sex", "activity"]),
               chapter=collapse(chap_parts, ["cut_comuna", "chapter", "age_band"]),
               month=collapse(month_parts, ["month", "COD_HOSPITAL", "cut_comuna"]),
               f84=pd.concat(f84_parts, ignore_index=True) if f84_parts else pd.DataFrame(),
               unmatched=unmatched, seconds=time.perf_counter() - t0)
    log(f"GRD {year}: {n_rows:,} rows; {int(out['f84'].elig_any.sum()):,} eligible episodes "
        f"({int(out['f84'].fam_any.sum()):,} with Rett); {out['seconds']:.0f} s")
    return out


def grd_outputs(years_data: list[dict]) -> dict[str, pd.DataFrame]:
    f84 = pd.concat([d["f84"] for d in years_data], ignore_index=True)
    elig = f84[f84.elig_any].copy()
    out: dict[str, pd.DataFrame] = {}
    keys = ["year", "cut_comuna", "sex", "age_group", "activity", "fixed65"]
    cells = f84.groupby(keys, observed=True).agg(
        n_eligible=("elig_any", "sum"), n_eligible_principal=("elig_principal", "sum"),
        n_family=("fam_any", "sum"), n_family_principal=("fam_principal", "sum"), n_f840=("f840_any", "sum")).reset_index()
    out["hotspot_grd_f84_cells"] = cells
    out["hotspot_grd_all_cells"] = pd.concat([d["all"] for d in years_data], ignore_index=True)[keys + ["n_episodes"]]
    out["hotspot_grd_flow_cells"] = pd.concat([d["flow"] for d in years_data], ignore_index=True)[
        ["year", "COD_HOSPITAL", "cut_comuna", "age_band", "sex", "activity", "n_episodes", "depth_sum", "n_eligible", "n_eligible_principal"]]
    out["hotspot_grd_chapter_cells"] = pd.concat([d["chapter"] for d in years_data], ignore_index=True)[
        ["year", "cut_comuna", "chapter", "age_band", "n_episodes", "n_eligible"]]
    out["hotspot_grd_monthly_cells"] = pd.concat([d["month"] for d in years_data], ignore_index=True)[
        ["year", "month", "COD_HOSPITAL", "cut_comuna", "n_episodes", "depth_sum", "n_eligible"]]

    # persons: valid identifiers within the year, placed at their first eligible episode of that year
    valid = elig[elig.id_valid].sort_values(["year", "id", "adm"], kind="mergesort")
    first = valid.drop_duplicates(["year", "id"], keep="first")
    n_ep = valid.groupby(["year", "id"]).size().rename("n_episodes_person").reset_index()
    first = first.merge(n_ep, on=["year", "id"], how="left")
    pers = first.groupby(["year", "cut_comuna", "sex", "age_group"], observed=True).agg(
        n_persons=("id", "size"), n_episodes_of_persons=("n_episodes_person", "sum"),
        n_persons_repeat=("n_episodes_person", lambda s: int((s > 1).sum()))).reset_index()
    out["hotspot_grd_persons_cells"] = pers

    # profile of eligible episodes, one dimension at a time
    prof = []
    e = elig.copy()
    e["position"] = np.where(e.elig_principal & e.elig_secondary, "principal_and_secondary",
                             np.where(e.elig_principal, "principal", "secondary_only"))
    e["depth_bin"] = bin_label(e.depth.to_numpy(), DEPTH_BINS)
    e["los_bin"] = np.where(e.activity.eq("hospitalisation") & e.los.notna() & (e.los >= 0),
                            bin_label(e.los.fillna(-1).to_numpy(), LOS_BINS), "not hospitalisation or no dates")
    e["principal_code3"] = np.where(e.position.eq("secondary_only"), e.code3, "F84 principal")
    for dim in ["position", "activity", "chapter", "principal_code3", "specialty", "admission_type", "provenance",
                "insurance", "depth_bin", "los_bin", "age_band", "sex"]:
        g = e.groupby(["year", "cut_comuna", dim], observed=True).size().rename("n_eligible").reset_index()
        prof.append(g.rename(columns={dim: "level"}).assign(dimension=dim))
    sub = e[["year", "cut_comuna", "subcodes"]].assign(level=e.subcodes.str.split("|")).explode("level")
    sub = sub[sub.level.isin(F84_ELIGIBLE)]
    prof.append(sub.groupby(["year", "cut_comuna", "level"]).size().rename("n_eligible").reset_index().assign(dimension="subcode"))
    los = e[e.activity.eq("hospitalisation") & e.los.notna() & (e.los >= 0)]
    prof.append(los.groupby(["year", "cut_comuna"]).agg(n_eligible=("los", "size"), value_sum=("los", "sum")).reset_index()
                .assign(dimension="los_days_sum", level="hospitalisation with valid dates"))
    prof.append(e.groupby(["year", "cut_comuna"]).agg(n_eligible=("depth", "size"), value_sum=("depth", "sum")).reset_index()
                .assign(dimension="depth_sum", level="all eligible"))
    profile = pd.concat(prof, ignore_index=True).sort_values("year", kind="stable").reset_index(drop=True)   # year blocks, as every table
    out["hotspot_grd_profile_cells"] = profile[["year", "cut_comuna", "dimension", "level", "n_eligible"] +
                                               (["value_sum"] if "value_sum" in profile else [])]

    # controls against the published study totals
    rows = []
    def add(name, year, expected, observed, note):
        rows.append({"control": name, "year": year, "expected": expected, "observed": observed,
                     "match": (expected is None) or (int(expected) == int(observed)), "note": note})
    for d in years_data:
        y = d["year"]; f = d["f84"]
        add("grd_records_total", y, CONTROL_RECORDS.get(y), d["n_rows"], "rows of the published GRD file")
        add("grd_f84_family_any", y, CONTROL_F84_FAMILY.get(y), int(f.fam_any.sum()), "whole F84 family, any position")
        add("grd_f84_eligible_any", y, CONTROL_F84_ELIGIBLE.get(y), int(f.elig_any.sum()), "F84 other than F84.2, any position")
        add("grd_f84_family_principal", y, CONTROL_F84_PRINCIPAL.get(y), int(f.fam_principal.sum()), "whole F84 family, principal")
        add("grd_all_cells_sum", y, d["n_rows"], int(d["all"].n_episodes.sum()), "all-episode cells add up to the file")
        add("grd_flow_cells_sum", y, d["n_rows"], int(d["flow"].n_episodes.sum()), "flow cells add up to the file")
        add("grd_flow_eligible_sum", y, int(f.elig_any.sum()), int(d["flow"].n_eligible.sum()), "eligible episodes in the flow cells")
        add("grd_eligible_unlinked_residence", y, None, int((f.elig_any & (f.cut_comuna == -1)).sum()),
            "eligible episodes whose COMUNA does not link to the crosswalk: " +
            "|".join(sorted(set(f.loc[f.elig_any & (f.cut_comuna == -1), "comuna_raw"]))))
        add("grd_all_unlinked_residence", y, None, int(sum(d["unmatched"].values())),
            "all episodes with unlinked COMUNA: " + "; ".join(f"{k or '(blank)'}={v}" for k, v in sorted(d["unmatched"].items(), key=lambda kv: -kv[1])[:8]))
        add("grd_persons_first_episode", y, None, int(out["hotspot_grd_persons_cells"].query("year == @y").n_persons.sum()),
            "valid identifiers with an eligible episode, each counted once at its first episode of the year")
        add("grd_eligible_invalid_id", y, None, int((f.elig_any & ~f.id_valid).sum()), "eligible episodes without a valid identifier")
    ctl = pd.DataFrame(rows)
    ctl["expected"] = ctl.expected.astype("Int64")          # whole numbers, blank when there is no published reference
    ctl["observed"] = ctl.observed.astype("Int64")
    out["hotspot_grd_extract_controls"] = pd.concat([ctl, territory_check(cells)], ignore_index=True)
    return out


def territory_check(cells: pd.DataFrame) -> pd.DataFrame:
    """One control row: commune × year cells of eligible episodes that differ from the published commune table."""
    terr_path = TIDY / "grd_territory.csv"
    if not terr_path.is_file():
        return pd.DataFrame(columns=["control", "year", "expected", "observed", "match", "note"])
    terr = pd.read_csv(terr_path)
    t = terr[(terr.level == "comuna") & (terr.panel == "observed") & (terr.position == "any") &
             (terr.variant == "sin_rett") & (terr.match_method != "unmatched")].copy()
    t["cut_comuna"] = t.cut_comuna.astype(int)
    c = cells.assign(year=pd.to_numeric(cells.year), cut_comuna=pd.to_numeric(cells.cut_comuna), n_eligible=pd.to_numeric(cells.n_eligible))
    years = sorted(c.year.unique())
    mine = c[c.cut_comuna > 0].groupby(["year", "cut_comuna"]).n_eligible.sum()
    theirs = t[t.year.isin(years)].groupby(["year", "cut_comuna"]).n_episodes.sum()
    both = pd.concat([mine.rename("mine"), theirs.rename("theirs")], axis=1).fillna(0)
    differ = int((both.mine != both.theirs).sum())
    return pd.DataFrame([{"control": "grd_territory_commune_year_cells", "year": "all", "expected": 0, "observed": differ, "match": differ == 0,
                          "note": "commune × year cells that differ from outputs/tidy/grd_territory.csv (sin_rett, any position, observed "
                                  f"panel), years {years[0]}–{years[-1]}"}])


def merge_years(new: pd.DataFrame, path: Path, years: list[int]) -> pd.DataFrame:
    """Keep the rows of the other years already in `path` and replace those of `years` with `new`.

    The stored rows are read back as text, so a file assembled from partial runs is the same, byte for byte,
    as the file a single run over every year writes."""
    if not path.is_file():
        return new
    old = pd.read_csv(path, dtype=str, keep_default_na=False)
    old = old[~old.year.isin([str(y) for y in years])]
    both = pd.concat([old, new.astype(object).where(new.notna(), "")], ignore_index=True)
    order = pd.to_numeric(both.year, errors="coerce").fillna(np.inf)          # the control over every year sorts last
    return both.iloc[np.argsort(order.to_numpy(), kind="stable")].reset_index(drop=True)


# ---------------------------------------------------------------------------
# DEIS discharges (principal diagnosis only), 2001–2024
# ---------------------------------------------------------------------------
def deis_age_band(label: str) -> str:
    """Harmonise the two age codings of the DEIS files (ten-year bands to 2023, detailed bands in 2024)."""
    s = strip_accents(str(label)).upper().strip()
    if s in {"", "*", "NAN"} or "IGNORAD" in s or "DESCONOC" in s:
        return "unknown"
    if "MENOR" in s or "DIAS" in s or "MES" in s:
        return "0-9"
    m = re.match(r"^(\d+)\s*(A|Y)\s*(\d+|MAS)", s)
    if not m:
        return "unknown"
    lo = int(m.group(1))
    if lo < 10:
        return "0-9"
    if lo < 20:
        return "10-19"
    if lo < 40:
        return "20-39"
    if lo < 60:
        return "40-59"
    return "60+"


def read_deis_year(year: int, deis_dir: Path, lookup_code: dict[str, int], lookup_name: dict[str, int]) -> dict:
    path = deis_dir / f"{year}.csv"
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found; is the data disk mounted?")
    header = pd.read_csv(path, sep=";", nrows=0, encoding="latin-1").columns.tolist()
    sector_col = next(c for c in header if c.startswith("PERTENENCIA_ESTABLECIMIENTO"))
    usecols = [sector_col, "SEXO", "GRUPO_EDAD", "COMUNA_RESIDENCIA", "GLOSA_COMUNA_RESIDENCIA", "DIAG1"]
    t0 = time.perf_counter()
    all_parts, f84_parts = [], []
    n_rows = 0
    cache: dict[tuple[str, str], int] = {}
    band_cache: dict[str, str] = {}
    for chunk in pd.read_csv(path, sep=";", usecols=usecols, dtype=str, chunksize=500_000, encoding="latin-1"):
        n_rows += len(chunk)
        code = chunk["COMUNA_RESIDENCIA"].fillna("").astype(object).str.strip().str.zfill(5)
        name = chunk["GLOSA_COMUNA_RESIDENCIA"].fillna("").astype(object).str.strip()
        pairs = pd.MultiIndex.from_arrays([code, name]).unique()
        for c, nm in pairs:
            if (c, nm) not in cache:
                # The name is tried first: before 2018 the communes of Ñuble carried Biobío codes (084xx).
                cache[(c, nm)] = lookup_name.get(normalize_name(nm), lookup_code.get(c, -1))
        cut = np.array([cache[k] for k in zip(code, name)], dtype=np.int64)
        for v in chunk["GRUPO_EDAD"].fillna("").unique():
            if v not in band_cache:
                band_cache[v] = deis_age_band(v)
        band = chunk["GRUPO_EDAD"].fillna("").map(band_cache).to_numpy(dtype=object)
        sex = chunk["SEXO"].fillna("").astype(object).str.strip().str.upper().map(
            {"HOMBRE": "HOMBRE", "MUJER": "MUJER", "1": "HOMBRE", "2": "MUJER"}).fillna("unknown").to_numpy(dtype=object)
        sector = np.where(chunk[sector_col].fillna("").str.startswith("Pertenecientes"), "SNSS", "non-SNSS")
        diag = normalise_codes(chunk["DIAG1"])
        base = pd.DataFrame({"cut_comuna": cut, "sex": sex, "age_band": band, "sector": sector, "diag": diag})
        all_parts.append(base.groupby(["cut_comuna", "age_band"], observed=True).size().rename("n_discharges").reset_index())
        hit = base[np.isin(base.diag, list(F84_FAMILY))]
        if len(hit):
            hit = hit.assign(eligible=np.isin(hit.diag, list(F84_ELIGIBLE)))
            f84_parts.append(hit.groupby(["cut_comuna", "sex", "age_band", "sector"], observed=True)
                             .agg(n_family=("diag", "size"), n_eligible=("eligible", "sum")).reset_index())
    alld = pd.concat(all_parts, ignore_index=True).groupby(["cut_comuna", "age_band"], observed=True).n_discharges.sum().reset_index().assign(year=year)
    f84 = (pd.concat(f84_parts, ignore_index=True).groupby(["cut_comuna", "sex", "age_band", "sector"], observed=True)
           .sum(numeric_only=True).reset_index().assign(year=year)) if f84_parts else pd.DataFrame(
        columns=["cut_comuna", "sex", "age_band", "sector", "n_family", "n_eligible", "year"])
    log(f"DEIS {year}: {n_rows:,} discharges; {int(f84.n_eligible.sum()) if len(f84) else 0} with an eligible principal F84; "
        f"{time.perf_counter() - t0:.0f} s")
    return dict(year=year, n_rows=n_rows, all=alld, f84=f84, source=source_record(path),
                unlinked=int(alld.loc[alld.cut_comuna == -1, "n_discharges"].sum()))


# ---------------------------------------------------------------------------
# Establishment catalogue: hospital locations and the health service of each commune
# ---------------------------------------------------------------------------
def read_catalogue(path: Path, lookup_code: dict[str, int]) -> dict:
    est = pd.read_csv(path, sep=";", dtype=str, encoding="utf-8", encoding_errors="replace")
    est["cut_comuna"] = est.ComunaCodigo.fillna("").str.strip().str.zfill(5).map(lookup_code)
    est["health_service"] = est["SeremiSaludGlosa_ServicioDeSaludGlosa"].fillna("").str.strip()
    public = est[est.TipoPertenenciaEstabGlosa.fillna("").str.startswith("Perteneciente") &
                 est.health_service.str.startswith("Servicio de Salud") & ~est.health_service.str.contains("No Aplica") &
                 est.cut_comuna.notna()].copy()
    public["cut_comuna"] = public.cut_comuna.astype(int)
    out = public[["EstablecimientoCodigo", "EstablecimientoGlosa", "cut_comuna", "health_service", "TipoEstablecimientoGlosa",
                  "NivelAtencionEstabglosa", "NivelComplejidadEstabGlosa", "Latitud", "Longitud", "EstadoFuncionamiento"]].rename(
        columns={"EstablecimientoCodigo": "code", "EstablecimientoGlosa": "name", "TipoEstablecimientoGlosa": "type",
                 "NivelAtencionEstabglosa": "care_level", "NivelComplejidadEstabGlosa": "complexity",
                 "Latitud": "latitude", "Longitud": "longitude", "EstadoFuncionamiento": "status"})
    for col in ("latitude", "longitude"):
        out[col] = pd.to_numeric(out[col].str.replace(",", ".", regex=False), errors="coerce")
    counts = public.groupby(["cut_comuna", "health_service"]).size().rename("n_establishments").reset_index()
    service = (counts.sort_values(["cut_comuna", "n_establishments", "health_service"], ascending=[True, False, True])
               .drop_duplicates("cut_comuna").reset_index(drop=True))
    service["n_services_in_commune"] = service.cut_comuna.map(counts.groupby("cut_comuna").size())
    log(f"catalogue: {len(out):,} public establishments; {service.cut_comuna.nunique()} communes linked to a health service")
    return dict(establishments=out.sort_values("code").reset_index(drop=True), service=service, source=source_record(path))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sources", nargs="+", default=["grd", "deis", "catalogue"], choices=["grd", "deis", "catalogue"])
    parser.add_argument("--catalogue", default=None, help="establecimientos_salud_vigentes.csv (default under <data root>/Autism)")
    parser.add_argument("--data-root", default=os.environ.get("ASESORIAS_DATA_ROOT", DEFAULT_DATA_ROOT))
    parser.add_argument("--grd-dir", default=None, help="folder with GRD_PUBLICO_YYYY.csv or .csv.gz (default <data root>/GRD)")
    parser.add_argument("--grd-years", nargs="+", type=int, default=YEARS_GRD)
    parser.add_argument("--deis-years", nargs="+", type=int, default=YEARS_DEIS)
    parser.add_argument("--chunksize", type=int, default=200_000)
    args = parser.parse_args()

    root = Path(args.data_root)
    lookup = comuna_lookup()
    xw = pd.read_csv(TIDY / "comuna_crosswalk.csv", dtype=str)
    runlog = {"module": MODULE, "script": SCRIPT, "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "pandas": pd.__version__, "numpy": np.__version__, "sources": {}}

    if "grd" in args.sources:
        grd_dir = Path(args.grd_dir) if args.grd_dir else root / "GRD"
        fixed = pd.read_csv(TIDY / "grd_fixed_panel_hospitals.csv", dtype=str)
        fixed = set(fixed.loc[fixed.in_fixed_panel.astype(str).str.lower().eq("true"), "COD_HOSPITAL"])
        assert len(fixed) == 65, len(fixed)
        years_data = [read_grd_year(y, grd_dir, lookup, fixed, args.chunksize) for y in sorted(args.grd_years)]
        outputs = grd_outputs(years_data)
        if set(args.grd_years) != set(YEARS_GRD):          # partial runs replace only their own years
            for name in outputs:
                if name != "hotspot_grd_extract_controls":
                    outputs[name] = merge_years(outputs[name], TIDY / f"{name}.csv", args.grd_years)
            ctl = outputs["hotspot_grd_extract_controls"]
            ctl = merge_years(ctl[ctl.year.astype(str) != "all"], TIDY / "hotspot_grd_extract_controls.csv", args.grd_years)
            ctl = ctl[ctl.year.astype(str) != "all"]
            outputs["hotspot_grd_extract_controls"] = pd.concat([ctl, territory_check(outputs["hotspot_grd_f84_cells"])], ignore_index=True)
        for name, frame in outputs.items():
            atomic_write_csv(frame, TIDY / f"{name}.csv")
            log(f"wrote {name}.csv ({len(frame):,} rows)")
        ctl = outputs["hotspot_grd_extract_controls"]
        bad = ctl[~ctl.match.astype(str).str.lower().eq("true")]
        log(f"GRD controls: {len(ctl) - len(bad)} of {len(ctl)} reproduce the published totals")
        if len(bad):
            print(bad.to_string(index=False))
        runlog["sources"]["grd"] = {str(d["year"]): {**d["source"], "rows": d["n_rows"], "identifier": d["id_col"],
                                                      "seconds": round(d["seconds"], 1)} for d in years_data}

    if "deis" in args.sources:
        deis_dir = root / "DEIS" / "Egresos"
        lookup_code = dict(zip(xw.deis_code.str.zfill(5), xw.cut_comuna.astype(int)))
        deis = [read_deis_year(y, deis_dir, lookup_code, lookup) for y in args.deis_years]
        merge_existing = set(args.deis_years) != set(YEARS_DEIS)
        for name, key in (("hotspot_deis_all_cells", "all"), ("hotspot_deis_f84_cells", "f84")):
            frame = pd.concat([d[key] for d in deis], ignore_index=True)
            path = TIDY / f"{name}.csv"
            if merge_existing and path.is_file():        # partial runs replace only their own years
                old = pd.read_csv(path)
                frame = pd.concat([old[~old.year.isin(args.deis_years)], frame], ignore_index=True)
            frame = frame.sort_values(["year", "cut_comuna"]).reset_index(drop=True)
            atomic_write_csv(frame, path)
            log(f"wrote {name}.csv ({len(frame):,} rows)")
        runlog["sources"]["deis"] = {str(d["year"]): {**d["source"], "rows": d["n_rows"], "unlinked_residence": d["unlinked"]}
                                      for d in deis}

    if "catalogue" in args.sources:
        cat_path = Path(args.catalogue) if args.catalogue else root / "Autism" / "DEIS" / "Establecimientos" / "establecimientos_salud_vigentes.csv"
        cat = read_catalogue(cat_path, dict(zip(xw.deis_code.str.zfill(5), xw.cut_comuna.astype(int))))
        atomic_write_csv(cat["establishments"], TIDY / "hotspot_establishments.csv")
        atomic_write_csv(cat["service"], TIDY / "hotspot_comuna_health_service.csv")
        runlog["sources"]["catalogue"] = {"establecimientos_salud_vigentes": cat["source"]}

    runlog["finished_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    log_path = TIDY / "hotspot_extract_runlog.json"
    previous = json.loads(log_path.read_text(encoding="utf-8")) if log_path.is_file() else {}
    merged = {**previous, **{k: v for k, v in runlog.items() if k != "sources"}}
    merged["sources"] = {**previous.get("sources", {}), **{k: {**previous.get("sources", {}).get(k, {}), **v}
                                                           for k, v in runlog["sources"].items()}}
    log_path.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    log("done")


if __name__ == "__main__":
    main()
