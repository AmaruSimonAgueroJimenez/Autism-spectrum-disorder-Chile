"""Figures and tables of the chapter on the Ñuble–Biobío cluster, in English and Spanish, for docs/study.

The study found twelve communes of the Ñuble and Biobío regions with a high age–sex standardised ratio of
hospital episodes carrying an eligible F84 code (Figure S6). This module draws the follow-up: where those
communes stand in the country, whether they rose more than the country and than the territory around them,
and where their episodes are recorded. Ñuble and Biobío are read as one territory throughout.

It reads only the public tables of `docs/study/data/hotspot/`, written by `study/pipeline/19_hotspot_analysis.py`,
and writes `docs/study/figures/<language>/Figure_H1 … Figure_H8` (175 mm; PNG at 300 dpi, SVG and PDF).
`scripts/build_hotspot_chapter.py` copies this code into `docs/hotspot.qmd` and `docs/hotspot_es.qmd`, so
each figure and table of the chapter is drawn by the code printed with it.

Every count is administrative recognition, never prevalence or incidence. Case definition: F84 other than
F84.2 in any diagnostic position (GRD); the autism-specific code in the REM series unless a panel says
otherwise. Usage: python3 figuras_hotspot.py [1 2 … 8]
"""
import sys, json, re, textwrap, warnings
import numpy as np, pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Patch
from matplotlib.colors import BoundaryNorm, ListedColormap
from scipy import optimize, special
from figstyle import *
sys.path.insert(0, str(BASE.parents[1] / 'scripts'))
from epi_helpers import REGION_ORDER, direct_standardization, poisson_limits

warnings.filterwarnings("ignore")
pd.set_option('mode.chained_assignment', None)
H = DATA / "hotspot"
YRS = list(range(2019, 2025)); EARLY, LATE = [2019, 2020, 2021], [2022, 2023, 2024]
PARTS = {"hotspot": ["hot_nuble", "hot_conce"], "rest_nuble_biobio": ["rest_nuble", "rest_biobio"],
         "nuble_biobio": ["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio"], "neighbours": ["maule", "araucania"],
         "outside_nuble_biobio": ["maule", "araucania", "rest_chile"],
         "chile": ["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio", "maule", "araucania", "rest_chile"]}
COL = {"hotspot": ORANGE, "hot_nuble": ORANGE, "hot_conce": GOLD, "rest_nuble_biobio": BLUE, "rest_nuble": BLUE, "rest_biobio": SKY,
       "nuble_biobio": BLACK, "neighbours": GREEN, "maule": GREEN, "araucania": PINK, "rest_chile": GREY, "chile": "#444444",
       "outside_nuble_biobio": GREY}
MK = {"hotspot": "o", "hot_nuble": "o", "hot_conce": "D", "rest_nuble_biobio": "s", "rest_nuble": "s", "rest_biobio": "v",
      "nuble_biobio": "P", "neighbours": "^", "maule": "^", "araucania": "<", "rest_chile": "x", "chile": "", "outside_nuble_biobio": "x"}

# ----------------------------------------------------------------------------- data
units = pd.read_csv(H / "units.csv")
communes = pd.read_csv(H / "communes.csv")
uy = pd.read_csv(H / "unit_year.csv")
ags = pd.read_csv(H / "unit_year_agesex.csv")
models = pd.read_csv(H / "models.csv")
period = pd.read_csv(H / "commune_period.csv")
local_year = pd.read_csv(H / "commune_year_local.csv")
moran = pd.read_csv(H / "moran.csv", dtype={"window": str})
decomp = pd.read_csv(H / "decomposition.csv")
within = pd.read_csv(H / "within_hospital.csv")
hosp = pd.read_csv(H / "hospital_year.csv", dtype={"COD_HOSPITAL": str})
quarter = pd.read_csv(H / "hospital_quarter.csv")
flows = pd.read_csv(H / "flows.csv", dtype={"COD_HOSPITAL": str})
points = pd.read_csv(H / "hospitals_points.csv", dtype={"COD_HOSPITAL": str})
profile = pd.read_csv(H / "profile.csv")
rem = pd.read_csv(H / "rem_unit_year.csv")
deis = pd.read_csv(H / "deis_unit_year.csv")
controls = pd.read_csv(H / "controls.csv")
facts = json.loads((H / "facts.json").read_text(encoding="utf-8"))
LABEL = {"en": dict(zip(units.unit, units.label_en)), "es": dict(zip(units.unit, units.label_es))}
HOT = [c["cut_comuna"] for c in facts["cluster_communes"]]

def lab(unit, lang):
    return LABEL[lang][unit]

def region_name(cut_region, lang):
    return lab(f"region_{int(cut_region):02d}", lang)

def wrap(label, width):
    return textwrap.fill(label, width)

def ratio(unit, indicator="grd_eligible", basis="resident"):
    """Standardised ratio of a unit by year (country of the same year = 1) with its exact 95% interval."""
    z = uy[(uy.unit == unit) & (uy.indicator == indicator)].set_index("year").sort_index()
    return z[[f"sir_{basis}", f"sir_{basis}_lo", f"sir_{basis}_hi", "observed", f"exp_{basis}"]].set_axis(["sir", "lo", "hi", "observed", "expected"], axis=1)

def pooled(unit, years, indicator="grd_eligible", basis="resident", table=None):
    """Ratio of a unit over several years: summed observed over summed expected, exact Poisson interval."""
    t = uy if table is None else table
    z = t[(t.unit == unit) & (t.indicator == indicator) & t.year.isin(years)]
    o, e = z.observed.sum(), z[f"exp_{basis}" if table is None else "expected"].sum()
    lo, hi = poisson_limits([o])
    return o / e, lo[0] / e, hi[0] / e, o

def asr(unit, indicator="grd_eligible", years=YRS):
    """Directly age-standardised rate per 100 000 residents (WHO standard, both sexes), Fay–Feuer interval."""
    parts = PARTS.get(unit, [unit])
    z = ags[(ags.indicator == indicator) & ags.unit.isin(parts) & ags.year.isin(years)]
    rows = []
    for y, g in z.groupby("year"):
        g2 = g.groupby("age_group")[["count", "population"]].sum().reset_index()
        rows.append({"year": y, "count": g2["count"].sum(), "population": g2.population.sum(), **direct_standardization(g2)})
    return pd.DataFrame(rows).set_index("year")

def fold(a, y0, y1):
    """Fold change of a standardised rate between two years with a log-normal 95% interval."""
    r0, r1 = a.asr[y0], a.asr[y1]
    se = np.sqrt(a.asr_var[y0] / r0 ** 2 + a.asr_var[y1] / r1 ** 2)
    return r1 / r0, r1 / r0 * np.exp(-1.96 * se), r1 / r0 * np.exp(1.96 * se)

def model(unit, term, indicator="grd_eligible", denominator="resident", grouping="four units", spec="linear", reference=None):
    """One estimate of the commune-clustered Poisson models: (estimate, lower, upper, p)."""
    z = models[(models.indicator == indicator) & (models.denominator == denominator) & (models.grouping == grouping) &
               (models.spec == spec) & (models.unit == unit) & (models.term == term)]
    z = z[z.reference.isna()] if reference is None else z[z.reference == reference]
    assert len(z) == 1, (unit, term, indicator, denominator, grouping, spec, reference, len(z))
    r = z.iloc[0]
    return float(r.estimate), float(r.lo), float(r.hi), float(r.p_value)

def ratio_axis(ax, lo, hi, ticks, lang, axis="y"):
    """Logarithmic axis for ratios with plain tick labels and a reference line at 1."""
    (ax.set_yscale if axis == "y" else ax.set_xscale)("log")
    a = ax.yaxis if axis == "y" else ax.xaxis
    (ax.set_ylim if axis == "y" else ax.set_xlim)(lo, hi)
    (ax.set_yticks if axis == "y" else ax.set_xticks)(ticks)
    a.set_major_formatter(FuncFormatter(lambda v, p: num(v, lang, 1 if v < 10 and round(v, 1) != round(v) or v < 1 else 0)))
    a.set_minor_formatter(NullFormatter())
    (ax.axhline if axis == "y" else ax.axvline)(1, color="#555555", lw=0.7, ls=":", zorder=1)

def with_ci(value, lo, hi, lang, dec=2):
    """A value with its 95% interval as text, for tables."""
    return "" if pd.isna(value) else f"{num(value, lang, dec)} ({num(lo, lang, dec)}–{num(hi, lang, dec)})"

def p_text(p, lang):
    return ("<" + num(0.001, lang, 3)) if p < 0.001 else num(p, lang, 3 if p < 0.01 else 2)

# ----------------------------------------------------------------------------- maps
ALBERS = "+proj=aea +lat_1=-20 +lat_2=-52 +lat_0=-36 +lon_0=-71 +datum=WGS84 +units=m +no_defs"
geo = gpd.read_file(H / "geometry.geojson")
geo["geometry"] = geo.geometry.make_valid()            # coordinates are rounded in the file
geo = geo.to_crs(ALBERS)
gcom = geo[geo.layer == "commune"].copy(); gcom["cut_comuna"] = gcom.cut_comuna.astype(int); gcom["cut_region"] = gcom.cut_region.astype(int)
greg = geo[geo.layer == "region"].copy(); greg["cut_region"] = greg.cut_region.astype(int)
gnat = gpd.read_file(H / "geometry_chile.geojson")     # every continental commune, coarser
gnat["geometry"] = gnat.geometry.make_valid()
gnat = gnat.to_crs(ALBERS); gnat["cut_comuna"] = gnat.cut_comuna.astype(int); gnat["cut_region"] = gnat.cut_region.astype(int)
hpts = gpd.GeoDataFrame(points, geometry=gpd.points_from_xy(points.longitude, points.latitude), crs=4326).to_crs(ALBERS)
RATIO_BOUNDS = [0, 0.5, 0.75, 0.9, 1.1, 1.33, 2.0, 99]
RATIO_COLOURS = ["#2166ac", "#67a9cf", "#d1e5f0", "#f4f4f4", "#fddbc7", "#ef8a62", "#b2182b"]
RATIO_LABELS = ["<0·50", "0·50–0·74", "0·75–0·89", "0·90–1·09", "1·10–1·32", "1·33–1·99", "≥2·00"]
GI_BOUNDS = [-99, -1.0, -0.5, 0.5, 1.0, 1.5, 2.0, 99]
GI_LABELS = ["< −1·0", "−1·0 to −0·5", "−0·5 to 0·5", "0·5 to 1·0", "1·0 to 1·5", "1·5 to 2·0", "> 2·0"]
TRAJ = {"persistent": ("#b2182b", "Both halves", "Ambas mitades"),
        "emerging": ("#ef8a62", "From 2021 or later", "Desde 2021 o después"),
        "receding": ("#67a9cf", "Early years only", "Solo años iniciales"),
        "sporadic": ("#f6e8c3", "Isolated years", "Años aislados"),
        "never": ("#ffffff", "No year", "Ningún año")}
BANDS = [("North", "Norte", (15, 1, 2, 3, 4)), ("Centre and south", "Centro y sur", (5, 13, 6, 7, 16, 8, 9, 14, 10)), ("Austral", "Austral", (11, 12))]
FRAME = gcom[gcom.cut_region.isin([8, 16])].total_bounds                        # Ñuble–Biobío, the frame of every close map
MAP_ASPECT = (FRAME[2] - FRAME[0] + 28000) / (FRAME[3] - FRAME[1] + 28000)      # width over height of a close map

def ratio_class(v):
    return np.digitize(v, RATIO_BOUNDS[1:-1])

def leader(ax, start, end, lw=0.5):
    """Thin line from a label to the place it names."""
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle="-", lw=lw, color="black", shrinkA=0, shrinkB=0, zorder=6.5))

def bare(ax):
    """A map panel carries no ticks, labels, grid or frame."""
    ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([]); ax.set_xlabel(""); ax.set_ylabel(""); ax.grid(False)
    for sp in ax.spines.values(): sp.set_visible(False)

def close_frame(ax, margin=14000):
    x0, y0, x1, y1 = FRAME
    ax.set_xlim(x0 - margin, x1 + margin); ax.set_ylim(y0 - margin, y1 + margin); bare(ax)

def draw_ratio_map(ax, values, small, lang, outline=HOT, hospitals=True, numbers=None, offsets=None):
    """Choropleth of a ratio by commune on the Ñuble–Biobío frame. `values` and `small` are Series indexed by
    commune code; communes with one to four events are hatched and carry no value. `numbers` writes a key
    number on each listed commune; `offsets` (km east, km north) moves a number off a small commune and
    joins it with a leader line."""
    g = gcom.copy(); g["v"] = g.cut_comuna.map(values); g["small"] = g.cut_comuna.map(small).fillna(False).astype(bool)
    ok = g[g.v.notna() & ~g.small]
    ok.plot(ax=ax, color=[RATIO_COLOURS[i] for i in ratio_class(ok.v.values)], edgecolor="#8a8a8a", linewidth=0.25, zorder=1)
    rest = g[~(g.v.notna() & ~g.small)]
    if len(rest): rest.plot(ax=ax, facecolor="#ffffff", edgecolor="#8a8a8a", linewidth=0.25, hatch="////", zorder=1)
    gcom.dissolve(by="cut_region").plot(ax=ax, facecolor="none", edgecolor="#333333", linewidth=0.7, zorder=3)
    if outline: gcom[gcom.cut_comuna.isin(outline)].dissolve().plot(ax=ax, facecolor="none", edgecolor="black", linewidth=1.5, zorder=4)
    if hospitals:
        st = hpts[hpts.fixed65]; nw = hpts[~hpts.fixed65]
        ax.scatter(st.geometry.x, st.geometry.y, s=13, marker="o", facecolor="white", edgecolor="black", linewidth=0.7, zorder=6, label="_stable")
        ax.scatter(nw.geometry.x, nw.geometry.y, s=17, marker="^", facecolor="white", edgecolor="black", linewidth=0.7, zorder=6, label="_joined")
    for c, k in (numbers or {}).items():
        pt = gcom.loc[gcom.cut_comuna == c].geometry.iloc[0].representative_point()
        dx, dy = (offsets or {}).get(c, (0, 0))
        if dx or dy: leader(ax, (pt.x + dx * 1000, pt.y + dy * 1000), (pt.x, pt.y))
        ax.text(pt.x + dx * 1000, pt.y + dy * 1000, str(k), ha="center", va="center", fontsize=5.8, fontweight="bold", color="black",
                zorder=7, bbox=dict(boxstyle="circle,pad=0.14", fc="white", ec="black", lw=0.4))
    close_frame(ax)

def draw_class_map(ax, colours, lang, outline=HOT, dots=None, diamonds=None):
    """Map of the Ñuble–Biobío frame with one colour per commune (`colours`: Series indexed by commune code).
    `dots` and `diamonds` mark two sets of communes at an interior point."""
    g = gcom.copy(); g["col"] = g.cut_comuna.map(colours).fillna("#ffffff")
    g.plot(ax=ax, color=g.col.tolist(), edgecolor="#8a8a8a", linewidth=0.25, zorder=1)
    gcom.dissolve(by="cut_region").plot(ax=ax, facecolor="none", edgecolor="#333333", linewidth=0.7, zorder=3)
    if outline: gcom[gcom.cut_comuna.isin(outline)].dissolve().plot(ax=ax, facecolor="none", edgecolor="black", linewidth=1.5, zorder=4)
    for codes, marker, size in ((dots, "o", 4), (diamonds, "D", 9)):
        if codes is None or not len(codes): continue
        pts = gcom[gcom.cut_comuna.isin(codes)].geometry.representative_point()
        ax.scatter(pts.x, pts.y, s=size, marker=marker, color="black", linewidth=0, zorder=6)
    close_frame(ax)

def scale_bar(ax, lang, km=50, x=0.06, y=0.035):
    x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
    xa = x0 + x * (x1 - x0); ya = y0 + y * (y1 - y0)
    ax.plot([xa, xa + km * 1000], [ya, ya], color="black", lw=1.4, solid_capstyle="butt", zorder=8)
    ax.text(xa + km * 500, ya + 0.012 * (y1 - y0), f"{km} km", ha="center", va="bottom", fontsize=6.4, zorder=8)

def ratio_legend(ax, lang, loc, hatch=True, hospitals=True, cluster=True, ncol=1, title=None, fontsize=6.4):
    handles = [Patch(facecolor=c, edgecolor="#8a8a8a", lw=0.3, label=l.replace("·", "." if lang == "en" else ",")) for c, l in zip(RATIO_COLOURS, RATIO_LABELS)]
    if hatch: handles.append(Patch(facecolor="white", edgecolor="#8a8a8a", lw=0.3, hatch="////", label=text("1–4 episodes", "1–4 episodios", lang)))
    if cluster: handles.append(Line2D([], [], color="black", lw=1.5, label=text("Cluster", "Conglomerado", lang)))
    if hospitals:
        handles.append(Line2D([], [], marker="o", ls="", mfc="white", mec="black", ms=3.6, mew=0.7, label=text("Hospital in GRD, 2019–24", "Hospital en GRD, 2019–24", lang)))
        handles.append(Line2D([], [], marker="^", ls="", mfc="white", mec="black", ms=4.0, mew=0.7, label=text("Hospital added in 2023–24", "Hospital sumado en 2023–24", lang)))
    return ax.legend(handles=handles, loc=loc, fontsize=fontsize, handlelength=1.3, handleheight=0.9, borderaxespad=0.1, labelspacing=0.32,
                     ncol=ncol, columnspacing=0.9, title=title, title_fontsize=fontsize)

# ----------------------------------------------------------------------------- the country
UNIT4 = {"hot_nuble": "hot_nuble", "hot_conce": "hot_conce", "rest_nuble": "rest_nuble_biobio", "rest_biobio": "rest_nuble_biobio",
         "maule": "outside_nuble_biobio", "araucania": "outside_nuble_biobio", "rest_chile": "outside_nuble_biobio"}
GROUPS4 = [("outside_nuble_biobio", GREY, "o", 5, 0.55), ("rest_nuble_biobio", BLUE, "s", 11, 0.95), ("hot_conce", GOLD, "D", 16, 1.0), ("hot_nuble", ORANGE, "o", 18, 1.0)]

def national_ranking(basis="resident", window="full"):
    """Communes with five or more eligible episodes in the window, ranked by their smoothed ratio (1 = highest)."""
    z = period[(period.window == window) & (period.basis == basis) & (period.observed >= 5)].copy()
    z["rank"] = z.sir_eb.rank(ascending=False, method="min").astype(int)
    z["rank_lower"] = z.sir_lo.rank(ascending=False, method="min").astype(int)
    z["group"] = z.unit7.map(UNIT4); z["cluster"] = z.cut_comuna.isin(HOT)
    return z.sort_values("rank").reset_index(drop=True)

def funnel(expected, p):
    """Ratio to its mean below which a Poisson count of mean `expected` falls with probability p.

    The count is treated as continuous through the incomplete gamma function, which reproduces the exact
    Poisson tail at whole counts: P(O >= k) = P(k, E) and P(O <= k) = Q(k + 1, E)."""
    out = []
    for e in np.atleast_1d(expected):
        if p < 0.5:
            f = lambda k: special.gammaincc(k + 1.0, e) - p                      # lower limit: P(O <= k) = p
            out.append(optimize.brentq(f, -1.0 + 1e-9, e) / e if f(-1.0 + 1e-9) < 0 else np.nan)
        else:
            f = lambda k: special.gammainc(k, e) - (1.0 - p)                     # upper limit: P(O >= k) = 1 - p
            out.append(optimize.brentq(f, e, 10.0 * e + 60.0) / e)
    return np.array(out)

# ----------------------------------------------------------------------------- hospitals
def short_name(hospital):
    """Short label of a hospital: its city when the name carries one in parentheses, otherwise the name without 'Hospital de'."""
    m = re.search(r"\(([^)]+)\)", hospital)
    s = m.group(1) if m else re.sub(r"^Hospital (de )?", "", hospital)
    return s.replace(" - ", "–")

hosp["short"] = hosp.hospital.map(short_name)
HCOL = {"117101": BLUE, "117102": ORANGE, "118100": GOLD, "119100": PINK, "120101": SKY, "118105": GREEN, "128109": GREY,
        "118106": BLACK, "119101": BLACK, "119102": BLACK}                       # the ten hospitals of Ñuble–Biobío in the file
HMK = {"117101": "s", "117102": "o", "118100": "D", "119100": "d", "120101": "v", "118105": "^", "128109": "x",
       "118106": "P", "119101": "X", "119102": "*"}

# ----------------------------------------------------------------------------- community programmes
LINE6 = ["nuble_biobio", "hot_nuble", "hot_conce", "rest_nuble_biobio", "neighbours", "rest_chile"]

def rem_ratio(unit, indicator):
    """Ratio of a REM series in a unit, by year (country of the same year = 1); the unit is where the establishment is."""
    return rem[(rem.unit == unit) & (rem.indicator == indicator)].set_index("year").sort_index()[["observed", "expected", "sir", "sir_lo", "sir_hi"]]

def rem_lines(ax, indicator, lang, units=LINE6, provisional=2025, earlier=None):
    """One line per unit; the last, provisional year is drawn hollow and joined by a dotted segment.
    `earlier` adds the years of an older, broader code as hollow squares that are not joined to the line."""
    for u in units:
        z = rem_ratio(u, indicator); firm = z[z.index < provisional]
        lw = 1.7 if u == "nuble_biobio" else 1.1
        ax.plot(firm.index, firm.sir, color=COL[u], marker=MK[u], lw=lw, ms=3.4, label=lab(u, lang), zorder=4 if u == "nuble_biobio" else 3)
        if provisional in z.index:
            ax.plot([provisional - 1, provisional], [z.sir[provisional - 1], z.sir[provisional]], color=COL[u], lw=lw * 0.8, ls=":", zorder=2)
            ax.plot([provisional], [z.sir[provisional]], color=COL[u], marker=MK[u], mfc="white", ms=3.4, ls="", zorder=4)
        if earlier:
            w = rem_ratio(u, earlier)
            ax.plot(w.index, w.sir, color=COL[u], marker="s" if MK[u] != "x" else "x", mfc="white", ms=3.2, lw=lw * 0.7, ls="--", zorder=2)

# ----------------------------------------------------------------------------- profile of the episodes
def profile_share(unit, dimension, levels, per="2022–2024"):
    """Share of the eligible episodes of a unit and period that fall in the given level or levels of a dimension."""
    levels = [levels] if isinstance(levels, str) else list(levels)
    z = profile[(profile.unit == unit) & (profile.period == per) & (profile.dimension == dimension)]
    return float(z.loc[z.level.isin(levels), "share"].sum())

PROFILE_ROWS = [  # (heading or None, dimension, levels, English, Spanish)
    ("Who", "sex", "MUJER", "Female", "Mujeres"),
    (None, "age_band", "0-4", "Under 5 years", "Menores de 5 años"),
    (None, "age_band", "5-9", "5–9 years", "5–9 años"),
    (None, "age_band", "10-14", "10–14 years", "10–14 años"),
    (None, "age_band", "15-19", "15–19 years", "15–19 años"),
    (None, "age_band", ["20-29", "30-44", "45-64", "65+"], "20 years and over", "20 años y más"),
    ("How", "position", ["principal", "principal_and_secondary"], "Autism as principal diagnosis", "Autismo como diagnóstico principal"),
    (None, "activity", "cma", "Major ambulatory surgery", "Cirugía mayor ambulatoria"),
    (None, "admission_type", "URGENCIA", "Urgent admission", "Ingreso de urgencia"),
    (None, "persons", "person-years with more than one episode", "More than one episode in the year", "Más de un episodio en el año"),
    ("Why", "chapter", "V Mental", "Mental and behavioural", "Mentales y del comportamiento"),
    (None, "chapter", "X Respiratory", "Respiratory", "Respiratorias"),
    (None, "chapter", "XI Digestive", "Digestive", "Digestivas"),
    (None, "chapter", "XIX Injury", "Injury and poisoning", "Traumatismos y envenenamientos"),
    (None, "chapter", "VI Nervous", "Nervous system", "Sistema nervioso"),
    (None, "principal_code3", "K02", "Dental caries (K02)", "Caries dental (K02)"),
    (None, "principal_code3", "F32", "Depressive episode (F32)", "Episodio depresivo (F32)"),
    (None, "principal_code3", "G40", "Epilepsy (G40)", "Epilepsia (G40)"),
    ("Where", "specialty", "PEDIATRÍA", "Paediatrics", "Pediatría"),
    (None, "specialty", "PSIQUIATRÍA PEDIÁTRICA Y DE LA ADOLESCENCIA", "Child and adolescent psychiatry", "Psiquiatría infantil y adolescente"),
    (None, "specialty", "CIRUGÍA PEDIÁTRICA", "Paediatric surgery", "Cirugía pediátrica"),
    (None, "specialty", "ODONTOPEDIATRÍA", "Paediatric dentistry", "Odontopediatría"),
]
HEADINGS = {"Who": ("Who", "Quién"), "How": ("How it is recorded", "Cómo se registra"), "Why": ("Principal diagnosis", "Diagnóstico principal"),
            "Where": ("Discharging specialty", "Especialidad de egreso")}
PROFILE_UNITS = ["hot_nuble", "hot_conce", "rest_nuble_biobio", "rest_chile"]

# ----------------------------------------------------------------------------- Figure H1: the cluster in the country
def figH1(lang):
    W, Hh = 175.0, 215.0
    style(); fig = plt.figure(figsize=(W/25.4, Hh/25.4))
    rk = national_ranking()
    full = period[(period.window == "full") & (period.basis == "resident")].set_index("cut_comuna")
    top20 = rk.cut_comuna[:20].tolist()
    # (a) the country in three strips at one scale
    top, bottom, x_left, gap = 0.955, 0.50, 0.012, 0.010
    bounds = [gnat[gnat.cut_region.isin(regs)].total_bounds for _, _, regs in BANDS]
    scale = max(b[3] - b[1] for b in bounds) / ((top - bottom) * Hh)                       # metres per millimetre
    x = x_left; axes = []
    for (en, es, regs), b in zip(BANDS, bounds):
        w, h = (b[2] - b[0]) / scale / W, (b[3] - b[1]) / scale / Hh
        ax = fig.add_axes([x, top - h, w, h]); axes.append(ax)
        g = gnat[gnat.cut_region.isin(regs)].copy(); g["v"] = g.cut_comuna.map(full.sir_eb); g["small"] = g.cut_comuna.map(full.small_cell).fillna(False).astype(bool)
        ok = g[g.v.notna() & ~g.small]
        ok.plot(ax=ax, color=[RATIO_COLOURS[i] for i in ratio_class(ok.v.values)], edgecolor="#9a9a9a", linewidth=0.12, zorder=1)
        rest = g[~(g.v.notna() & ~g.small)]
        if len(rest): rest.plot(ax=ax, facecolor="#ffffff", edgecolor="#9a9a9a", linewidth=0.12, hatch="//////", zorder=1)
        g.dissolve(by="cut_region").plot(ax=ax, facecolor="none", edgecolor="#333333", linewidth=0.45, zorder=3)
        hot = g[g.cut_comuna.isin(HOT)]
        if len(hot): hot.dissolve().plot(ax=ax, facecolor="none", edgecolor="black", linewidth=1.2, zorder=4)
        pts = g[g.cut_comuna.isin(top20)].geometry.representative_point()
        ax.scatter(pts.x, pts.y, s=5, marker="o", color="black", linewidth=0, zorder=6)
        ax.set_xlim(b[0], b[2]); ax.set_ylim(b[1], b[3]); bare(ax)
        fig.text(x + w / 2, top + 0.004, text(en, es, lang), ha="center", va="bottom", fontsize=7.4)
        x += w + gap
    xa1 = x - gap
    sx0, sx1 = axes[2].get_xlim(); sy0, sy1 = axes[2].get_ylim()
    axes[2].plot([sx0 + 0.04 * (sx1 - sx0), sx0 + 0.04 * (sx1 - sx0) + 200000], [sy0 + 0.05 * (sy1 - sy0)] * 2, color="black", lw=1.4, solid_capstyle="butt")
    axes[2].text(sx0 + 0.04 * (sx1 - sx0) + 100000, sy0 + 0.062 * (sy1 - sy0), "200 km", ha="center", va="bottom", fontsize=6.4)
    lg = fig.add_axes([x_left, 0.43, xa1 - x_left, 0.06]); lg.set_axis_off()
    hd = [Patch(facecolor=c, edgecolor="#8a8a8a", lw=0.3, label=l.replace("·", "." if lang == "en" else ",")) for c, l in zip(RATIO_COLOURS, RATIO_LABELS)]
    hd += [Patch(facecolor="white", edgecolor="#8a8a8a", lw=0.3, hatch="//////", label=text("1–4 episodes", "1–4 episodios", lang)),
           Line2D([], [], color="black", lw=1.2, label=text("Cluster", "Conglomerado", lang)),
           Line2D([], [], marker="o", ls="", color="black", ms=2.4, label=text("20 highest", "20 más altas", lang))]
    lg.legend(handles=hd, loc="upper center", ncol=5, fontsize=6.3, handlelength=1.2, handleheight=0.9, columnspacing=0.9, labelspacing=0.3, borderaxespad=0.0)
    # (b) funnel: ratio against the expected count, with the limits of chance alone
    b = fig.add_axes([xa1 + 0.105, 0.80, 0.985 - xa1 - 0.105, 0.155]); clean(b, grid="both")
    ee = np.logspace(np.log10(4), np.log10(2600), 60)
    for p_lo, ls in ((0.025, "-"), (0.001, ":")):
        for lim in (funnel(ee, p_lo), funnel(ee, 1 - p_lo)):
            keep = (lim >= 0.25) & (lim <= 4.2); b.plot(ee[keep], lim[keep], color="#555555", lw=0.7, ls=ls)
    for key, colour, mk, size, alpha in GROUPS4:
        z = rk[rk.group == key]
        b.scatter(z.expected, z.sir, s=size, color=colour, marker=mk, alpha=alpha, linewidth=0.3 if key.startswith("hot") else 0, edgecolor="black", zorder=3 if key.startswith("hot") else 2,
                  label=lab(key, lang))
    b.set_xscale("log"); b.set_xlim(4, 2600); b.set_xticks([5, 20, 100, 500, 2000]); b.xaxis.set_major_formatter(FuncFormatter(lambda v, p: num(v, lang))); b.xaxis.set_minor_formatter(NullFormatter())
    ratio_axis(b, 0.25, 4.2, [0.3, 0.5, 1, 2, 4], lang)
    b.set_xlabel(text("Expected episodes, 2019–2024", "Episodios esperados, 2019–2024", lang)); b.set_ylabel(text("Standardised ratio\n(Chile = 1)", "Razón estandarizada\n(Chile = 1)", lang))
    b.legend(loc="upper right", bbox_to_anchor=(1.0, -0.33), ncol=2, fontsize=6.4, handlelength=0.9, labelspacing=0.3, borderaxespad=0.0, handletextpad=0.3, columnspacing=1.0)
    # (c) the twenty highest communes of the country
    c = fig.add_axes([xa1 + 0.255, 0.445, 0.985 - xa1 - 0.255, 0.245]); clean(c, grid="x")
    t = rk.iloc[:20]
    for i, r in enumerate(t.itertuples()):
        colour = dict((k, col) for k, col, *_ in GROUPS4)[r.group]; mk = dict((k, m_) for k, _, m_, *_ in GROUPS4)[r.group]
        c.plot([r.sir_lo, r.sir_hi], [i, i], color=colour, lw=1.1); c.plot([r.sir_eb], [i], marker=mk, color=colour, ms=4.0, mec="black" if r.cluster else colour, mew=0.5, ls="")
    c.set_yticks(range(20)); c.set_yticklabels([f"{i + 1}  {r.name}, {region_name(r.cut_region, lang)}" for i, r in enumerate(t.itertuples())], fontsize=6.2)
    c.set_ylim(19.6, -0.6); c.tick_params(axis="y", length=0); ratio_axis(c, 0.9, 4, [1, 1.5, 2, 3, 4], lang, axis="x")
    c.set_xlabel(text("Smoothed ratio and\n95% interval of\nthe raw ratio", "Razón suavizada e\nintervalo del 95% de\nla razón bruta", lang), linespacing=1.05)
    for tick, r in zip(c.get_yticklabels(), t.itertuples()):
        if r.cluster: tick.set_fontweight("bold")
    # (d) every commune by region, and (e) the regions year by year
    d = fig.add_axes([0.165, 0.05, 0.40, 0.29]); clean(d, grid="x")
    reg = {r: i for i, r in enumerate(REGION_ORDER)}
    rng = np.random.default_rng(20260905)
    for key, colour, mk, size, alpha in GROUPS4:
        z = rk[rk.group == key]
        d.scatter(z.sir_eb, z.cut_region.map(reg) + rng.uniform(-0.26, 0.26, len(z)), s=size * 0.8, color=colour, marker=mk, alpha=alpha,
                  linewidth=0.3 if key.startswith("hot") else 0, edgecolor="black", zorder=3 if key.startswith("hot") else 2)
    d.set_yticks(range(16)); d.set_yticklabels([lab(f"region_{r:02d}", lang) for r in REGION_ORDER], fontsize=6.6); d.set_ylim(15.6, -0.6); d.tick_params(axis="y", length=0)
    ratio_axis(d, 0.25, 3.2, [0.3, 0.5, 1, 2, 3], lang, axis="x"); d.set_xlabel(text("Smoothed ratio of each commune, 2019–2024", "Razón suavizada de cada comuna, 2019–2024", lang))
    e = fig.add_axes([0.655, 0.05, 0.33, 0.29]); e.grid(False)
    m = uy[(uy.unit_type == "region") & (uy.indicator == "grd_eligible")].pivot(index="unit", columns="year", values="sir_resident").reindex([f"region_{r:02d}" for r in REGION_ORDER])
    e.imshow(m.values, cmap=ListedColormap(RATIO_COLOURS), norm=BoundaryNorm(RATIO_BOUNDS, len(RATIO_COLOURS)), aspect="auto", extent=(-0.5, 5.5, 15.5, -0.5))
    for i in range(16):
        for j in range(6):
            v = m.values[i, j]; e.text(j, i, num(v, lang, 2), ha="center", va="center", fontsize=6.0, color="white" if (v >= 2 or v < 0.5) else "black")
    e.set_xticks(range(6)); e.set_xticklabels(["’" + str(y)[2:] for y in YRS]); e.xaxis.tick_top(); e.tick_params(axis="x", length=0, pad=1)
    e.set_yticks(range(16)); e.set_yticklabels([]); e.tick_params(axis="y", length=0)
    for sp in e.spines.values(): sp.set_visible(False)
    for k in range(1, 16): e.axhline(k - 0.5, color="white", lw=0.8)
    for k in range(1, 6): e.axvline(k - 0.5, color="white", lw=0.8)
    e.set_xlabel(text("Ratio of the region, by year", "Razón de la región, por año", lang))
    fig.text(0.006, 0.966, "a", fontweight="bold", fontsize=11, ha="left", va="bottom")
    letter(fig, b, "b", dx=-0.095); letter(fig, c, "c", dx=-0.245, dy=-0.004); letter(fig, d, "d", dx=-0.16); letter(fig, e, "e", dx=-0.035, dy=0.02)
    save(fig, 'Figure_H1', lang)

# ----------------------------------------------------------------------------- Figure H2: the cluster and its territory
def figH2(lang):
    W, Hh = 175.0, 150.0
    style(); fig = plt.figure(figsize=(W/25.4, Hh/25.4))
    full = period[period.window == "full"]
    res = full[full.basis == "resident"].set_index("cut_comuna"); epi = full[full.basis == "episode"].set_index("cut_comuna")
    # key numbers of the cluster communes: Ñuble first, then Greater Concepción, each by decreasing ratio per resident
    hot = res.loc[HOT].assign(part=lambda d: (d.cut_region != 16).astype(int)).sort_values(["part", "sir"], ascending=[True, False])
    numbers = {int(c): k + 1 for k, c in enumerate(hot.index)}
    offsets = {8110: (-30, 10), 8107: (-34, 28), 8101: (-42, -2), 8108: (-30, -14), 16301: (10, 14), 16305: (-4, -4)}   # km, small communes
    mw = 0.372; mh = mw * W / MAP_ASPECT / Hh; my = 0.955 - mh
    a = fig.add_axes([0.005, my, mw, mh]); draw_ratio_map(a, res.sir_eb, res.small_cell, lang, numbers=numbers, offsets=offsets); scale_bar(a, lang)
    b = fig.add_axes([0.383, my, mw, mh]); draw_ratio_map(b, epi.sir_eb, epi.small_cell, lang)
    for name, cut, dx, dy in (("Chillán", 16101, 14000, -24000), ("Los Ángeles", 8301, 20000, -18000)):
        pt = hpts.loc[hpts.cut_comuna == cut].geometry.iloc[0]
        leader(a, (pt.x + dx, pt.y + dy), (pt.x, pt.y), lw=0.4)
        a.text(pt.x + dx + 1500, pt.y + dy, name, fontsize=6.4, style="italic", ha="left", va="center", zorder=8)
    lg = fig.add_axes([0.762, my, 0.233, mh]); lg.set_axis_off()
    ratio_legend(lg, lang, loc="upper left", fontsize=6.5, title=text("Observed over expected,\n2019–2024", "Observados sobre esperados,\n2019–2024", lang))
    ins = fig.add_axes([0.835, my + 0.002, 0.058, 0.195]); greg.plot(ax=ins, color="#d9d9d9", edgecolor="white", linewidth=0.15)
    greg[greg.cut_region.isin([8, 16])].plot(ax=ins, color="#444444", edgecolor="white", linewidth=0.15)
    bare(ins)
    fig.text(0.040, 0.962, text("Per resident", "Por residente", lang), fontsize=7.6, ha="left", va="bottom")
    fig.text(0.418, 0.962, text("Per GRD episode of residents", "Por episodio GRD de residentes", lang), fontsize=7.6, ha="left", va="bottom")
    # (c) the twelve communes: ratio per resident and per episode, 2019–2024
    c = fig.add_axes([0.085, 0.125, 0.90, my - 0.125 - 0.075]); clean(c)
    for k, cut in enumerate(hot.index):
        r, e = res.loc[cut], epi.loc[cut]; col = COL["hot_nuble"] if r.cut_region == 16 else COL["hot_conce"]
        c.plot([k - 0.13, k - 0.13], [r.sir_lo, r.sir_hi], color=col, lw=1.0); c.plot(k - 0.13, r.sir, "o", color=col, ms=4)
        c.plot([k + 0.13, k + 0.13], [e.sir_lo, e.sir_hi], color=col, lw=1.0); c.plot(k + 0.13, e.sir, "o", color=col, ms=4, mfc="white")
    names = {cut: res.name[cut].replace("San Pedro de la Paz", "San Pedro\nde la Paz") for cut in hot.index}
    c.set_xticks(range(len(hot))); c.set_xticklabels([f"{numbers[int(cut)]}\n{names[cut]}\nn={int(res.observed[cut])}" for cut in hot.index], fontsize=6.3)
    c.set_xlim(-0.6, len(hot) - 0.4); c.tick_params(axis="x", length=0)
    ratio_axis(c, 0.25, 9.5, [0.5, 1, 2, 4], lang)
    c.axvline(6.5, color="#999999", lw=0.6, ls=(0, (2, 2)))
    c.set_ylabel(text("Observed over expected\n(95% CI; log scale)", "Observados sobre esperados\n(IC 95%; escala log)", lang))
    c.legend(handles=[Line2D([], [], marker="o", ls="-", lw=1.0, color="#333333", ms=4, label=text("Per resident", "Por residente", lang)),
                      Line2D([], [], marker="o", ls="-", lw=1.0, color="#333333", ms=4, mfc="white", label=text("Per GRD episode of residents", "Por episodio GRD de residentes", lang)),
                      Patch(facecolor=COL["hot_nuble"], label=lab("hot_nuble", lang)), Patch(facecolor=COL["hot_conce"], label=lab("hot_conce", lang))],
             loc="upper center", fontsize=6.6, handlelength=1.6, borderaxespad=0.2, ncol=4, columnspacing=1.2)
    fig.text(0.008, 0.958, "a", fontweight="bold", fontsize=11, ha="left", va="bottom"); fig.text(0.386, 0.958, "b", fontweight="bold", fontsize=11, ha="left", va="bottom")
    letter(fig, c, "c", dx=-0.077)
    save(fig, 'Figure_H2', lang)

# ----------------------------------------------------------------------------- Figure H3: did it rise more than the country?
def figH3(lang):
    style(); fig = plt.figure(figsize=(175/25.4, 205/25.4))
    top = fig.add_gridspec(1, 2, left=0.105, right=0.985, top=0.957, bottom=0.720, wspace=0.34)
    mid = fig.add_gridspec(1, 2, left=0.300, right=0.985, top=0.640, bottom=0.415, wspace=0.10)
    bot = fig.add_gridspec(1, 2, left=0.300, right=0.985, top=0.325, bottom=0.060, wspace=0.42, width_ratios=[1, 1.15])
    four = ["hotspot", "rest_nuble_biobio", "neighbours", "rest_chile"]
    # (a) age-standardised rates per 100 000 residents
    a = fig.add_subplot(top[0, 0]); clean(a); shade_pandemic(a)
    for u in four:
        z = asr(u)
        a.fill_between(z.index, z.asr_lo, z.asr_hi, color=COL[u], alpha=0.15, lw=0)
        a.plot(z.index, z.asr, color=COL[u], marker=MK[u], label=lab(u, lang), mfc="white" if u == "rest_nuble_biobio" else COL[u])
    zc = asr("chile"); a.plot(zc.index, zc.asr, color=COL["chile"], ls=(0, (4, 2)), lw=1.0, label=lab("chile", lang))
    log_axis(a, "y", lang); a.set_ylim(7, 400); a.set_yticks([10, 20, 50, 100, 200]); year_ticks(a, YRS, short=True); a.set_xlim(2018.6, 2024.9)
    a.set_ylabel(text("Episodes per 100 000 residents,\nage-standardised (log scale)",
                      "Episodios por 100 000 residentes,\nestandarizado por edad (escala log)", lang))
    a.legend(loc="upper left", handlelength=1.8, borderaxespad=0.2, fontsize=6.8)
    end_label(a, 2024, asr("hotspot").asr[2024], num(asr("hotspot").asr[2024], lang, 0), COL["hotspot"], dy=3)
    end_label(a, 2024, asr("rest_chile").asr[2024], num(asr("rest_chile").asr[2024], lang, 0), COL["rest_chile"], dy=-4)
    # (b) standardised ratio to the country of the same year
    b = fig.add_subplot(top[0, 1]); clean(b); shade_pandemic(b)
    for u in four + ["nuble_biobio"]:
        z = ratio(u)
        if u != "nuble_biobio": b.fill_between(z.index, z.lo, z.hi, color=COL[u], alpha=0.13, lw=0)
        b.plot(z.index, z.sir, color=COL[u], marker=MK[u], lw=1.9 if u == "nuble_biobio" else 1.3, ms=4.2 if u == "nuble_biobio" else 3.4,
               label=lab(u, lang), mfc="white" if u == "rest_nuble_biobio" else COL[u], zorder=4 if u == "nuble_biobio" else 3)
    ratio_axis(b, 0.55, 3.2, [0.6, 0.8, 1, 1.5, 2, 3], lang); year_ticks(b, YRS, short=True); b.set_xlim(2018.6, 2024.9)
    b.set_ylabel(text("Observed over expected episodes\n(Chile = 1; log scale)",
                      "Episodios observados sobre\nesperados (Chile = 1; escala log)", lang))
    hb = [h for h in b.get_lines() if h.get_label() == lab("nuble_biobio", lang)]
    b.legend(handles=hb, loc="upper right", handlelength=1.8, borderaxespad=0.2, fontsize=6.8)
    # (c) fold change and (d) absolute change of the standardised rate, 2019 to 2024
    rows = ["hotspot", "hot_nuble", "hot_conce", "rest_nuble_biobio", "nuble_biobio", "maule", "araucania", "rest_chile"]
    c = fig.add_subplot(mid[0, 0]); clean(c, grid="x"); d = fig.add_subplot(mid[0, 1]); clean(d, grid="x")
    fc0 = fold(asr("chile"), 2019, 2024); ch = asr("chile"); dif0 = ch.asr[2024] - ch.asr[2019]
    c.axvspan(fc0[1], fc0[2], color=BAND, alpha=0.7, lw=0).set_gid("shade"); c.axvline(fc0[0], color=COL["chile"], lw=0.9, ls=(0, (4, 2)))
    d.axvline(dif0, color=COL["chile"], lw=0.9, ls=(0, (4, 2)))
    for i, u in enumerate(rows):
        z = asr(u); f0, f1, f2 = fold(z, 2019, 2024)
        c.errorbar(f0, i, xerr=[[f0 - f1], [f2 - f0]], fmt=MK[u] or "o", color=COL[u], ms=3.8, capsize=1.6, lw=0.9,
                   mfc="white" if u in ("rest_nuble_biobio",) else COL[u])
        dif = z.asr[2024] - z.asr[2019]; se = np.sqrt(z.asr_var[2019] + z.asr_var[2024])
        d.errorbar(dif, i, xerr=1.96 * se, fmt=MK[u] or "o", color=COL[u], ms=3.8, capsize=1.6, lw=0.9,
                   mfc="white" if u in ("rest_nuble_biobio",) else COL[u])
    c.set_yticks(range(len(rows))); c.set_yticklabels([lab(u, lang) for u in rows], fontsize=7); c.set_ylim(len(rows) - 0.4, -0.6)
    d.set_yticks(range(len(rows))); d.set_yticklabels([]); d.set_ylim(len(rows) - 0.4, -0.6)
    c.set_xscale("log"); c.set_xlim(1.9, 21); c.set_xticks([2, 3, 4, 6, 10, 16]); c.xaxis.set_major_formatter(FuncFormatter(lambda v, p: num(v, lang, 0))); c.xaxis.set_minor_formatter(NullFormatter())
    c.set_xlabel(text("Fold change of the standardised rate,\n2019 to 2024 (95% CI; log scale)", "Veces de cambio de la tasa estandarizada,\n2019 a 2024 (IC 95%; escala log)", lang))
    d.set_xlim(0, 150); d.set_xlabel(text("Absolute change, 2019 to 2024\n(episodes per 100 000 residents; 95% CI)", "Cambio absoluto, 2019 a 2024\n(episodios por 100 000 residentes; IC 95%)", lang))
    c.tick_params(axis="y", length=0); d.tick_params(axis="y", length=0)
    c.text(fc0[0], -0.72, lab("chile", lang), fontsize=6.6, color=COL["chile"], ha="center", va="bottom")
    d.text(dif0, -0.72, lab("chile", lang), fontsize=6.6, color=COL["chile"], ha="center", va="bottom")
    # (e) change of the ratio 2019–2024, commune-clustered Poisson models
    e = fig.add_subplot(bot[0, 0]); clean(e, grid="x")
    spec = [("resident", "grd_eligible", text("Per resident", "Por residente", lang)),
            ("fonasa", "grd_eligible", text("Per FONASA beneficiary", "Por beneficiario FONASA", lang)),
            ("episode", "grd_eligible", text("Per GRD episode of residents", "Por episodio GRD de residentes", lang)),
            ("resident", "grd_fixed65", text("Stable 65 hospitals, per resident", "65 hospitales estables, por residente", lang)),
            ("resident", "grd_persons", text("Persons within year, per resident", "Personas en el año, por residente", lang))]
    y = 0.0; ticks = []; labels = []
    for den, ind, title in spec:
        e.text(-1.02, y, title, transform=e.get_yaxis_transform(), fontsize=6.8, fontweight="bold", va="center", ha="left", color="#333333", clip_on=False); y += 1.0
        for u, grouping in (("hotspot", "four units"), ("nuble_biobio", "two units")):
            est, lo, hi, p = model(u, "change_2019_2024", indicator=ind, denominator=den, grouping=grouping)
            e.errorbar(est, y, xerr=[[est - lo], [hi - est]], fmt=MK[u], color=COL[u], ms=3.8, capsize=1.6, lw=0.9)
            ticks.append(y); labels.append(lab(u, lang)); y += 1.0
        y += 0.35
    e.set_yticks(ticks); e.set_yticklabels(labels, fontsize=6.8); e.set_ylim(y - 0.6, -0.7); e.tick_params(axis="y", length=0)
    ratio_axis(e, 0.5, 1.75, [0.5, 0.7, 1, 1.4], lang, axis="x")
    e.set_xlabel(text("Change of the ratio to the country,\n2019 to 2024 (95% CI; log scale)", "Cambio de la razón respecto del país,\n2019 a 2024 (IC 95%; escala log)", lang))
    # (f) inside the territory
    f = fig.add_subplot(bot[0, 1]); clean(f); shade_pandemic(f)
    for u in ["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio"]:
        z = ratio(u)
        f.fill_between(z.index, z.lo, z.hi, color=COL[u], alpha=0.13, lw=0)
        f.plot(z.index, z.sir, color=COL[u], marker=MK[u], label=lab(u, lang), mfc="white" if u.startswith("rest") else COL[u])
    ratio_axis(f, 0.17, 4.6, [0.5, 1, 2, 3, 4], lang); year_ticks(f, YRS, short=True); f.set_xlim(2018.6, 2024.9)
    f.set_ylabel(text("Observed over expected episodes\n(Chile = 1; log scale)", "Episodios observados sobre\nesperados (Chile = 1; escala log)", lang))
    f.legend(loc="lower right", handlelength=1.8, borderaxespad=0.2, fontsize=6.6, ncol=1)
    for ax, ch_, dx in zip([a, b, c, d, e, f], "abcdef", [-0.085, -0.075, -0.275, -0.012, -0.275, -0.075]): letter(fig, ax, ch_, dx=dx)
    save(fig, 'Figure_H3', lang)

# ----------------------------------------------------------------------------- Figure H4: how the cluster is defined, and the health services
def figH4(lang):
    style(); fig = plt.figure(figsize=(175/25.4, 150/25.4))
    gs = fig.add_gridspec(2, 2, left=0.105, right=0.985, top=0.955, bottom=0.085, wspace=0.34, hspace=0.42)
    # (a) the cluster defined in four ways
    a = fig.add_subplot(gs[0, 0]); clean(a); shade_pandemic(a)
    defs = [("hotspot", ORANGE, "o", "-", text("Published cluster (12)", "Conglomerado publicado (12)", lang)),
            ("alt_nominal", "#8c510a", "s", "-", text("Without multiplicity threshold (30)", "Sin umbral de multiplicidad (30)", lang)),
            ("alt_early", BLUE, "v", "--", text("Defined on 2019–2021 (27)", "Definido con 2019–2021 (27)", lang)),
            ("alt_late", GREEN, "^", "--", text("Defined on 2022–2024 (24)", "Definido con 2022–2024 (24)", lang))]
    for u, col, mk, ls, label in defs:
        n = int(units.loc[units.unit == u, "n_communes"].iloc[0]); assert f"({n})" in label, (u, n)
        z = ratio(u); a.plot(z.index, z.sir, color=col, marker=mk, ls=ls, label=label, mfc="white" if ls == "--" else col)
    ratio_axis(a, 0.9, 3.4, [1, 1.5, 2, 3], lang); year_ticks(a, YRS, short=True); a.set_xlim(2018.6, 2024.9)
    a.set_ylabel(text("Observed over expected episodes\n(Chile = 1; log scale)", "Episodios observados sobre\nesperados (Chile = 1; escala log)", lang))
    a.legend(loc="upper right", handlelength=2.2, borderaxespad=0.2, fontsize=6.6)
    # (b) health services, units that were not chosen on the outcome
    b = fig.add_subplot(gs[0, 1]); clean(b); shade_pandemic(b)
    hs = [("hs_Ñuble", ORANGE, "o"), ("hs_Talcahuano", PINK, "D"), ("hs_Concepción", GOLD, "s"), ("hs_Biobío", BLUE, "v"), ("hs_Arauco", SKY, "<")]
    for u, col, mk in hs:
        z = ratio(u); b.plot(z.index, z.sir, color=col, marker=mk, label=lab(u, lang))
    for u in ("hs_Maule", "hs_Araucanía Norte", "hs_Araucanía Sur"):
        z = ratio(u); b.plot(z.index, z.sir, color=LIGHT, lw=0.9, marker="", zorder=2)
    b.plot([], [], color=LIGHT, lw=0.9, label=text("Neighbouring services (3)", "Servicios vecinos (3)", lang))
    ratio_axis(b, 0.33, 11, [0.5, 1, 2, 3], lang); year_ticks(b, YRS, short=True); b.set_xlim(2018.6, 2024.9)
    b.set_ylabel(text("Observed over expected episodes\n(Chile = 1; log scale)", "Episodios observados sobre\nesperados (Chile = 1; escala log)", lang))
    b.legend(loc="upper left", handlelength=1.8, borderaxespad=0.2, fontsize=6.6, ncol=2, columnspacing=0.9)
    # (c) the 29 health services: early against late ratio
    c = fig.add_subplot(gs[1, 0]); clean(c, grid="both")
    services = units[units.unit_type == "health_service"]
    zone_cols = dict((u, col) for u, col, _ in hs)
    for r in services.itertuples():
        e0 = pooled(r.unit, EARLY); e1 = pooled(r.unit, LATE); inz = r.unit in zone_cols
        c.scatter(e0[0], e1[0], s=8 + r.population_2024 / 45000, facecolor=zone_cols.get(r.unit, "#c9c9c9"), edgecolor="#555555" if inz else "#8f8f8f",
                  linewidth=0.5, zorder=4 if inz else 3)
    c.plot([0.3, 3.5], [0.3, 3.5], color="#555555", lw=0.7, ls=":")
    for u, (dx, dy, ha) in {"hs_Ñuble": (5, -1, "left"), "hs_Talcahuano": (-5, 4, "right"), "hs_Concepción": (-5, 5, "right"),
                            "hs_Biobío": (5, -3, "left")}.items():
        e0 = pooled(u, EARLY); e1 = pooled(u, LATE)
        c.annotate(lab(u, lang), (e0[0], e1[0]), xytext=(dx, dy), textcoords="offset points", ha=ha, va="center", fontsize=6.6, color="#222222")
    ratio_axis(c, 0.33, 3.2, [0.5, 1, 2, 3], lang); ratio_axis(c, 0.33, 3.2, [0.5, 1, 2, 3], lang, axis="x")
    c.set_xlabel(text("Observed over expected, 2019–2021", "Observados sobre esperados, 2019–2021", lang))
    c.set_ylabel(text("Observed over expected,\n2022–2024", "Observados sobre esperados,\n2022–2024", lang))
    ar0, ar1 = pooled("hs_Arauco", EARLY)[0], pooled("hs_Arauco", LATE)[0]
    leader(c, (1.5, 0.74), (ar0 * 1.03, ar1 * 0.99), lw=0.4); c.text(1.53, 0.74, lab("hs_Arauco", lang), fontsize=6.6, color="#222222", ha="left", va="center")
    c.text(0.97, 0.05, text("Below the diagonal: the ratio fell", "Bajo la diagonal: la razón bajó", lang), transform=c.transAxes, ha="right", va="bottom", fontsize=6.6, color="#444444")
    c.text(0.03, 0.95, text("Above: it rose", "Sobre ella: subió", lang), transform=c.transAxes, ha="left", va="top", fontsize=6.6, color="#444444")
    # (d) share of the country's eligible episodes against the share of its residents
    d = fig.add_subplot(gs[1, 1]); clean(d); shade_pandemic(d)
    tot = uy[(uy.unit == "chile") & (uy.indicator == "grd_eligible")].set_index("year")
    for u in ("nuble_biobio", "hotspot"):
        z = uy[(uy.unit == u) & (uy.indicator == "grd_eligible")].set_index("year")
        d.plot(z.index, 100 * z.observed / tot.observed, color=COL[u], marker=MK[u], label=text("Eligible episodes: ", "Episodios elegibles: ", lang) + lab(u, lang))
        d.plot(z.index, 100 * z.population / tot.population, color=COL[u], ls=(0, (4, 2)), lw=1.0, label=text("Residents: ", "Residentes: ", lang) + lab(u, lang))
    d.set_ylim(0, 33); year_ticks(d, YRS, short=True); d.set_xlim(2018.6, 2024.9)
    d.set_ylabel(text("Share of the national total (%)", "Proporción del total nacional (%)", lang))
    d.legend(loc="upper right", handlelength=2.2, borderaxespad=0.2, fontsize=6.6)
    for ax, ch_ in zip([a, b, c, d], "abcd"): letter(fig, ax, ch_, dx=-0.085)
    save(fig, 'Figure_H4', lang)

# ----------------------------------------------------------------------------- Figure H5: space and time
def figH5(lang):
    W, Hh = 175.0, 205.0
    style(); fig = plt.figure(figsize=(W/25.4, Hh/25.4))
    dec = lambda s_: s_.replace("·", "." if lang == "en" else ",").replace(" to ", text(" to ", " a ", lang))
    res = period[period.basis == "resident"]
    mw = 0.250; mh = mw * W / MAP_ASPECT / Hh; my = 0.962 - mh
    # (a, b) local concentration (Gi*) in each half of the window
    axes = []
    for win, x in (("early", 0.005), ("late", 0.260)):
        z = res[res.window == win].set_index("cut_comuna")
        cols = pd.Series([RATIO_COLOURS[i] for i in np.digitize(z.gi_z.values, GI_BOUNDS[1:-1])], index=z.index)
        ax = fig.add_axes([x, my, mw, mh])
        draw_class_map(ax, cols, lang, dots=z.index[(z.gi_nominal == "hot") & (z.gi_class != "hot")], diamonds=z.index[z.gi_class == "hot"]); axes.append(ax)
    scale_bar(axes[0], lang)
    # (c) trajectory of the yearly flags
    tr = communes.set_index("cut_comuna").trajectory
    c = fig.add_axes([0.515, my, mw, mh]); draw_class_map(c, tr.map(lambda v: TRAJ[v][0] if isinstance(v, str) else "#ffffff"), lang); axes.append(c)
    lg = fig.add_axes([0.775, my, 0.222, mh + 0.012]); lg.set_axis_off()
    h1 = [Patch(facecolor=col, edgecolor="#8a8a8a", lw=0.3, label=dec(l)) for col, l in zip(RATIO_COLOURS, GI_LABELS)]
    h1 += [Line2D([], [], marker="o", ls="", color="black", ms=2.2, label=text("p ≤ 0.05", "p ≤ 0,05", lang)),
           Line2D([], [], marker="D", ls="", color="black", ms=3.0, label=text("Also under FDR control", "También con control de FDR", lang)),
           Line2D([], [], color="black", lw=1.5, label=text("Published cluster", "Conglomerado publicado", lang))]
    l1 = lg.legend(handles=h1, loc="upper left", fontsize=6.3, handlelength=1.3, handleheight=0.9, borderaxespad=0.0, labelspacing=0.22,
                   title=text("a, b, d: Gi* z score", "a, b, d: puntaje z de Gi*", lang), title_fontsize=6.5)
    l1._legend_box.align = "left"; lg.add_artist(l1)
    h2 = [Patch(facecolor=v[0], edgecolor="#8a8a8a", lw=0.3, label=text(v[1], v[2], lang)) for v in TRAJ.values()]
    l2 = lg.legend(handles=h2, loc="lower left", fontsize=6.3, handlelength=1.3, handleheight=0.9, borderaxespad=0.0, labelspacing=0.22,
                   title=text("c: years with p ≤ 0.05", "c: años con p ≤ 0,05", lang), title_fontsize=6.5)
    l2._legend_box.align = "left"
    for x, s_en, s_es, ch in ((0.005, "2019–2021", "2019–2021", "a"), (0.260, "2022–2024", "2022–2024", "b"), (0.515, "Year by year", "Año por año", "c")):
        fig.text(x + 0.003, 0.966, ch, fontweight="bold", fontsize=11, ha="left", va="bottom")
        fig.text(x + 0.030, 0.969, text(s_en, s_es, lang), fontsize=7.6, ha="left", va="bottom")
    # (d) yearly Gi* of the communes of Ñuble–Biobío flagged at least once
    nb = communes[communes.cut_region.isin([8, 16]) & (communes.years_hot > 0)].copy()
    order_u = {"hot_nuble": 0, "hot_conce": 1, "rest_nuble": 2, "rest_biobio": 3}; order_t = {"persistent": 0, "emerging": 1, "receding": 2, "sporadic": 3}
    nb["k1"] = nb.unit7.map(order_u); nb["k2"] = nb.trajectory.map(order_t); nb = nb.sort_values(["k1", "k2", "name"]).reset_index(drop=True)
    ly = local_year[local_year.cut_comuna.isin(nb.cut_comuna)]
    zmat = ly.pivot(index="cut_comuna", columns="year", values="gi_z").reindex(nb.cut_comuna)
    hotm = ly.assign(h=ly.gi_nominal.eq("hot")).pivot(index="cut_comuna", columns="year", values="h").reindex(nb.cut_comuna)
    bhm = ly.assign(h=ly.gi_class.eq("hot")).pivot(index="cut_comuna", columns="year", values="h").reindex(nb.cut_comuna)
    d = fig.add_axes([0.205, 0.012, 0.20, my - 0.012 - 0.055]); d.grid(False)
    cmap = ListedColormap(RATIO_COLOURS); norm = BoundaryNorm(GI_BOUNDS, cmap.N)
    d.imshow(zmat.values, cmap=cmap, norm=norm, aspect="auto", extent=(-0.5, len(YRS) - 0.5, len(nb) - 0.5, -0.5))
    ys, xs = np.where(hotm.values & ~bhm.values); d.scatter(xs, ys, s=4, color="black", marker="o", linewidth=0, zorder=3)
    ys, xs = np.where(bhm.values); d.scatter(xs, ys, s=9, color="black", marker="D", linewidth=0, zorder=3)
    d.set_xticks(range(len(YRS))); d.set_xticklabels(["’" + str(y)[2:] for y in YRS]); d.xaxis.tick_top(); d.tick_params(axis="x", length=0, pad=1)
    d.set_yticks(range(len(nb))); d.set_yticklabels(nb.name, fontsize=6.0); d.tick_params(axis="y", length=0, pad=2)
    for sp in d.spines.values(): sp.set_visible(False)
    bounds = nb.groupby("k1").size().cumsum().values
    for bnd in bounds[:-1]: d.axhline(bnd - 0.5, color="white", lw=2.2)
    start = 0
    for key, end in zip(["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio"], bounds):
        d.plot([len(YRS) - 0.32] * 2, [start - 0.3, end - 0.7], color=COL[key], lw=1.6, clip_on=False, solid_capstyle="butt")
        d.text(len(YRS) - 0.12, (start + end - 1) / 2, wrap(lab(key, lang), 13), ha="left", va="center", fontsize=6.4, clip_on=False, linespacing=1.05)
        start = end
    d.set_xlim(-0.5, len(YRS) - 0.5); d.set_ylim(len(nb) - 0.5, -0.5)
    # (e) communes flagged each year, by unit
    e = fig.add_axes([0.615, 0.33, 0.37, my - 0.33 - 0.075]); clean(e)
    flag = local_year.merge(communes[["cut_comuna", "unit7"]], on="cut_comuna"); flag = flag[flag.gi_nominal == "hot"]
    tab = flag.groupby(["year", "unit7"]).size().unstack(fill_value=0).reindex(YRS).fillna(0)
    bottom = np.zeros(len(YRS))
    for u in ["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio", "maule", "araucania"]:
        v = tab[u].values if u in tab else np.zeros(len(YRS))
        e.bar(YRS, v, bottom=bottom, color=COL[u], width=0.72, label=lab(u, lang), edgecolor="white", linewidth=0.4); bottom += v
    e.set_ylim(0, 40); year_ticks(e, YRS, short=True); e.set_xlim(2018.4, 2024.6)
    e.set_ylabel(text("Communes with local\nconcentration (p ≤ 0.05)", "Comunas con concentración\nlocal (p ≤ 0,05)", lang))
    e.legend(loc="lower right", bbox_to_anchor=(1.035, 1.01), fontsize=6.3, handlelength=1.2, borderaxespad=0.0, ncol=2, columnspacing=0.9, labelspacing=0.3)
    # (f) global clustering by year
    f = fig.add_axes([0.615, 0.045, 0.37, 0.20]); clean(f)
    m = moran[moran.basis.eq("resident") & moran.window.isin([str(y) for y in YRS])].assign(year=lambda t: t.window.astype(int)).set_index("year")
    f.plot(m.index, m.morans_i, color=BLACK, marker="o"); f.set_ylim(0, 0.4); year_ticks(f, YRS, short=True); f.set_xlim(2018.4, 2024.6)
    f.set_ylabel(text("Moran's I of the yearly\nsmoothed ratio", "I de Moran de la razón\nsuavizada anual", lang))
    letter(fig, d, "d", dx=-0.198, dy=0.022); letter(fig, e, "e", dx=-0.09, dy=0.045); letter(fig, f, "f", dx=-0.09)
    save(fig, 'Figure_H5', lang)

# ----------------------------------------------------------------------------- Figure H6: the hospitals
def figH6(lang):
    W, Hh = 175.0, 200.0
    style(); fig = plt.figure(figsize=(W/25.4, Hh/25.4))
    zone = hosp[hosp.cut_region.isin([8, 16])]
    stable = [c for c in HCOL if zone.loc[zone.COD_HOSPITAL == c, "fixed65"].iloc[0]]
    entrants = [c for c in HCOL if c not in stable]
    name = lambda c: zone.loc[zone.COD_HOSPITAL == c, "short"].iloc[0]
    # (a) recording level of each hospital of the territory, age and sex held constant
    a = fig.add_axes([0.098, 0.735, 0.335, 0.215]); clean(a)
    for c in stable + entrants:
        z = zone[zone.COD_HOSPITAL == c].sort_values("year"); z = z[z.n_eligible > 0]
        a.plot(z.year, z.ratio_age_sex, color=HCOL[c], marker=HMK[c], lw=1.2 if c in stable else 0.8, ls="-" if c in stable else ":",
               ms=3.6 if c in stable else 4.6, label=name(c), zorder=3 if c in stable else 4)
    ratio_axis(a, 0.3, 5, [0.3, 0.5, 1, 2, 4], lang); year_ticks(a, YRS, short=True); a.set_xlim(2018.6, 2024.4)
    a.set_ylabel(text("Recording ratio of the hospital\n(Chile = 1; age and sex fixed)", "Razón de registro del hospital\n(Chile = 1; edad y sexo fijos)", lang))
    a.legend(loc="upper left", bbox_to_anchor=(1.01, 1.03), fontsize=6.5, handlelength=1.9, labelspacing=0.36, borderaxespad=0.0)
    # (b) every hospital of the national file: 2019 against 2024
    b = fig.add_axes([0.70, 0.735, 0.285, 0.215]); clean(b, grid="both")
    wide = hosp.pivot_table(index="COD_HOSPITAL", columns="year", values="ratio_age_sex")
    both = wide[[2019, 2024]].dropna(); both = both[(both[2019] > 0) & (both[2024] > 0)]
    inz = both.index.isin(zone.COD_HOSPITAL.unique())
    b.scatter(both[2019][~inz], both[2024][~inz], s=9, color=LIGHT, edgecolor=GREY, linewidth=0.4, zorder=2)
    for c in stable:
        if c in both.index: b.scatter([both[2019][c]], [both[2024][c]], s=22, color=HCOL[c], marker=HMK[c], zorder=4)
    new = wide[wide[2019].isna() & wide[2024].notna()]
    for c in new.index:
        inside = c in HCOL
        b.scatter([0.115], [new[2024][c]], s=22 if inside else 9, color=HCOL[c] if inside else LIGHT, marker=HMK[c] if inside else "o",
                  edgecolor="none" if inside else GREY, linewidth=0.4, zorder=4 if inside else 2, clip_on=False)
    b.plot([0.15, 6], [0.15, 6], color="#555555", lw=0.7, ls=":", zorder=1)
    for axis in ("x", "y"): ratio_axis(b, 0.15, 6, [0.2, 0.5, 1, 2, 5], lang, axis=axis)
    b.set_xlim(0.095, 6); b.axvspan(0.095, 0.15, color=BAND, zorder=0, lw=0)
    b.set_xticks([0.119, 0.5, 1, 2, 5]); b.set_xticklabels([text("new", "nuevo", lang)] + [num(v, lang, 1 if v < 1 else 0) for v in (0.5, 1, 2, 5)])
    b.set_xlabel(text("Recording ratio, 2019", "Razón de registro, 2019", lang)); b.set_ylabel(text("Recording ratio, 2024", "Razón de registro, 2024", lang))
    # (c) quarterly series of six hospitals against the hospitals outside the territory
    out = quarter[quarter.group == "Hospitals outside Ñuble–Biobío"].assign(t=lambda d: d.year + (d.quarter - 0.5) / 4)
    full = {r.hospital: r.COD_HOSPITAL for r in zone.drop_duplicates("COD_HOSPITAL").itertuples()}
    six = ["117101", "117102", "118100", "119100", "120101", "118105"]; axs = []
    for k, c in enumerate(six):
        ax = fig.add_axes([0.108 + k * 0.1495, 0.455, 0.129, 0.165]); clean(ax); axs.append(ax)
        g = quarter[quarter.group.map(full) == c].assign(t=lambda d: d.year + (d.quarter - 0.5) / 4)
        ax.plot(out.t, out.rate, color=GREY, lw=1.0); ax.plot(g.t, g.rate, color=HCOL[c], lw=1.2)
        ax.set_xlim(2019, 2025); ax.set_xticks([2019.5, 2021.5, 2023.5]); ax.set_xticklabels(["’19", "’21", "’23"]); ax.set_ylim(0, 1700)
        ax.set_yticks([0, 500, 1000, 1500]); ax.yaxis.set_major_formatter(FuncFormatter(lambda v, p: num(v, lang)))
        if k: ax.set_yticklabels([])
        ax.text(0.03, 0.97, name(c), transform=ax.transAxes, ha="left", va="top", fontsize=6.8, color=HCOL[c], fontweight="bold")
    axs[0].set_ylabel(text("Eligible episodes per\n100 000 episodes", "Episodios elegibles por\n100 000 episodios", lang))
    axs[5].plot([], [], color=GREY, lw=1.0, label=text("Hospitals outside Ñuble–Biobío", "Hospitales fuera de Ñuble–Biobío", lang))
    axs[5].legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), fontsize=6.5, handlelength=1.6, borderaxespad=0.1)
    # (d) the ratio per resident split into its three factors
    comp = [("sir_resident", BLACK, "o", text("Ratio per resident", "Razón por residente", lang)),
            ("utilisation", BLUE, "s", text("Use of the reporting hospitals", "Uso de los hospitales informantes", lang)),
            ("hospital_level", ORANGE, "D", text("Recording level of the hospitals used", "Nivel de registro de los hospitales usados", lang)),
            ("within_hospital", GREEN, "^", text("Residents within those hospitals", "Residentes dentro de esos hospitales", lang))]
    daxs = []
    for k, u in enumerate(["nuble_biobio", "hot_nuble", "hot_conce"]):
        ax = fig.add_axes([0.098 + k * 0.172, 0.065, 0.15, 0.225]); clean(ax); daxs.append(ax)
        z = decomp[decomp.unit == u].set_index("year")
        for col, colour, mk, label in comp:
            ax.plot(z.index, z[col], color=colour, marker=mk, lw=1.5 if col == "sir_resident" else 1.1, ms=3.0, label=label)
        ratio_axis(ax, 0.45, 3.2, [0.5, 1, 2, 3], lang); ax.set_xticks([2019, 2021, 2023]); ax.set_xticklabels(["’19", "’21", "’23"]); ax.set_xlim(2018.6, 2024.4)
        if k: ax.set_yticklabels([])
        ax.text(0.0, 1.03, wrap(lab(u, lang), 20), transform=ax.transAxes, ha="left", va="bottom", fontsize=6.8, fontweight="bold", linespacing=1.05)
    daxs[0].set_ylabel(text("Ratio (Chile = 1)", "Razón (Chile = 1)", lang))
    daxs[0].legend(loc="lower left", bbox_to_anchor=(-0.02, 1.17), fontsize=6.5, ncol=2, handlelength=1.6, columnspacing=1.0, borderaxespad=0.0, labelspacing=0.3)
    # (e) residents of each unit against other patients of the same hospital, year, age band and sex
    e = fig.add_axes([0.775, 0.065, 0.21, 0.225]); clean(e, grid="x")
    rows = ["hotspot", "hot_nuble", "hot_conce", "rest_nuble", "rest_biobio"]; yl, yt = [], []
    for i, u in enumerate(rows):
        for j, (per, mk, fc) in enumerate((("2019–2021", "o", "white"), ("2022–2024", "o", None))):
            r = within[(within.unit == u) & (within.period == per) & (within.ages == "all ages")].iloc[0]; y = i + (j - 0.5) * 0.36
            e.plot([r.lo, r.hi], [y, y], color=COL[u], lw=1.1); e.plot([r.rr], [y], marker=mk, color=COL[u], mfc=fc or COL[u], ms=4.2, mew=1.0, ls="")
        yt.append(i); yl.append(wrap(lab(u, lang), 14))
    e.set_yticks(yt); e.set_yticklabels(yl, fontsize=6.6, linespacing=1.0); e.set_ylim(len(rows) - 0.45, -0.55); e.tick_params(axis="y", length=0)
    ratio_axis(e, 0.55, 2.1, [0.6, 1, 1.5, 2], lang, axis="x")
    e.set_xlabel(text("Risk ratio within hospital", "Razón de riesgos\ndentro del hospital", lang))
    hh = [Line2D([], [], marker="o", color="#333333", mfc="white", ms=4.2, mew=1.0, lw=1.1, label="2019–2021"),
          Line2D([], [], marker="o", color="#333333", ms=4.2, mew=1.0, lw=1.1, label="2022–2024")]
    e.legend(handles=hh, loc="lower right", bbox_to_anchor=(1.0, 1.02), fontsize=6.5, ncol=2, handlelength=1.6, columnspacing=1.0, borderaxespad=0.0)
    letter(fig, a, "a", dx=-0.092); letter(fig, b, "b", dx=-0.075); letter(fig, axs[0], "c", dx=-0.102, dy=0.022)
    letter(fig, daxs[0], "d", dx=-0.092, dy=0.085); letter(fig, e, "e", dx=-0.165, dy=0.085)
    save(fig, 'Figure_H6', lang)

# ----------------------------------------------------------------------------- Figure H7: community programmes and the long hospital series
def figH7(lang):
    W, Hh = 175.0, 185.0
    style(); fig = plt.figure(figsize=(W/25.4, Hh/25.4))
    xs = [0.085, 0.585]; wd = 0.395
    yrs = list(range(2019, 2026))
    def frame(ax, lo, hi, ticks, years=yrs):
        clean(ax); ratio_axis(ax, lo, hi, ticks, lang); year_ticks(ax, years, short=True); ax.set_xlim(years[0] - 0.4, years[-1] + 0.4)
    # (a) entries to the mental-health programme
    a = fig.add_axes([xs[0], 0.705, wd, 0.21]); frame(a, 0.4, 6, [0.5, 1, 2, 4]); rem_lines(a, "a05_autism", lang, earlier="a05_broad_pre2021")
    a.axvline(2020.5, color="#888888", lw=0.6, ls=(0, (2, 2)))
    a.set_ylabel(text("Entries to the mental-health\nprogramme (ratio)", "Ingresos al programa de\nsalud mental (razón)", lang))
    # (b) children and adolescents followed in December
    b = fig.add_axes([xs[1], 0.705, wd, 0.21]); frame(b, 0.4, 6, [0.5, 1, 2, 4], list(range(2021, 2026))); rem_lines(b, "p2_december", lang)
    b.set_ylabel(text("Under 20 years in follow-up\nin December (ratio)", "Menores de 20 años en\nseguimiento (razón)", lang))
    # (c, d) people under control in December, by level of care
    c = fig.add_axes([xs[0], 0.40, wd, 0.21]); frame(c, 0.4, 10, [0.5, 1, 2, 4, 8]); rem_lines(c, "p6_primary_autism", lang, earlier="p6_primary_broad_pre2021")
    c.axvline(2020.5, color="#888888", lw=0.6, ls=(0, (2, 2)))
    c.set_ylabel(text("Under control in December,\nprimary care (ratio)", "En control en diciembre,\natención primaria (razón)", lang))
    d = fig.add_axes([xs[1], 0.40, wd, 0.21]); frame(d, 0.4, 10, [0.5, 1, 2, 4, 8], list(range(2021, 2026))); rem_lines(d, "p6_specialty_autism", lang)
    d.set_ylabel(text("Under control in December,\nspecialty care (ratio)", "En control en diciembre,\nespecialidad (razón)", lang))
    hl, ll = a.get_legend_handles_labels()
    hl += [Line2D([], [], color="#333333", marker="s", mfc="white", ms=3.2, lw=0.8, ls="--"), Line2D([], [], color="#333333", marker="o", mfc="white", ms=3.4, lw=0.9, ls=":")]
    ll += [text("Broader code, 2019–2020", "Código amplio, 2019–2020", lang), text("2025, provisional", "2025, provisional", lang)]
    fig.legend(hl, ll, loc="upper center", bbox_to_anchor=(0.56, 0.997), ncol=3, fontsize=6.6, handlelength=2.0, columnspacing=1.4, labelspacing=0.3, borderaxespad=0.0)
    # (e) screening and rehabilitation, 2023–2024
    e = fig.add_axes([xs[0] + 0.115, 0.07, wd - 0.115, 0.235]); clean(e, grid="x")
    rows = [("a03_mchat_rf", "M-CHAT-R/F screenings,\nper child under 5", "Tamizajes M-CHAT-R/F,\npor menor de 5 años"),
            ("a03_control_18m", "18-month check-ups,\nper child under 5", "Controles de 18 meses,\npor menor de 5 años"),
            ("a28_primary", "Rehabilitation entries,\nprimary care", "Ingresos a rehabilitación,\natención primaria"),
            ("a28_hospital", "Rehabilitation entries,\nhospitals", "Ingresos a rehabilitación,\nhospitales")]
    us = ["hot_nuble", "hot_conce", "rest_nuble_biobio", "neighbours", "rest_chile"]
    for i, (ind, en, es) in enumerate(rows):
        for j, u in enumerate(us):
            r, lo, hi, o = pooled(u, [2023, 2024], ind, table=rem); y = i + (j - 2) * 0.15
            if o > 0:
                e.plot([max(lo, 0.06), hi], [y, y], color=COL[u], lw=1.0); e.plot([r], [y], marker=MK[u], color=COL[u], ms=3.6, ls="")
    e.set_yticks(range(len(rows))); e.set_yticklabels([text(en, es, lang) for _, en, es in rows], fontsize=6.6, linespacing=1.0); e.set_ylim(len(rows) - 0.5, -0.5); e.tick_params(axis="y", length=0)
    ratio_axis(e, 0.06, 80, [0.1, 0.3, 1, 3, 10, 30], lang, axis="x"); e.set_xlabel(text("Ratio, 2023–2024", "Razón, 2023–2024", lang))
    # (f) principal-diagnosis discharges of residents in every hospital of the country, 2002–2024
    f = fig.add_axes([xs[1], 0.07, wd, 0.235]); clean(f)
    periods = [(2002, 2006), (2007, 2011), (2012, 2015), (2016, 2018), (2019, 2021), (2022, 2024)]
    for j, u in enumerate(["nuble_biobio", "neighbours", "rest_chile"]):
        vals = []
        for (y0, y1) in periods:
            z = deis[(deis.unit == u) & deis.year.between(y0, y1)]; o, ex = z.observed.sum(), z.exp_resident.sum(); lo, hi = poisson_limits([o]); vals.append((o / ex, lo[0] / ex, hi[0] / ex))
        v = np.array(vals); x = np.arange(len(periods)) + (j - 1) * 0.13
        f.errorbar(x, v[:, 0], yerr=[v[:, 0] - v[:, 1], v[:, 2] - v[:, 0]], color=COL[u], marker=MK[u], ms=3.6, lw=1.5 if u == "nuble_biobio" else 1.0, elinewidth=0.8, label=lab(u, lang))
    ratio_axis(f, 0.2, 3.2, [0.25, 0.5, 1, 2], lang); f.set_xticks(range(len(periods))); f.set_xticklabels([f"{a_}–\n{str(b_)[2:]}" for a_, b_ in periods], fontsize=6.8); f.set_xlim(-0.5, len(periods) - 0.5)
    f.set_ylabel(text("Discharges, autism as principal\ndiagnosis (ratio)", "Egresos con autismo como\ndiagnóstico principal (razón)", lang))
    letter(fig, a, "a", dx=-0.08, dy=0.006); letter(fig, b, "b", dx=-0.08, dy=0.006); letter(fig, c, "c", dx=-0.08, dy=0.016); letter(fig, d, "d", dx=-0.08, dy=0.016)
    letter(fig, e, "e", dx=-0.195); letter(fig, f, "f", dx=-0.08)
    save(fig, 'Figure_H7', lang)

# ----------------------------------------------------------------------------- Figure H8: what the episodes look like
def figH8(lang):
    W, Hh = 175.0, 185.0
    style(); fig = plt.figure(figsize=(W/25.4, Hh/25.4))
    # (a) share of the eligible episodes with each characteristic, 2022–2024
    a = fig.add_axes([0.255, 0.065, 0.255, 0.875]); clean(a, grid="x")
    y, ticks, labels = 0.0, [], []
    for head, dim, levels, en, es in PROFILE_ROWS:
        if head:
            y += 0.9 if ticks else 0.0
            a.text(-0.98, y - 0.05, text(*HEADINGS[head], lang), transform=a.get_yaxis_transform(), ha="left", va="center", fontsize=6.9, fontweight="bold")
            y += 1.0
        vals = [100 * profile_share(u, dim, levels) for u in PROFILE_UNITS]
        a.plot([min(vals), max(vals)], [y, y], color=LIGHT, lw=0.9, zorder=1)
        for u, v in zip(PROFILE_UNITS, vals): a.plot([v], [y], marker=MK[u], color=COL[u], ms=3.9, ls="", zorder=3 if u.startswith("hot") else 2)
        ticks.append(y); labels.append(text(en, es, lang)); y += 1.0
    a.set_yticks(ticks); a.set_yticklabels(labels, fontsize=6.6); a.set_ylim(y - 0.3, -0.9); a.tick_params(axis="y", length=0)
    a.set_xlim(0, 75); a.set_xticks([0, 25, 50, 75]); a.set_xlabel(text("Eligible episodes, 2022–2024 (%)", "Episodios elegibles, 2022–2024 (%)", lang))
    hd = [Line2D([], [], marker=MK[u], color=COL[u], ms=3.9, ls="", label=lab(u, lang)) for u in PROFILE_UNITS]
    fig.legend(handles=hd, loc="upper left", bbox_to_anchor=(0.06, 0.998), ncol=2, fontsize=6.6, handletextpad=0.2, columnspacing=1.2, labelspacing=0.3, borderaxespad=0.0)
    # (b) which F84 code, by period
    b = fig.add_axes([0.70, 0.715, 0.285, 0.215]); clean(b, grid="x")
    codes = [("F840", "F84.0", BLUE), ("F841", "F84.1", SKY), ("F845", "F84.5", GREEN), ("F848", "F84.8", GOLD), ("F849", "F84.9", PINK)]
    pos, names = [], []
    for i, u in enumerate(PROFILE_UNITS):
        for j, per in enumerate(("2019–2021", "2022–2024")):
            yy = i * 2.5 + j; left = 0.0
            for code, label, colour in codes:
                v = 100 * profile_share(u, "subcode", code, per)
                b.barh(yy, v, left=left, color=colour, height=0.82, edgecolor="white", linewidth=0.3, label=label if (i == 0 and j == 0) else None); left += v
            pos.append(yy); names.append(per)
        b.text(-0.46, i * 2.5 + 0.5, wrap(lab(u, lang), 12), transform=b.get_yaxis_transform(), ha="right", va="center", fontsize=6.3, linespacing=1.0)
    b.set_yticks(pos); b.set_yticklabels(names, fontsize=6.0); b.set_ylim(max(pos) + 0.6, -0.6); b.tick_params(axis="y", length=0, pad=1)
    b.set_xlim(0, 100); b.set_xlabel(text("Eligible episodes by F84 code (%)", "Episodios elegibles por código F84 (%)", lang))
    b.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=5, fontsize=6.3, handlelength=0.9, columnspacing=0.7, handletextpad=0.3, borderaxespad=0.1)
    # (c) how many diagnoses the episode carries
    c = fig.add_axes([0.62, 0.405, 0.365, 0.19]); clean(c)
    bins = ["1", "2", "3", "4-5", "6-7", "8-10", "11+"]
    for u in PROFILE_UNITS:
        c.plot(range(len(bins)), [100 * profile_share(u, "depth_bin", k) for k in bins], color=COL[u], marker=MK[u], lw=1.1)
    c.set_xticks(range(len(bins))); c.set_xticklabels([k.replace("-", "–") for k in bins]); c.set_ylim(0, 38)
    c.set_xlabel(text("Diagnoses coded in the episode", "Diagnósticos codificados en el episodio", lang)); c.set_ylabel(text("Eligible episodes,\n2022–2024 (%)", "Episodios elegibles,\n2022–2024 (%)", lang))
    # (d) the insurance group of the patient
    d = fig.add_axes([0.62, 0.065, 0.365, 0.215]); clean(d)
    groups = [("FONASA INSTITUCIONAL - (MAI) A", "A"), ("FONASA INSTITUCIONAL - (MAI) B", "B"), ("FONASA INSTITUCIONAL - (MAI) C", "C"), ("FONASA INSTITUCIONAL - (MAI) D", "D")]
    width = 0.2
    for j, u in enumerate(PROFILE_UNITS):
        d.bar(np.arange(4) + (j - 1.5) * width, [100 * profile_share(u, "insurance", g) for g, _ in groups], width=width * 0.92, color=COL[u])
    d.set_xticks(range(4)); d.set_xticklabels([k for _, k in groups]); d.set_ylim(0, 60)
    d.set_xlabel(text("FONASA income group (A lowest)", "Tramo de ingreso de FONASA (A el menor)", lang)); d.set_ylabel(text("Eligible episodes,\n2022–2024 (%)", "Episodios elegibles,\n2022–2024 (%)", lang))
    letter(fig, a, "a", dx=-0.25, dy=0.016); letter(fig, b, "b", dx=-0.155, dy=0.035); letter(fig, c, "c", dx=-0.075); letter(fig, d, "d", dx=-0.075)
    save(fig, 'Figure_H8', lang)

# ----------------------------------------------------------------------------- the figures the text quotes
def quoted(lang):
    """Every figure the text of the chapter quotes, computed from the tables and formatted for the language.
    The prose reads them from here, so no number in it is typed by hand."""
    from types import SimpleNamespace
    f = lambda v, d=2: num(v, lang, d)
    both = lambda items: (", ".join(items[:-1]) + text(" and ", " y ", lang) + items[-1]) if len(items) > 1 else items[0]
    q = {}
    # where the communes stand in the country
    rk = national_ranking(); hot = rk[rk.cluster]; nb = rk.cut_region.isin([8, 16])
    q["n_ranked"] = str(len(rk)); q["ranks"] = both([str(r) for r in hot["rank"]])
    q["cluster_top15"] = str(int((hot["rank"] <= 15).sum())); q["cluster_below60"] = str(int((hot["rank"] > 60).sum()))
    q["top5"] = both(list(rk.name[:5])); q["top5_outside_cluster"] = both(list(rk[:5][~rk.cluster[:5]].name))
    q["top10_nb"] = str(int(nb[:10].sum())); q["top20_nb"] = str(int(nb[:20].sum())); q["top20_cluster"] = str(int(rk.cluster[:20].sum()))
    q["top20_elsewhere"] = both(list(rk[:20][~nb[:20]].name))
    full = period[(period.window == "full") & (period.basis == "resident")]
    q["hh_nominal"] = str(int((full.lisa_nominal == "HH").sum())); q["hh_nominal_nb"] = str(int(((full.lisa_nominal == "HH") & full.cut_region.isin([8, 16])).sum()))
    q["hh_bh"] = str(int((full.lisa_class == "HH").sum())); q["n_graph"] = str(int(full.lisa_class.notna().sum()))
    high = rk[rk.sir_lo > 1.5]; q["above15"] = str(len(high)); q["above15_nb"] = str(int(high.cut_region.isin([8, 16]).sum()))
    q["cluster_sig"] = str(int((hot.sir_lo > 1).sum())); q["cluster_not_sig_n"] = str(int((hot.sir_lo <= 1).sum())); q["cluster_not_sig"] = both(list(hot[hot.sir_lo <= 1].name))
    size = units.set_index("unit").population_2024
    q["pop_hot_nuble"] = f(size["hot_nuble"], 0); q["pop_hot_conce"] = f(size["hot_conce"], 0); q["pop_ratio"] = f(size["hot_conce"] / size["hot_nuble"], 0)
    reg = uy[(uy.unit_type == "region") & (uy.indicator == "grd_eligible")]
    for y in (2019, 2024):
        z = reg[reg.year == y].sort_values("sir_resident", ascending=False).reset_index(drop=True)
        q[f"regions_{y}"] = both([f"{lab(r.unit, lang)} ({f(r.sir_resident)})" for r in z.iloc[:3].itertuples()])
        for name, unit in (("nuble", "region_16"), ("biobio", "region_08"), ("magallanes", "region_12")):
            q[f"{name}_{y}"] = f(z.loc[z.unit == unit, "sir_resident"].iloc[0]); q[f"{name}_rank_{y}"] = str(int(z.index[z.unit == unit][0]) + 1)
    tot = uy[(uy.unit == "chile") & (uy.indicator == "grd_eligible")].set_index("year")
    for u in ("nuble_biobio", "hotspot"):
        z = uy[(uy.unit == u) & (uy.indicator == "grd_eligible")].set_index("year")
        for y in (2019, 2024):
            q[f"share_{u}_{y}"] = f(100 * z.observed[y] / tot.observed[y], 1); q[f"people_{u}_{y}"] = f(100 * z.population[y] / tot.population[y], 1)
    # time
    for u in ("hotspot", "nuble_biobio", "hot_nuble", "hot_conce", "rest_nuble_biobio", "rest_nuble", "neighbours", "maule", "araucania", "rest_chile", "chile"):
        z = ratio(u); a = asr(u)
        for y in YRS: q[f"r_{u}_{y}"] = f(z.sir[y])
        q[f"n_{u}_2019"] = f(z.observed[2019], 0); q[f"n_{u}_2024"] = f(z.observed[2024], 0)
        q[f"rate_{u}_2019"] = f(a.asr[2019], 1); q[f"rate_{u}_2024"] = f(a.asr[2024], 1); q[f"fold_{u}"] = f(fold(a, 2019, 2024)[0], 1)
        q[f"gain_{u}"] = f(a.asr[2024] - a.asr[2019], 0); q[f"r_{u}_min"] = f(z.sir.min()); q[f"r_{u}_max"] = f(z.sir.max())
    m = lambda *a, **k: with_ci(*model(*a, **k)[:3], lang)
    q["m_hot"] = m("hotspot", "change_2019_2024"); q["m_hot_p"] = p_text(model("hotspot", "change_2019_2024")[3], lang)
    q["m_nb"] = m("nuble_biobio", "change_2019_2024", grouping="two units")
    q["m_nb_episode"] = m("nuble_biobio", "change_2019_2024", denominator="episode", grouping="two units")
    q["m_hot_episode"] = m("hotspot", "change_2019_2024", denominator="episode")
    q["m_nb_fixed"] = m("nuble_biobio", "change_2019_2024", indicator="grd_fixed65", grouping="two units")
    q["m_hot_vs_chile"] = m("hotspot", "relative_change_2019_2024", reference="rest_chile")
    q["m_hot_vs_rest"] = m("hotspot", "relative_change_2019_2024", reference="rest_nuble_biobio")
    q["m_hot_vs_neighbours"] = m("hotspot", "relative_change_2019_2024", reference="neighbours")
    for u in ("hot_nuble", "hot_conce", "rest_nuble", "maule", "araucania"):
        q[f"m7_{u}"] = m(u, "change_2019_2024", grouping="seven units")
    # the part in Ñuble rose and then fell, so its fitted trend is read next to the quotient of its last and first years and to the two halves
    z = ratio("hot_nuble"); q["fold_ratio_hot_nuble"] = f(z.sir[2024] / z.sir[2019], 1)
    q["m7_late_hot_nuble"] = m("hot_nuble", "late_vs_early", grouping="seven units", spec="period")
    q["m_late_hot"] = m("hotspot", "late_vs_early", spec="period")
    for u in ("alt_nominal", "alt_early", "alt_late"):
        z = ratio(u); q[f"r_{u}_2019"] = f(z.sir[2019]); q[f"r_{u}_2024"] = f(z.sir[2024]); q[f"k_{u}"] = str(int(units.loc[units.unit == u, "n_communes"].iloc[0]))
    for u in ("hs_Ñuble", "hs_Talcahuano", "hs_Concepción", "hs_Biobío", "hs_Arauco"):
        z = ratio(u); key = u[3:].lower().replace("ñ", "n").replace("ó", "o").replace("í", "i")
        q[f"hs_{key}_2019"] = f(z.sir[2019]); q[f"hs_{key}_2024"] = f(z.sir[2024]); q[f"hs_{key}_max"] = f(z.sir.max()); q[f"hs_{key}_peak"] = str(int(z.sir.idxmax()))
    # space and time
    mo = moran[moran.basis == "resident"].set_index("window")
    q["moran_2019"] = f(mo.morans_i["2019"]); q["moran_2020"] = f(mo.morans_i["2020"]); q["moran_2024"] = f(mo.morans_i["2024"])
    q["hh_early"] = str(int(mo.n_high_high_bh["early"])); q["hh_late"] = str(int(mo.n_high_high_bh["late"]))
    tr = communes[communes.cut_region.isin([8, 16])]
    for k in ("persistent", "emerging", "receding", "sporadic", "never"): q[f"traj_{k}"] = str(int((tr.trajectory == k).sum()))
    q["n_nb_communes"] = str(len(tr)); q["emerging_cluster"] = both(sorted(tr[(tr.trajectory == "emerging") & tr.cut_comuna.isin(HOT)].name))
    q["receding_names"] = both(sorted(tr[tr.trajectory == "receding"].name))
    # hospitals
    nat = hosp.groupby("year").national_rate.first(); q["nat_rate_2019"] = f(nat[2019], 0); q["nat_rate_2024"] = f(nat[2024], 0)
    last = hosp[hosp.year == 2024].copy(); last["rank"] = last.ratio_age_sex.rank(ascending=False, method="min")
    q["n_hospitals"] = str(len(last)); q["top15_hospitals_nb"] = str(int((last[last["rank"] <= 15].cut_region.isin([8, 16])).sum()))
    q["n_new_hospitals"] = str(int((hosp.groupby("COD_HOSPITAL").first_year.first() > 2019).sum()))
    q["n_new_hospitals_nb"] = str(int((hosp[hosp.cut_region.isin([8, 16])].groupby("COD_HOSPITAL").first_year.first() > 2019).sum()))
    for code, key in (("117101", "chillan"), ("117102", "sancarlos"), ("118100", "grant"), ("119100", "higueras"), ("120101", "losangeles"), ("119102", "penco"), ("118105", "coronel")):
        z = hosp[hosp.COD_HOSPITAL == code].set_index("year")
        for y in (2019, 2024):
            if y in z.index: q[f"h_{key}_{y}"] = f(z.ratio_age_sex[y]); q[f"hr_{key}_{y}"] = f(z.rate[y], 0)
    for u in ("nuble_biobio", "hotspot", "hot_nuble", "hot_conce"):
        z = decomp[decomp.unit == u].set_index("year")
        for y in (2019, 2024):
            q[f"use_{u}_{y}"] = f(z.utilisation[y]); q[f"level_{u}_{y}"] = f(z.hospital_level[y]); q[f"within_{u}_{y}"] = f(z.within_hospital[y])
    for u in ("hotspot", "hot_nuble", "hot_conce"):
        r = within[(within.unit == u) & (within.period == "2019–2024") & (within.ages == "all ages")].iloc[0]; q[f"mh_{u}"] = with_ci(r.rr, r.lo, r.hi, lang)
    fl = flows[flows.unit.isin(["hot_nuble", "hot_conce"]) & flows.year.isin(LATE)].groupby(["unit", "COD_HOSPITAL"]).n_eligible.sum()
    q["flow_nuble_two"] = f(100 * (fl["hot_nuble"]["117101"] + fl["hot_nuble"]["117102"]) / fl["hot_nuble"].sum(), 0)
    q["flow_conce_two"] = f(100 * (fl["hot_conce"]["118100"] + fl["hot_conce"]["119100"]) / fl["hot_conce"].sum(), 0)
    # community programmes and the long series
    firm = [2021, 2022, 2023, 2024]
    for ind, years, key in (("a05_autism", firm, "a05"), ("a05_broad_pre2021", [2019, 2020], "a05_old"), ("p2_december", firm, "p2"), ("p6_primary_autism", firm, "p6p"),
                            ("p6_specialty_autism", firm, "p6s"), ("a03_mchat_rf", [2023, 2024], "mchat"), ("a28_primary", [2023, 2024], "a28p"), ("a28_hospital", [2023, 2024], "a28h")):
        for u in ("nuble_biobio", "hot_nuble", "hot_conce", "rest_chile"):
            q[f"{key}_{u}"] = f(pooled(u, years, ind, table=rem)[0])
    z = rem[(rem.indicator == "a28_hospital") & rem.year.isin([2023, 2024])]
    q["a28h_share"] = f(100 * z[z.unit == "hot_nuble"].observed.sum() / z[z.unit == "chile"].observed.sum(), 0)
    q["a28h_n"] = f(z[z.unit == "hot_nuble"].observed.sum(), 0); q["a28h_total"] = f(z[z.unit == "chile"].observed.sum(), 0)
    for (y0, y1) in ((2002, 2006), (2016, 2018), (2019, 2021), (2022, 2024)):
        z = deis[(deis.unit == "nuble_biobio") & deis.year.between(y0, y1)]; q[f"deis_{y0}"] = f(z.observed.sum() / z.exp_resident.sum()); q[f"deis_n_{y0}"] = f(z.observed.sum(), 0)
    # the episodes
    P = lambda u, dim, lev, per="2022–2024", d=1: f(100 * profile_share(u, dim, lev, per), d)
    for u in ("hot_nuble", "hot_conce", "hotspot", "rest_chile"):
        q[f"f840_{u}"] = P(u, "subcode", "F840", d=0); q[f"f849_{u}"] = P(u, "subcode", "F849", d=0); q[f"k02_{u}"] = P(u, "principal_code3", "K02")
        q[f"secondary_{u}"] = P(u, "position", "secondary_only", d=0); q[f"fonasa_a_{u}"] = P(u, "insurance", "FONASA INSTITUCIONAL - (MAI) A", d=0)
        q[f"under5_{u}"] = P(u, "age_band", "0-4", d=0); q[f"dent_{u}"] = P(u, "specialty", "ODONTOPEDIATRÍA")
        q[f"depth_{u}"] = f(profile_share(u, "depth_sum", "mean"), 1)
    q["blanked"] = f(period.small_cell.sum(), 0); q["period_rows"] = f(len(period), 0); q["n_controls"] = str(len(controls)); q["controls_ok"] = str(int(controls.match.sum()))
    return SimpleNamespace(**q)

# ----------------------------------------------------------------------------- tables
def tabH1(lang):
    """The territories the chapter compares: communes, residents and eligible episodes."""
    tot = uy[(uy.unit == "chile") & (uy.indicator == "grd_eligible")]
    rows = []
    for u in ["hot_nuble", "hot_conce", "hotspot", "rest_nuble", "rest_biobio", "nuble_biobio", "maule", "araucania", "rest_chile", "chile"]:
        info = units[units.unit == u].iloc[0]; z = uy[(uy.unit == u) & (uy.indicator == "grd_eligible")]
        rows.append({text("Territory", "Territorio", lang): lab(u, lang), text("Communes", "Comunas", lang): str(int(info.n_communes)),
                     text("Residents, 2024", "Residentes, 2024", lang): num(info.population_2024, lang),
                     text("% of the country", "% del país", lang): num(100 * info.population_2024 / units.loc[units.unit == "chile", "population_2024"].iloc[0], lang, 1),
                     text("Eligible episodes, 2019–2024", "Episodios elegibles, 2019–2024", lang): num(z.observed.sum(), lang),
                     text("% of the country's episodes", "% de los episodios del país", lang): num(100 * z.observed.sum() / tot.observed.sum(), lang, 1)})
    return pd.DataFrame(rows), text("The territories compared. The cluster is the sum of its two parts and Ñuble–Biobío is the sum of the cluster and the rest of both regions",
                                    "Los territorios comparados. El conglomerado es la suma de sus dos partes y Ñuble–Biobío es la suma del conglomerado y del resto de ambas regiones", lang)

def tabH2(lang):
    """The twenty communes with the highest smoothed ratio in the country, 2019–2024."""
    rk = national_ranking(); t = rk.iloc[:20]
    where = lambda r: (text("Cluster", "Conglomerado", lang) if r.cluster else
                       text("High–High, p ≤ 0.05", "Alto–Alto, p ≤ 0,05", lang) if r.lisa_nominal == "HH" else text("none", "ninguna", lang))
    out = pd.DataFrame({
        text("Rank", "Lugar", lang): t["rank"].astype(str),
        text("Commune", "Comuna", lang): t["name"],
        text("Region", "Región", lang): [region_name(r, lang) for r in t.cut_region],
        text("Episodes", "Episodios", lang): [num(v, lang) for v in t.observed],
        text("Expected", "Esperados", lang): [num(v, lang, 1) for v in t.expected],
        text("Ratio (95% CI)", "Razón (IC 95%)", lang): [with_ci(r.sir, r.sir_lo, r.sir_hi, lang) for r in t.itertuples()],
        text("Smoothed ratio", "Razón suavizada", lang): [num(v, lang, 2) for v in t.sir_eb],
        text("Local concentration", "Concentración local", lang): [where(r) for r in t.itertuples()]})
    return out, text(f"The twenty communes with the highest smoothed ratio among the {len(rk)} with five or more eligible episodes, 2019–2024",
                     f"Las veinte comunas con la razón suavizada más alta entre las {len(rk)} con cinco o más episodios elegibles, 2019–2024", lang)

def tabH3(lang):
    """The twelve communes of the cluster: level, national rank and the two halves of the window."""
    res, epi = national_ranking("resident"), national_ranking("episode")
    half = period[(period.basis == "resident") & period.window.isin(["early", "late"])].pivot(index="cut_comuna", columns="window", values="sir_eb")
    info = communes.set_index("cut_comuna"); withheld = text("withheld", "reservado", lang)
    rows = []
    for r in res[res.cluster].itertuples():
        e = epi[epi.cut_comuna == r.cut_comuna].iloc[0]
        rows.append({
            text("Commune", "Comuna", lang): r.name, text("Region", "Región", lang): region_name(r.cut_region, lang),
            text("Residents, 2024", "Residentes, 2024", lang): num(info.population_2024[r.cut_comuna], lang),
            text("Episodes", "Episodios", lang): num(r.observed, lang),
            text("Ratio per resident (95% CI)", "Razón por residente (IC 95%)", lang): with_ci(r.sir, r.sir_lo, r.sir_hi, lang),
            text(f"Rank of {len(res)}", f"Lugar entre {len(res)}", lang): str(r.rank),
            text("Ratio per GRD episode (95% CI)", "Razón por episodio GRD (IC 95%)", lang): with_ci(e.sir, e.sir_lo, e.sir_hi, lang),
            text(f"Rank of {len(epi)}, per episode", f"Lugar entre {len(epi)}, por episodio", lang): str(e["rank"]),
            text("Smoothed ratio, 2019–2021", "Razón suavizada, 2019–2021", lang): withheld if pd.isna(half.early[r.cut_comuna]) else num(half.early[r.cut_comuna], lang, 2),
            text("Smoothed ratio, 2022–2024", "Razón suavizada, 2022–2024", lang): withheld if pd.isna(half.late[r.cut_comuna]) else num(half.late[r.cut_comuna], lang, 2),
            text("Years flagged, of 6", "Años señalada, de 6", lang): str(int(info.years_hot[r.cut_comuna]))})
    return pd.DataFrame(rows), text("The twelve communes of the cluster, 2019–2024, in the order of their national rank",
                                    "Las doce comunas del conglomerado, 2019–2024, en el orden de su lugar nacional", lang)

def tabH4(lang):
    """Standardised ratio by year and age-standardised rates at both ends, for the territorial units."""
    rows = []
    for u in ["hotspot", "hot_nuble", "hot_conce", "rest_nuble_biobio", "nuble_biobio", "maule", "araucania", "rest_chile", "chile"]:
        z = ratio(u); a = asr(u); f = fold(a, 2019, 2024)
        row = {text("Territory", "Territorio", lang): lab(u, lang)}
        row.update({str(y): num(z.sir[y], lang, 2) for y in YRS})
        row[text("Episodes, 2019", "Episodios, 2019", lang)] = num(z.observed[2019], lang)
        row[text("Episodes, 2024", "Episodios, 2024", lang)] = num(z.observed[2024], lang)
        row[text("Rate, 2019", "Tasa, 2019", lang)] = num(a.asr[2019], lang, 1)
        row[text("Rate, 2024", "Tasa, 2024", lang)] = num(a.asr[2024], lang, 1)
        row[text("Times higher (95% CI)", "Veces más alta (IC 95%)", lang)] = with_ci(*f, lang, 1)
        rows.append(row)
    return pd.DataFrame(rows), text("Standardised ratio by year (Chile of the same year = 1) and age-standardised rate per 100 000 residents in 2019 and 2024",
                                    "Razón estandarizada por año (Chile del mismo año = 1) y tasa estandarizada por edad por 100 000 residentes en 2019 y 2024", lang)

def tabH5(lang):
    """Change of the ratio between 2019 and 2024 from the commune-clustered Poisson models."""
    change = text("Change of the ratio, 2019 to 2024 (95% CI)", "Cambio de la razón, 2019 a 2024 (IC 95%)", lang)
    what, who = text("Comparison", "Comparación", lang), text("Territory", "Territorio", lang)
    rows = []
    def add(label, u, **kw):
        est, lo, hi, p = model(u, **kw)
        rows.append({what: label, who: lab(u, lang), change: with_ci(est, lo, hi, lang), "p": p_text(p, lang)})
    spec = [("resident", "grd_eligible", text("Against the country, per resident", "Frente al país, por residente", lang)),
            ("fonasa", "grd_eligible", text("Against the country, per FONASA beneficiary", "Frente al país, por beneficiario FONASA", lang)),
            ("episode", "grd_eligible", text("Against the country, per GRD episode of residents", "Frente al país, por episodio GRD de residentes", lang)),
            ("resident", "grd_fixed65", text("Against the country, stable 65 hospitals", "Frente al país, 65 hospitales estables", lang)),
            ("resident", "grd_persons", text("Against the country, persons within year", "Frente al país, personas en el año", lang))]
    for den, ind, label in spec:
        add(label, "hotspot", term="change_2019_2024", indicator=ind, denominator=den, grouping="four units")
        add(label, "nuble_biobio", term="change_2019_2024", indicator=ind, denominator=den, grouping="two units")
    against = {"rest_chile": ("Against the rest of Chile", "Frente al resto de Chile"),
               "rest_nuble_biobio": ("Against the rest of Ñuble–Biobío", "Frente al resto de Ñuble–Biobío"),
               "neighbours": ("Against Maule and La Araucanía", "Frente a Maule y La Araucanía"),
               "outside_nuble_biobio": ("Against Chile outside Ñuble–Biobío", "Frente a Chile fuera de Ñuble–Biobío")}
    for ref in ("rest_chile", "rest_nuble_biobio", "neighbours"):
        add(text(*against[ref], lang), "hotspot", term="relative_change_2019_2024", reference=ref)
    add(text(*against["outside_nuble_biobio"], lang), "nuble_biobio", term="relative_change_2019_2024", grouping="two units", reference="outside_nuble_biobio")
    for u in ["hot_nuble", "hot_conce", "rest_nuble", "rest_biobio", "maule", "araucania", "rest_chile"]:
        add(text("Against the country, seven territories", "Frente al país, siete territorios", lang), u, term="change_2019_2024", grouping="seven units")
    return pd.DataFrame(rows), text("Change of the standardised ratio between 2019 and 2024; Poisson models with the expected count as offset and errors clustered by commune",
                                    "Cambio de la razón estandarizada entre 2019 y 2024; modelos de Poisson con el recuento esperado como compensación y errores agrupados por comuna", lang)

def tabH6(lang):
    """The ten hospitals of Ñuble–Biobío in the GRD file: recording level in 2019 and 2024."""
    last = hosp[hosp.year == 2024].copy(); last["rank"] = last.ratio_age_sex.rank(ascending=False, method="min")
    zone = hosp[hosp.cut_region.isin([8, 16])]; rows = []
    for code in HCOL:
        z = zone[zone.COD_HOSPITAL == code].set_index("year"); first = int(z.first_year.iloc[0])
        absent = text("not in the file", "fuera del archivo", lang)
        cell = lambda col, y, dec=0: num(z[col][y], lang, dec) if y in z.index else absent
        rows.append({
            text("Hospital", "Hospital", lang): z.hospital.iloc[0], text("In the file since", "En el archivo desde", lang): str(first),
            text("Eligible episodes, 2019", "Episodios elegibles, 2019", lang): cell("n_eligible", 2019),
            text("Eligible episodes, 2024", "Episodios elegibles, 2024", lang): cell("n_eligible", 2024),
            text("Per 100 000 episodes, 2019", "Por 100 000 episodios, 2019", lang): cell("rate", 2019),
            text("Per 100 000 episodes, 2024", "Por 100 000 episodios, 2024", lang): cell("rate", 2024),
            text("Recording ratio, 2019 (95% CI)", "Razón de registro, 2019 (IC 95%)", lang): with_ci(z.ratio_age_sex[2019], z.ratio_lo[2019], z.ratio_hi[2019], lang) if 2019 in z.index else absent,
            text("Recording ratio, 2024 (95% CI)", "Razón de registro, 2024 (IC 95%)", lang): with_ci(z.ratio_age_sex[2024], z.ratio_lo[2024], z.ratio_hi[2024], lang),
            text(f"Rank of {len(last)} in 2024", f"Lugar entre {len(last)} en 2024", lang): str(int(last.loc[last.COD_HOSPITAL == code, "rank"].iloc[0]))})
    return pd.DataFrame(rows), text("Hospitals of Ñuble and Biobío in the GRD file: eligible episodes, rate per 100 000 episodes and recording ratio with age and sex held constant (Chile = 1)",
                                    "Hospitales de Ñuble y Biobío en el archivo GRD: episodios elegibles, tasa por 100 000 episodios y razón de registro con edad y sexo constantes (Chile = 1)", lang)

def tabH7(lang):
    """Where the eligible episodes of the residents of each part of the cluster are recorded."""
    f = flows[flows.unit.isin(["hot_nuble", "hot_conce"])].copy()
    f["period"] = np.where(f.year.isin(EARLY), "2019–2021", "2022–2024")
    g = f.groupby(["unit", "period", "hospital"]).n_eligible.sum().reset_index()
    g["total"] = g.groupby(["unit", "period"]).n_eligible.transform("sum")
    order = g.groupby("hospital").n_eligible.sum().sort_values(ascending=False)
    order = [h for h in order.index if h != "Other hospitals" and order[h] > 0] + ["Other hospitals"]
    rows = []
    for h in order:
        row = {text("Hospital", "Hospital", lang): text("Other hospitals", "Otros hospitales", lang) if h == "Other hospitals" else h}
        for u in ("hot_nuble", "hot_conce"):
            for per in ("2019–2021", "2022–2024"):
                z = g[(g.unit == u) & (g.period == per) & (g.hospital == h)]
                n = 0 if z.empty else z.n_eligible.iloc[0]; tot = g[(g.unit == u) & (g.period == per)].total.iloc[0]
                row[f"{lab(u, lang)}, {per}"] = f"{num(n, lang)} ({num(100 * n / tot, lang, 1)}%)"
        rows.append(row)
    return pd.DataFrame(rows), text("Eligible episodes of the residents of each part of the cluster by hospital of record, n (% of the part and period)",
                                    "Episodios elegibles de los residentes de cada parte del conglomerado según hospital de registro, n (% de la parte y del periodo)", lang)

def tabH8(lang):
    """The community series of the territory against the country, pooled over the firm years."""
    series = [("a05_broad_pre2021", [2019, 2020], "Entries to the mental-health programme, broader code, 2019–2020", "Ingresos al programa de salud mental, código amplio, 2019–2020"),
              ("a05_autism", [2021, 2022, 2023, 2024], "Entries to the mental-health programme, autism-specific code, 2021–2024", "Ingresos al programa de salud mental, código específico de autismo, 2021–2024"),
              ("p2_december", [2021, 2022, 2023, 2024], "Under 20 years in follow-up in December, 2021–2024", "Menores de 20 años en seguimiento en diciembre, 2021–2024"),
              ("p6_primary_autism", [2021, 2022, 2023, 2024], "Under control in December, primary care, 2021–2024", "En control en diciembre, atención primaria, 2021–2024"),
              ("p6_specialty_autism", [2021, 2022, 2023, 2024], "Under control in December, specialty care, 2021–2024", "En control en diciembre, especialidad, 2021–2024"),
              ("a03_mchat_rf", [2023, 2024], "M-CHAT-R/F screenings per child under five, 2023–2024", "Tamizajes M-CHAT-R/F por menor de cinco años, 2023–2024"),
              ("a28_primary", [2023, 2024], "Rehabilitation entries with an autism condition, primary care, 2023–2024", "Ingresos a rehabilitación con condición de autismo, atención primaria, 2023–2024"),
              ("a28_hospital", [2023, 2024], "Rehabilitation entries with an autism condition, hospitals, 2023–2024", "Ingresos a rehabilitación con condición de autismo, hospitales, 2023–2024")]
    rows = []
    for ind, years, en, es in series:
        row = {text("Series", "Serie", lang): text(en, es, lang)}
        for u in LINE6:
            r, lo, hi, o = pooled(u, years, ind, table=rem); row[lab(u, lang)] = with_ci(r, lo, hi, lang)
        rows.append(row)
    return pd.DataFrame(rows), text("Community series by location of the reporting establishment: ratio to the country (95% CI), pooled over the years shown",
                                    "Series comunitarias según la ubicación del establecimiento informante: razón respecto del país (IC 95%), agregada sobre los años indicados", lang)

def tabH9(lang):
    """The checks the analysis module runs on its own output."""
    c = controls.copy()
    def value(v):
        if pd.isna(v): return ""
        if float(v).is_integer(): return num(v, lang)
        return ("<" + num(0.001, lang, 3)) if abs(v) < 0.001 else num(v, lang, 4)
    out = pd.DataFrame({text("Check", "Control", lang): c.control,
                        text("Expected", "Esperado", lang): [value(v) for v in c.expected],
                        text("Observed", "Observado", lang): [value(v) for v in c.observed],
                        text("Holds", "Se cumple", lang): np.where(c.match, text("yes", "sí", lang), text("no", "no", lang)),
                        text("What it checks", "Qué verifica", lang): c.note if lang == "en" else c.note_es})
    return out, text(f"The {len(c)} checks written by the analysis module with the tables", f"Los {len(c)} controles que el módulo de análisis escribe junto con las tablas", lang)

if __name__ == '__main__':
    which = [int(x) for x in sys.argv[1:]] or list(range(1, 9))
    figures = {1: figH1, 2: figH2, 3: figH3, 4: figH4, 5: figH5, 6: figH6, 7: figH7, 8: figH8}
    for lang in ('en', 'es'):
        for k in which: figures[k](lang)
    write_qa('figuras_hotspot_qa.json')
