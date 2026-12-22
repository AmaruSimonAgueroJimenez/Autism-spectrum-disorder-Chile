"""Generate the chapter on the Ñuble–Biobío cluster in English and in Spanish, with its code inlined.

    docs/hotspot.qmd       English
    docs/hotspot_es.qmd    Spanish

Both pages carry the code that draws each figure and builds each table, as the rest of the site does. That
code lives once, in `docs/study/figuras_hotspot.py`, which stays in place so the plates can be rebuilt
outside the site. The two pages are generated from that module and from the text below, so the languages
cannot drift apart in their numbers: every figure quoted in the prose is computed at render time by
`quoted()` and reaches the text through an inline expression. `tests/test_hotspot_chapter.py` fails if a
page stops matching what this script would write.

    python scripts/build_hotspot_chapter.py            # rewrite both pages
    python scripts/build_hotspot_chapter.py --check    # exit 1 if a page is out of date

In the text, «name» stands for the figure `name` returned by `quoted()`.
"""
from pathlib import Path
import argparse
import ast
import re

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "docs" / "study" / "figuras_hotspot.py"
PAGES = {"en": ROOT / "docs" / "hotspot.qmd", "es": ROOT / "docs" / "hotspot_es.qmd"}
FIGURES = [f"H{k}" for k in range(1, 9)]
TABLES = [f"H{k}" for k in range(1, 10)]


# ---------------------------------------------------------------------------------------------- the module
def module_parts():
    """Split the module into (preamble, {name: source}) where the names are figH*, tabH* and quoted."""
    src = MODULE.read_text(encoding="utf-8")
    tree = ast.parse(src)
    functions, preamble = {}, []
    for k, node in enumerate(tree.body):
        if k == 0 and isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant):
            continue                                                    # the module docstring
        if isinstance(node, ast.If) and getattr(getattr(node.test, "left", None), "id", "") == "__name__":
            continue                                                    # the command-line entry point
        if isinstance(node, ast.FunctionDef) and (re.fullmatch(r"(fig|tab)H\d+", node.name) or node.name == "quoted"):
            functions[node.name] = ast.get_source_segment(src, node)
            continue
        preamble.append(node)
    # keep the comments and blank lines of the preamble: cut the source by line ranges instead of unparsing
    lines = src.splitlines()
    keep = []
    for node in preamble:
        start = node.lineno - 1
        while start > 0 and lines[start - 1].lstrip().startswith("#"):
            start -= 1
        keep.append("\n".join(lines[start:node.end_lineno]))
    return "\n".join(keep), functions


def figure_chunk(fig_id, source, lang):
    """A `figHn(lang)` function as a chunk: it exports both languages and shows the one of the page."""
    name = f"Figure_{fig_id}"
    patched = re.sub(rf"save\(fig, '{name}', lang\)", f"save(fig, '{name}', lang, close=False)\n    return fig", source)
    if "return fig" not in patched:
        raise SystemExit(f"{name}: could not find the save() call to patch")
    other = "es" if lang == "en" else "en"
    exported = {"en": "English plate", "es": "Spanish plate"}
    return (f"{patched}\n\n"
            f"plt.close(fig{fig_id}('{other}'))          # {exported[other]}: exported to docs/study/figures/{other}/\n"
            f"fig{fig_id}('{lang}')                     # {exported[lang]}: exported and shown here")


def inline(text):
    """«name» becomes an inline expression that reads the figure from `q`."""
    return re.sub(r"«([a-z0-9_]+)»", lambda m: "`{python} q." + m.group(1) + "`", text)


# ---------------------------------------------------------------------------------------------- the text
TITLE = {"en": ("The Ñuble–Biobío cluster: time and territory",
                "Is it the most marked area of the country, and did it rise more than the country and its surroundings? "
                "Hospital episodes 2019–2024, with the community programmes and the long hospital series"),
         "es": ("El conglomerado de Ñuble y Biobío: tiempo y territorio",
                "¿Es la zona más marcada del país y aumentó más que el país y que su entorno? "
                "Episodios hospitalarios 2019–2024, con los programas comunitarios y la serie hospitalaria larga")}

SETUP_NOTE = {
    "en": ["# Everything the figures and tables below need. This chapter is generated from docs/study/figuras_hotspot.py by",
           "# scripts/build_hotspot_chapter.py, so the code printed under each figure and table is the code that makes it;",
           "# tests/test_hotspot_chapter.py fails if the two ever drift apart. The Spanish page, hotspot_es.qmd, runs the same code."],
    "es": ["# Todo lo que necesitan las figuras y tablas de esta página. El capítulo se genera desde docs/study/figuras_hotspot.py con",
           "# scripts/build_hotspot_chapter.py, de modo que el código bajo cada figura y tabla es el que la produce;",
           "# tests/test_hotspot_chapter.py falla si ambos dejan de coincidir. La página en inglés, hotspot.qmd, ejecuta el mismo código."]}

KPIS = {
    "en": [("f\"{q.top20_nb} of 20\"", "of the highest communes of the country are in Ñuble or Biobío"),
           ("f\"{q.cluster_top15} of 12\"", "cluster communes are among the 15 highest of the country"),
           ("f\"{q.r_hotspot_2019} → {q.r_hotspot_2024}\"", "ratio of the cluster to the country, 2019 and 2024"),
           ("f\"{q.r_nuble_biobio_2019} → {q.r_nuble_biobio_2024}\"", "ratio of Ñuble and Biobío as one territory, 2019 and 2024"),
           ("f\"{q.r_hot_nuble_2019} → {q.r_hot_nuble_2024}\"", "ratio of the seven cluster communes of Ñuble, 2019 and 2024"),
           ("f\"×{q.fold_hotspot} and ×{q.fold_chile}\"", "growth of the age-standardised rate, cluster and Chile, 2019 to 2024")],
    "es": [("f\"{q.top20_nb} de 20\"", "de las comunas más altas del país están en Ñuble o Biobío"),
           ("f\"{q.cluster_top15} de 12\"", "comunas del conglomerado están entre las 15 más altas del país"),
           ("f\"{q.r_hotspot_2019} → {q.r_hotspot_2024}\"", "razón del conglomerado respecto del país, 2019 y 2024"),
           ("f\"{q.r_nuble_biobio_2019} → {q.r_nuble_biobio_2024}\"", "razón de Ñuble y Biobío como un solo territorio, 2019 y 2024"),
           ("f\"{q.r_hot_nuble_2019} → {q.r_hot_nuble_2024}\"", "razón de las siete comunas del conglomerado en Ñuble, 2019 y 2024"),
           ("f\"×{q.fold_hotspot} y ×{q.fold_chile}\"", "aumento de la tasa estandarizada por edad, conglomerado y Chile, 2019 a 2024")]}

CAPTIONS = {
    "H1": ("Figure H1. The cluster in the country: eligible hospital episodes by commune of residence, 2019–2024. (a) Smoothed standardised ratio of "
           "every commune (Chile = 1), in three strips drawn at one scale; the black outline is the cluster and the dots mark the twenty highest "
           "communes. (b) Ratio of each commune against its expected count; the curves are the limits inside which 95% (solid) and 99.8% (dotted) of "
           "communes would fall if only chance separated them from the country. (c) The twenty highest communes by smoothed ratio; the bar is the "
           "95% interval of the unsmoothed ratio and the names in bold belong to the cluster. (d) Smoothed ratio of every commune, by region from "
           "north to south. (e) Standardised ratio of each region by year. Communes with one to four episodes are hatched in (a) and absent from "
           "(b) to (d), as are communes without episodes.",
           "Figura H1. El conglomerado en el país: episodios hospitalarios elegibles según comuna de residencia, 2019–2024. (a) Razón estandarizada "
           "suavizada de cada comuna (Chile = 1), en tres franjas dibujadas a una misma escala; el contorno negro es el conglomerado y los puntos "
           "marcan las veinte comunas más altas. (b) Razón de cada comuna frente a su recuento esperado; las curvas son los límites dentro de los "
           "cuales caería el 95% (línea continua) y el 99,8% (línea punteada) de las comunas si solo el azar las separara del país. (c) Las veinte "
           "comunas más altas según la razón suavizada; la barra es el intervalo del 95% de la razón sin suavizar y los nombres en negrita "
           "pertenecen al conglomerado. (d) Razón suavizada de cada comuna, por región de norte a sur. (e) Razón estandarizada de cada región por "
           "año. Las comunas con uno a cuatro episodios aparecen rayadas en (a) y no figuran en (b) a (d), al igual que las comunas sin episodios."),
    "H2": ("Figure H2. The cluster and its territory, 2019–2024. (a) Smoothed standardised ratio per resident by commune of residence in Ñuble and "
           "Biobío (Chile = 1); the numbers identify the cluster communes of panel c. (b) The same ratio per GRD episode of residents, which holds "
           "constant how much the reporting hospitals are used. (c) Ratio of each cluster commune per resident (filled) and per GRD episode "
           "(hollow) with 95% intervals; n is the number of eligible episodes. Circles are hospitals present in the GRD file throughout 2019–2024 "
           "and triangles are hospitals that entered it in 2023–2024.",
           "Figura H2. El conglomerado y su territorio, 2019–2024. (a) Razón estandarizada suavizada por residente según comuna de residencia en "
           "Ñuble y Biobío (Chile = 1); los números identifican las comunas del conglomerado del panel c. (b) La misma razón por episodio GRD de "
           "residentes, que mantiene constante cuánto se usan los hospitales informantes. (c) Razón de cada comuna del conglomerado por residente "
           "(marcador lleno) y por episodio GRD (marcador hueco) con intervalos del 95%; n es el número de episodios elegibles. Los círculos son "
           "hospitales presentes en el archivo GRD durante todo 2019–2024 y los triángulos son hospitales que ingresaron en 2023–2024."),
    "H3": ("Figure H3. Change between 2019 and 2024 in the cluster, its surroundings and the country. (a) Age-standardised rate of eligible "
           "episodes per 100 000 residents (WHO standard population), with 95% intervals. (b) Standardised ratio to the country of the same year, "
           "with Ñuble and Biobío as one territory in black. (c) Fold change and (d) absolute change of the standardised rate between 2019 and "
           "2024; the dashed line is Chile. (e) Change of the ratio between 2019 and 2024 from Poisson models with errors clustered by commune, "
           "under five specifications. (f) The four parts of Ñuble and Biobío. The grey band marks 2020 and 2021.",
           "Figura H3. Cambio entre 2019 y 2024 en el conglomerado, su entorno y el país. (a) Tasa de episodios elegibles por 100 000 residentes "
           "estandarizada por edad (población estándar de la OMS), con intervalos del 95%. (b) Razón estandarizada respecto del país del mismo "
           "año, con Ñuble y Biobío como un solo territorio en negro. (c) Veces de cambio y (d) cambio absoluto de la tasa estandarizada entre "
           "2019 y 2024; la línea discontinua es Chile. (e) Cambio de la razón entre 2019 y 2024 según modelos de Poisson con errores agrupados "
           "por comuna, bajo cinco especificaciones. (f) Las cuatro partes de Ñuble y Biobío. La franja gris marca 2020 y 2021."),
    "H4": ("Figure H4. The answer under other definitions. (a) Standardised ratio of the cluster defined in four ways; the number of communes "
           "is in parentheses. (b) The five health services of Ñuble and Biobío and, in grey, the three of Maule and La Araucanía. (c) The 29 "
           "health services of the country, 2019–2021 against 2022–2024; the area of each circle follows its population and the services of the "
           "territory are in colour. (d) Share of the national total of eligible episodes (solid) and of residents (dashed).",
           "Figura H4. La respuesta con otras definiciones. (a) Razón estandarizada del conglomerado definido de cuatro maneras; el número de "
           "comunas va entre paréntesis. (b) Los cinco servicios de salud de Ñuble y Biobío y, en gris, los tres de Maule y La Araucanía. (c) Los "
           "29 servicios de salud del país, 2019–2021 frente a 2022–2024; el área de cada círculo sigue a su población y los servicios del "
           "territorio van en color. (d) Proporción del total nacional de episodios elegibles (línea continua) y de residentes (línea discontinua)."),
    "H5": ("Figure H5. Local concentration in space and time, Ñuble and Biobío. (a, b) Getis–Ord Gi* z score of the smoothed ratio in "
           "2019–2021 and in 2022–2024; dots mark communes with p ≤ 0.05 and diamonds those that also hold at a false discovery rate of 5%. "
           "(c) Communes by the years in which they are flagged (p ≤ 0.05). (d) Yearly Gi* z score of the communes flagged at least once, with "
           "the same marks. (e) Communes flagged each year in the four regions, by territory. (f) Moran's I of the yearly smoothed ratio over the "
           "whole country. The black outline is the published cluster.",
           "Figura H5. Concentración local en el espacio y en el tiempo, Ñuble y Biobío. (a, b) Puntaje z de Gi* de Getis–Ord de la razón "
           "suavizada en 2019–2021 y en 2022–2024; los puntos marcan comunas con p ≤ 0,05 y los rombos las que además se mantienen con una tasa "
           "de falsos descubrimientos del 5%. (c) Comunas según los años en que son señaladas (p ≤ 0,05). (d) Puntaje z de Gi* anual de las "
           "comunas señaladas al menos una vez, con las mismas marcas. (e) Comunas señaladas cada año en las cuatro regiones, por territorio. "
           "(f) I de Moran de la razón suavizada anual en todo el país. El contorno negro es el conglomerado publicado."),
    "H6": ("Figure H6. The hospitals. (a) Recording ratio of the ten hospitals of Ñuble and Biobío in the GRD file: eligible episodes over those "
           "expected from the national share by age band and sex (Chile = 1); dotted lines are hospitals that entered the file in 2023–2024. "
           "(b) Every hospital of the file, 2019 against 2024; hospitals that entered after 2019 are in the grey band. (c) Eligible episodes per "
           "100 000 episodes by quarter in six hospitals of the territory, against the hospitals outside it. (d) The ratio per resident and its "
           "three factors, whose product is the ratio. (e) Mantel–Haenszel risk ratio of carrying the code for residents of each territory "
           "against the other patients of the same hospital, year, age band and sex, with 95% intervals.",
           "Figura H6. Los hospitales. (a) Razón de registro de los diez hospitales de Ñuble y Biobío en el archivo GRD: episodios elegibles "
           "sobre los esperados según la proporción nacional por tramo de edad y sexo (Chile = 1); las líneas punteadas son hospitales que "
           "ingresaron al archivo en 2023–2024. (b) Todos los hospitales del archivo, 2019 frente a 2024; los que ingresaron después de 2019 van "
           "en la franja gris. (c) Episodios elegibles por 100 000 episodios por trimestre en seis hospitales del territorio, frente a los "
           "hospitales de fuera. (d) La razón por residente y sus tres factores, cuyo producto es la razón. (e) Razón de riesgos de "
           "Mantel–Haenszel de llevar el código para los residentes de cada territorio frente a los demás pacientes del mismo hospital, año, "
           "tramo de edad y sexo, con intervalos del 95%."),
    "H7": ("Figure H7. The same territory in the community programmes (REM, located by the reporting establishment) and in the long hospital "
           "series. Ratios to the country of the same year. (a) Entries to the mental-health programme under the autism-specific code, "
           "standardised by age and sex; hollow squares are the broader code of 2019–2020. (b) Children and adolescents under 20 in follow-up in "
           "December, per resident under 20. (c, d) People under control in December in primary care and in specialty care, per resident. "
           "(e) Screening and rehabilitation series pooled over 2023–2024, with 95% intervals. (f) Discharges with autism as principal diagnosis "
           "from every hospital of the country by residence, pooled by period, with 95% intervals. Hollow markers joined by dotted lines are "
           "2025, which is provisional.",
           "Figura H7. El mismo territorio en los programas comunitarios (REM, ubicados según el establecimiento informante) y en la serie "
           "hospitalaria larga. Razones respecto del país del mismo año. (a) Ingresos al programa de salud mental con el código específico de "
           "autismo, estandarizados por edad y sexo; los cuadrados huecos son el código amplio de 2019–2020. (b) Niños, niñas y adolescentes "
           "menores de 20 años en seguimiento en diciembre, por residente menor de 20 años. (c, d) Personas en control en diciembre en atención "
           "primaria y en especialidad, por residente. (e) Series de tamizaje y de rehabilitación agregadas sobre 2023–2024, con intervalos del "
           "95%. (f) Egresos con autismo como diagnóstico principal de todos los hospitales del país según residencia, agregados por periodo, "
           "con intervalos del 95%. Los marcadores huecos unidos por líneas punteadas son 2025, que es provisional."),
    "H8": ("Figure H8. The eligible episodes of the residents of the two parts of the cluster, of the rest of Ñuble and Biobío and of the rest "
           "of Chile. (a) Share of the episodes of 2022–2024 with each characteristic. (b) F84 code of the episode, by period. (c) Number of "
           "diagnoses coded in the episode, 2022–2024. (d) FONASA income group of the patient, 2022–2024.",
           "Figura H8. Los episodios elegibles de los residentes de las dos partes del conglomerado, del resto de Ñuble y Biobío y del resto de "
           "Chile. (a) Proporción de los episodios de 2022–2024 con cada característica. (b) Código F84 del episodio, por periodo. (c) Número de "
           "diagnósticos codificados en el episodio, 2022–2024. (d) Tramo de ingreso de FONASA del paciente, 2022–2024."),
}

# Each language is a list of blocks. A string is prose; ("fig", id) and ("tab", id) place a figure or a table.
TEXT_EN = [
"""::: {.callout-note appearance="minimal"}
Versión en español de esta página: [El conglomerado de Ñuble y Biobío: tiempo y territorio](hotspot_es.qmd).
:::

The study found one concentration of high values in the country: twelve communes of the Ñuble and Biobío regions whose residents carry an
eligible F84 code in hospital episodes more often than their ages and sex predict ([Results](results.qmd), Figure S6). This chapter is the
second part of that finding. It asks three questions:

1. **Are these the most marked communes of Chile?**
2. **Recording rose everywhere between 2019 and 2024. Did it rise more in the cluster than in the country and than in the territory around it?**
3. **Where does the excess sit in the registers:** in the residents, in the hospitals that record them, or in how much those hospitals are used?

Ñuble and Biobío are read as one territory throughout. Ñuble was a province of Biobío until September 2018, the two regions share referral
hospitals, and the long hospital series exist only for the two together.

**Nothing here is prevalence or incidence.** Every number counts hospital episodes, programme entries or follow-up stocks. A ratio above 1 says
that a territory is recorded more often than the country at the same ages and sex. It does not say that autism is more frequent there.

## What the chapter finds

- **The territory is the most marked of the country, but the twelve communes are not the twelve highest.** Among the «n_ranked» communes with
  five or more eligible episodes, the five highest are «top5», all in Ñuble or Biobío, and two of them («top5_outside_cluster») are outside the
  cluster. The two regions hold «top10_nb» of the 10 highest communes, «top20_nb» of the 20 highest and all «hh_nominal» communes of the country
  that are high and surrounded by high neighbours. The twelve communes of the cluster rank «ranks»: «cluster_top15» are among the 15 highest and
  «cluster_below60» are below the 60th place. A cluster of this kind marks communes that are high *and have high neighbours*, which is not the
  same as being the highest.
- **The cluster did not rise faster than the country.** Its ratio to the country went from «r_hotspot_2019» in 2019 to «r_hotspot_2024» in 2024,
  a change of «m_hot» that is compatible with no difference (p = «m_hot_p»). The rate multiplied by «fold_hotspot» in the cluster and by
  «fold_chile» in Chile.
- **Ñuble and Biobío as one territory rose more slowly than the country.** The ratio fell from «r_nuble_biobio_2019» to «r_nuble_biobio_2024»,
  and the share of the country's eligible episodes recorded for its residents fell from «share_nuble_biobio_2019»% to «share_nuble_biobio_2024»%,
  with «people_nuble_biobio_2024»% of the residents. The excess is narrowing, not widening.
- **Inside the cluster the two parts differ.** The seven communes of Ñuble rose faster than the country: «r_hot_nuble_2019» in 2019,
  «r_hot_nuble_2021» in 2021 and «r_hot_nuble_2024» in 2024. The fitted trend gives a change of «m7_hot_nuble», smaller than the first and
  the last year suggest because the series rose and then fell. The five communes of Greater Concepción moved with the country:
  «r_hot_conce_2019» in 2019 and «r_hot_conce_2024» in 2024, a change of «m7_hot_conce».
- **The excess is older than the window.** In 2019 the territory already stood at «r_nuble_biobio_2019» in hospital episodes and, in the
  community programmes of 2019–2020, at «a05_old_nuble_biobio» in entries under the broader code that preceded the autism-specific one.
- **In the registers the excess sits in the hospitals and in their use, not in how residents are recorded inside a hospital.** In 2024 the
  residents of the territory used the reporting hospitals «use_nuble_biobio_2024» times as much as the country at the same ages, those
  hospitals recorded the code «level_nuble_biobio_2024» times as often as the country, and within the same hospital residents were recorded
  like everyone else («within_nuble_biobio_2024»).
- **It is not only a hospital phenomenon.** The community programmes located in the territory record «a05_nuble_biobio» times the national
  level of entries under the autism-specific code and «p6p_nuble_biobio» times the national level of people under control in primary care.

None of this identifies a cause. [What the records can and cannot say](#causes) sets out which explanations the tables fit and what would have
to be checked in the field.

## How the comparison is made {#design}

**Territories.** The cluster is the twelve communes that the local analysis of the study singled out (High–High, with a false discovery rate
of 5%). It is split by region into the *cluster in Ñuble*, seven communes around San Carlos, and the *cluster in Greater Concepción*, five
communes. The rest of both regions, the two neighbouring regions (Maule and La Araucanía) and the rest of Chile complete the country, so every
commune belongs to exactly one territory. Regions and health services, which nobody chose by looking at the outcome, serve as a second set of
units.
""",
("tab", "H1"),
"""**The ratio.** For each year, the national rates of that year by sex and five-year age group are applied to the residents of each commune.
The result is the number of episodes the commune would have if it were recorded like the country: its expected count. The standardised ratio is
the observed count over the expected count. By construction it is 1 for Chile in every year, so **a flat ratio means that a territory rose
exactly as the country did, and a rising ratio means that it rose faster**. This is what allows a territory to be compared with the country
while both multiply almost fourfold.

**Three denominators.** Residents (INE projections) are the main one. FONASA beneficiaries show whether insurance coverage explains the
differences, and all GRD episodes of residents show whether the use of the reporting hospitals does.

**Change over time.** Poisson models with the expected count as offset, one level and one trend per territory, and errors clustered by commune
give the change of each ratio between 2019 and 2024 and the difference between territories. The change is that of the trend fitted to the
six years, in which each year weighs according to its number of episodes. It is not the quotient of the last yearly ratio and the first, and
the two differ when a series does not move in a straight line. A change of 1 means that the ratio did not move, and the figures in
parentheses are 95% confidence intervals.

**Where the concentration is.** Global Moran's I, the local Moran statistic and Getis–Ord Gi* are computed on the smoothed ratio for each
year, for each half of the window and for the whole window, with the neighbours (queen contiguity), the permutations (999) and the seed of
the study.

**Small numbers.** As on the rest of the site, no table pairs a commune with a count of one to four episodes, and none lets such a count be
recovered by subtraction. Commune counts by year are not published. Commune counts by half of the window are blanked in both halves when
either is small («blanked» of the «period_rows» rows of the commune table are blank). Territories, health services, regions and hospitals
carry complete counts.

::: {.callout-warning}
## The cluster was chosen by looking at the outcome

The twelve communes were selected because their ratio over 2019–2024 was high. Following that same ratio over the same years is partly
circular: a group picked for being high in a period looks high in it, and its trend is pulled by the years that made it stand out. The
cluster is therefore read next to units that were not chosen that way, regions and health services, and next to clusters redefined on each
half of the window ([Figure H4](#plate-h4)).
:::

## Are these the most marked communes of the country? {#national}

The answer has two parts, and they point in different directions.

**As a territory, yes.** «top5» are the five highest communes of the country and all five are in Ñuble or Biobío. The two regions hold
«top10_nb» of the 10 highest communes, «top20_nb» of the 20 highest and «above15_nb» of the «above15» whose ratio exceeds 1.5 even at the lower
limit of its interval. All «hh_nominal» communes of Chile that are high and have high neighbours are in these two regions (local Moran
statistic, p ≤ 0.05), and so are the «hh_bh» that keep that mark once the «n_graph» simultaneous tests are taken into account. No other part
of the country shows a concentration of this kind: the other communes of the list of twenty («top20_elsewhere») stand alone among ordinary
neighbours.

**As a list of twelve communes, no.** The communes of the cluster rank «ranks» of «n_ranked». Of them, «cluster_top15» are among the 15
highest and another «cluster_below60» are below the 60th place, with ratios close to 1: these belong to the cluster because of their
neighbours, not because of their own level. In the other direction, Chillán (2nd) and Hualpén (5th) are among the highest communes of Chile and are not
part of the cluster, because the average of their neighbours is lower.

**Among regions, Ñuble and Biobío lead by a margin that is shrinking.** In 2019 the three highest regions were «regions_2019». In 2024 they
were «regions_2024». Magallanes went from «magallanes_2019» to «magallanes_2024» in the same years, so a high regional ratio is not a
permanent trait.

### Figure H1 {#plate-h1}
""",
("fig", "H1"),
("tab", "H2"),
("tab", "H3"),
"""## The cluster and its territory {#territory}

The two parts of the cluster are very different in size. The part in Ñuble has «pop_hot_nuble» residents in seven communes; the part in
Greater Concepción has «pop_hot_conce» in five. Read commune by commune, «cluster_sig» of the twelve have a ratio whose interval excludes 1.
The other «cluster_not_sig_n» («cluster_not_sig») have too few episodes for their own ratio to be distinguished from that of the country, and
they owe their place in the cluster to their neighbours.

Per GRD episode of residents the map is paler than per resident. Part of the excess per resident is therefore a higher use of the reporting
hospitals, and part of it remains when that use is held constant.

### Figure H2 {#plate-h2}
""",
("fig", "H2"),
"""## Did it rise more than the country and than its surroundings? {#time}

Recording of the code in hospital episodes multiplied almost fourfold in Chile between 2019 and 2024: from «rate_chile_2019» to
«rate_chile_2024» eligible episodes per 100 000 residents, age-standardised («n_chile_2019» and «n_chile_2024» episodes). The question is
whether the cluster rose more than that.

**In absolute terms it did, because it started higher.** The cluster went from «rate_hotspot_2019» to «rate_hotspot_2024» per 100 000, a gain
of «gain_hotspot» against «gain_chile» in the country.

**In relative terms it did not.** The rate multiplied by «fold_hotspot» in the cluster and by «fold_chile» in Chile. The ratio to the country
went from «r_hotspot_2019» to «r_hotspot_2024» and the model puts the change at «m_hot» (p = «m_hot_p»). The answer holds per FONASA
beneficiary, in the 65 hospitals present in every year and when persons are counted instead of episodes. Per GRD episode of residents the
cluster did not change: «m_hot_episode».

**Against its surroundings, it depends on which.** The rest of Ñuble and Biobío fell relative to the country, from «r_rest_nuble_biobio_2019»
to «r_rest_nuble_biobio_2024», so the cluster gained on it: «m_hot_vs_rest». Maule and La Araucanía rose faster than the country, from
«r_neighbours_2019» to «r_neighbours_2024», and against them the cluster lost ground, with an interval that includes no difference:
«m_hot_vs_neighbours». Against the rest of Chile the cluster did not differ: «m_hot_vs_chile».

**Ñuble and Biobío as one territory moved towards the country.** The ratio fell from «r_nuble_biobio_2019» to «r_nuble_biobio_2024», a change of
«m_nb». The fall is clearer per GRD episode, «m_nb_episode», and in the stable hospitals, «m_nb_fixed».

**Inside the cluster.** The part in Ñuble started below the country («r_hot_nuble_2019» in 2019, with «n_hot_nuble_2019» episodes), passed it
in 2020, reached «r_hot_nuble_2021» in 2021 and has declined since, to «r_hot_nuble_2024». Its last yearly ratio is «fold_ratio_hot_nuble»
times the first, but the first rests on few episodes and the series is not a straight line: the trend fitted to the six years gives a change
of «m7_hot_nuble», and the second half of the window against the first gives «m7_late_hot_nuble». The three readings agree that it rose faster
than the country. The part in Greater Concepción stayed between «r_hot_conce_min» and «r_hot_conce_max», a change of «m7_hot_conce». The stability of the cluster as a whole is
the sum of a rise in Ñuble and a flat line in Greater Concepción, which has about «pop_ratio» times as many residents.

### Figure H3 {#plate-h3}
""",
("fig", "H3"),
("tab", "H4"),
("tab", "H5"),
"""## Does the answer depend on how the cluster is drawn? {#definition}

A group chosen for being high over 2019–2024 can only be followed fairly if the choice is varied. Three alternatives were followed: the
«k_alt_nominal» communes of the two regions that are High–High at p ≤ 0.05 without the multiplicity threshold, the «k_alt_early» that are so
with 2019–2021 alone and the «k_alt_late» that are so with 2022–2024 alone.

The cluster defined on the early years falls afterwards, from «r_alt_early_2019» to «r_alt_early_2024». The one defined on the late years is
flat, «r_alt_late_2019» and «r_alt_late_2024». The published one, defined on the whole window, rises slightly. This is the pattern that
selection on the outcome produces: each definition looks best in the years that defined it. Under none of the four does the cluster pull
away from the country.

Health services were not chosen by anyone looking at these data. Among the five of the territory, Ñuble went from «hs_nuble_2019» to
«hs_nuble_2024», with a peak of «hs_nuble_max» in «hs_nuble_peak»; Talcahuano rose from «hs_talcahuano_2019» to «hs_talcahuano_2024»;
Concepción stayed close to «hs_concepcion_2019»; Biobío, the service of Los Ángeles, fell from «hs_biobio_2019» to «hs_biobio_2024»; and
Arauco fell from «hs_arauco_2019» to «hs_arauco_2024». The territory does not move as a block: the excess grows on the coast north of
Concepción and recedes in the interior and the south of Biobío.

As a share of the country, the two regions had «share_nuble_biobio_2019»% of the eligible episodes in 2019 and «share_nuble_biobio_2024»% in
2024, with «people_nuble_biobio_2019»% and «people_nuble_biobio_2024»% of the residents. The cluster had «share_hotspot_2019»% and
«share_hotspot_2024»% of the episodes with «people_hotspot_2024»% of the residents.

### Figure H4 {#plate-h4}
""",
("fig", "H4"),
"""## When and where the concentration appears {#space-time}

The concentration did not have the same shape from the start. Moran's I, which measures how much neighbouring communes resemble each other
over the whole country, went from «moran_2019» in 2019 to «moran_2020» in 2020 and «moran_2024» in 2024. The number of communes
that pass the multiplicity threshold is «hh_early» with 2019–2021 alone and «hh_late» with 2022–2024 alone.

Of the «n_nb_communes» communes of the two regions, «traj_persistent» are flagged as a local concentration (Gi*, p ≤ 0.05) in both halves of
the window, «traj_emerging» only from 2021 on, «traj_receding» only in the first years, «traj_sporadic» in isolated years and «traj_never» in
none. The twelve communes of the cluster are all in the first two groups, and «emerging_cluster» joined from 2021 on. The communes that were
flagged at the start and no longer are, most of them in the interior of Biobío around Los Ángeles, are «receding_names».

A concentration that changes place within six years is what one would expect if it followed services and recording more than a fixed trait of
the residents. The records cannot settle that, but they do rule out a stable map.

### Figure H5 {#plate-h5}
""",
("fig", "H5"),
"""## Where the episodes are recorded {#hospitals}

A hospital episode is counted where the patient lives but written where the patient is treated. The public GRD file had «n_hospitals»
hospitals in 2024, ten of them in Ñuble and Biobío. In 2022–2024, «flow_nuble_two»% of the eligible episodes of the residents of the cluster in
Ñuble came from two hospitals (San Carlos and Chillán) and «flow_conce_two»% of those of the cluster in Greater Concepción from another two
(Guillermo Grant Benavente and Las Higueras). What those hospitals record largely decides what the communes show.

**The hospitals of the territory record the code more often than the country, age and sex held constant.** The national level went from
«nat_rate_2019» to «nat_rate_2024» eligible episodes per 100 000 episodes. In 2024, «top15_hospitals_nb» of the 15 hospitals with the highest
recording ratio were in Ñuble or Biobío. Chillán stood at «h_chillan_2019» in 2019 and «h_chillan_2024» in 2024, San Carlos went from
«h_sancarlos_2019» to «h_sancarlos_2024» and Las Higueras from «h_higueras_2019» to «h_higueras_2024», while Guillermo Grant Benavente fell
from «h_grant_2019» to «h_grant_2024» and Los Ángeles from «h_losangeles_2019» to «h_losangeles_2024».

**The changes are steps in particular hospitals, not a smooth regional rise** (panel c). The rate of Chillán about doubles between 2020 and
2021 and stays above that of the hospitals outside the territory. San Carlos is at or below them until early 2023, well above them from
mid-2023 to mid-2024 and back at their level in the second half of 2024. Los Ángeles is the highest of the territory in 2019 and is at or
below the hospitals outside the territory from the second quarter of 2021. Coronel moves above them in the second half of 2024.

**The file itself grew.** «n_new_hospitals» hospitals entered the public file after 2019, «n_new_hospitals_nb» of them on the coast of Biobío:
Lota and Tomé in 2023 and Penco–Lirquén in 2024. Penco–Lirquén entered with the highest recording ratio of the country («h_penco_2024»).
Episodes of residents treated there were not visible before, which raises the late ratio per resident of the communes those hospitals serve
without any change in their residents.

**The ratio per resident splits exactly into three factors:** how much the residents use the reporting hospitals, how often the hospitals they
use record the code, and how the residents are recorded within those hospitals compared with the other patients of the same hospital, age and
sex. For Ñuble and Biobío the three factors were «use_nuble_biobio_2019», «level_nuble_biobio_2019» and «within_nuble_biobio_2019» in 2019, and
«use_nuble_biobio_2024», «level_nuble_biobio_2024» and «within_nuble_biobio_2024» in 2024. The level of the hospitals carries most of the excess
and is the factor that fell; the use of the network rose; the third factor is 1. For the cluster in Ñuble the three factors in 2024 were
«use_hot_nuble_2024», «level_hot_nuble_2024» and «within_hot_nuble_2024».

**Within the same hospital, the residents of the cluster are recorded about as often as everyone else.** Compared with the other patients of
the same hospital, year, age band and sex, the risk ratio is «mh_hotspot» for the cluster, «mh_hot_nuble» for its part in Ñuble and
«mh_hot_conce» for its part in Greater Concepción. The large differences are between hospitals, not between the residents of different
communes inside one hospital.

The level of a hospital cannot tell recording practice from the patients it treats. A hospital can record the code more often because it
writes more secondary diagnoses, because it runs services that children with autism use, or because more of the children of the population
it serves have a diagnosis. The registers do not separate these.

### Figure H6 {#plate-h6}
""",
("fig", "H6"),
("tab", "H6"),
("tab", "H7"),
"""## The same territory in the community programmes and in the long hospital series {#community}

If the excess were only a matter of how hospitals code, the community programmes of the same territory, which report through a different
system (REM), would look like the country. They do not. These series are located by the establishment that reports, not by the residence of
the person.

- **Entries to the mental-health programme** under the autism-specific code, 2021–2024: «a05_nuble_biobio» times the national level in Ñuble
  and Biobío and «a05_hot_nuble» in the cluster in Ñuble. Under the broader code of 2019–2020 the territory was already at
  «a05_old_nuble_biobio».
- **People under control in December.** In primary care, «p6p_nuble_biobio» in the territory and «p6p_hot_nuble» in the cluster in Ñuble. In
  specialty care, «p6s_nuble_biobio» in the territory and «p6s_hot_conce» in the cluster in Greater Concepción.
- **Children and adolescents in follow-up in December:** «p2_nuble_biobio» in the territory and «p2_hot_nuble» in the cluster in Ñuble.
- **M-CHAT-R/F screenings per child under five, 2023–2024:** «mchat_hot_nuble» in the cluster in Ñuble and «mchat_hot_conce» in the cluster
  in Greater Concepción.
- **Rehabilitation entries with an autism condition reported by hospitals, 2023–2024:** the establishments of the cluster in Ñuble report
  «a28h_n» of the «a28h_total» entries of the country («a28h_share»%), a ratio of «a28h_hot_nuble». A figure of this size reflects how one
  establishment fills in that form more than how many people it treats.

The community series place the same territory above the country and repeat its internal contrast: Ñuble is high in primary care and in
screening, Greater Concepción in specialty care. In Ñuble the community excess is falling, as in its hospitals. The year 2025 is
provisional: several establishments had not completed it in the file that was read, most of them in La Araucanía.

The long hospital series shows when the hospital excess appeared. It counts discharges with autism as principal diagnosis from every hospital
of the country, public and private, by residence. Ñuble and Biobío were below the country in 2002–2006 («deis_2002», with «deis_n_2002»
discharges), still below in 2016–2018 («deis_2016») and above it in 2019–2021 («deis_2019») and 2022–2024 («deis_2022»). In this narrower
measure the territory crossed the national level only at the end of the last decade.

### Figure H7 {#plate-h7}
""",
("fig", "H7"),
("tab", "H8"),
"""## What the episodes look like {#profile}

If the episodes of the cluster were of a different kind, their make-up would show it. For the most part it does not. In 2022–2024,
«secondary_hotspot»% of the eligible episodes of the residents of the cluster carry the code only as a secondary diagnosis, against
«secondary_rest_chile»% in the rest of Chile: in both, the episode is for something else and autism is noted alongside. Sex, type of
admission and the chapters of the principal diagnosis are close to those of the rest of the country.

Three differences stand out. The code is more often F84.0 and less often unspecified: «f840_hotspot»% against «f840_rest_chile»% for F84.0 and
«f849_hotspot»% against «f849_rest_chile»% for F84.9. Fewer episodes are of children under five: «under5_hotspot»% against
«under5_rest_chile»%. And dental caries is the principal diagnosis of «k02_hot_nuble»% of the episodes of the cluster in Ñuble and
«k02_hot_conce»% of those of Greater Concepción, against «k02_rest_chile»% in the rest of Chile; paediatric dentistry is the discharging
specialty of «dent_hot_nuble»% of the episodes of the cluster in Ñuble and of «dent_rest_chile»% in the rest of Chile. Dental treatment in hospital for children who already have the
diagnosis is one concrete route by which a known diagnosis reaches a hospital record.

The episodes of the cluster in Ñuble carry fewer diagnoses each, «depth_hot_nuble» on average against «depth_rest_chile» in the rest of
Chile, so the higher recording there is not a by-product of longer lists of diagnoses. And «fonasa_a_hot_nuble»% of them belong to FONASA
group A, the lowest income group, against «fonasa_a_rest_chile»% in the rest of Chile.

### Figure H8 {#plate-h8}
""",
("fig", "H8"),
"""## What the records can and cannot say about the cause {#causes}

The tables describe where and when the code is recorded. They do not contain the reason. What they allow is to say which explanations fit
them and which do not.

**What fits the records**

1. *More children with a diagnosis on file who reach hospital with it.* The community programmes of the territory hold more people under
   control and record more entries than the country, most of all in the primary care of Ñuble, and almost all hospital episodes carry the
   code as a secondary diagnosis. Where more children have a recorded diagnosis, the code appears more often in any hospital contact.
2. *Recording practice in particular hospitals.* The excess sits at the level of the hospital, it changes in steps that belong to one
   hospital and one date, and within a hospital the residents are recorded like the other patients.
3. *More use of the public hospitals that report.* The residents of the territory have more episodes in the reporting network than the
   country at the same ages, and the difference grew.
4. *A file that grew.* Three hospitals of the coast of Biobío entered the file in 2023 and 2024.

**What does not fit**

- *A cluster that pulls away from the country.* The cluster rose as the country did, and the two regions together rose less.
- *A recent emergence.* In 2019 the territory was already high in hospital episodes and in the community programmes.
- *One cause for the whole territory.* The cluster in Ñuble rose and has declined since 2021, Greater Concepción stayed flat and the
  interior of Biobío fell.

**What the records cannot say**

Whether autism is more frequent among the residents of these communes. Nothing here counts people with autism, and a difference in recording
of this size can arise entirely from services. The records neither support nor rule out a difference in frequency.

Law 21.545, of March 2023, applies to the whole country. It is context for the national rise and cannot by itself produce a difference
between territories.

**Questions for the field that the tables point to**

- In Chillán around the first quarter of 2021 and in San Carlos around the second quarter of 2023: what changed in coding staff, coding
  rules or services?
- In San Carlos: which programme produces the rehabilitation entries reported in REM, and since when?
- In the primary care of Ñuble: when did the follow-up of children with autism and the M-CHAT-R/F screening expand, and under which
  programme?
- In Los Ángeles: what explains the fall from 2021?
- On the dental route: are children with autism referred to hospital dentistry more often in this territory?
- In education: do the school integration records, which count another service with another registrar, show the same territory?

## Limitations

- **Selection on the outcome.** The cluster was chosen for its ratio over the same years in which it is followed.
- **Small numbers.** The cluster in Ñuble had «n_hot_nuble_2019» eligible episodes in 2019. Yearly ratios of small territories are unstable and
  their intervals are wide.
- **Episodes, not persons.** A person can have several episodes, and identifiers cannot be followed across 2020 and 2021. Persons within each
  year are used as a check.
- **Coverage of the hospital file.** It holds the public hospitals that report. Private care is absent and the set of hospitals changed.
- **Residence** is the commune written at discharge.
- **Community series** are located by establishment, not by residence, and 2025 is provisional.
- **The long series** counts principal diagnoses only, and the commune is masked for part of the discharges of 2023 and 2024.
- **Yearly local statistics** rest on few events per commune. Flags at p ≤ 0.05 without the multiplicity threshold are descriptive: some are
  expected by chance.
- **Ecological reading.** Nothing here applies to individuals.

## Data, code and checks {#reproducibility}

The chapter is drawn from aggregated tables that ship with the repository, so it can be rebuilt from a clone without the microdata.

| Step | What it does | Needs the data disk |
|---|---|---|
| `study/pipeline/18_hotspot_extract.py` | Reads the GRD and DEIS files and the establishment catalogue and writes complete aggregates to `study/outputs/tidy/`, which git ignores | yes |
| `study/pipeline/19_hotspot_analysis.py` | Standardises, fits the models, computes the spatial statistics and writes the public tables of `docs/study/data/hotspot/` with the small-number rule applied | no |
| `docs/study/figuras_hotspot.py` | Draws the eight figures in English and Spanish and builds the tables from the public tables | no |
| `scripts/build_hotspot_chapter.py` | Writes this page and its Spanish version with that code inlined | no |

```sh
python study/pipeline/18_hotspot_extract.py      # only when the sources change
python study/pipeline/19_hotspot_analysis.py     # public tables and checks
python scripts/build_hotspot_chapter.py          # both pages
python -m pytest tests/test_hotspot_chapter.py   # the pages match the module, and the small-number rule holds
```

The figures are exported at 175 mm to `docs/study/figures/en/` and `docs/study/figures/es/` as PNG (300 dpi), SVG and PDF, and each one is
checked for text outside the canvas and for overlaps (`docs/study/qa/figuras_hotspot_qa.json` when the module is run on its own). The data
dictionary of the public tables is `docs/study/data/hotspot/README.md`. The analysis module checks its own output against the published
figures of the study, and «controls_ok» of its «n_controls» checks hold.
""",
("tab", "H9"),
]

TEXT_ES = [
"""::: {.callout-note appearance="minimal"}
English version of this page: [The Ñuble–Biobío cluster: time and territory](hotspot.qmd).
:::

El estudio encontró una sola concentración de valores altos en el país: doce comunas de las regiones de Ñuble y Biobío cuyos residentes
llevan un código F84 elegible en episodios hospitalarios con más frecuencia de la que predicen sus edades y su sexo
([Resultados](results.qmd), Figura S6). Este capítulo es la segunda parte de ese hallazgo y plantea tres preguntas:

1. **¿Son estas las comunas más marcadas de Chile?**
2. **El registro aumentó en todas partes entre 2019 y 2024. ¿Aumentó más en el conglomerado que en el país y que en el territorio que lo rodea?**
3. **¿Dónde se ubica el exceso en los registros:** en los residentes, en los hospitales que los registran o en cuánto se usan esos hospitales?

Ñuble y Biobío se leen en todo el capítulo como un solo territorio. Ñuble fue una provincia de Biobío hasta septiembre de 2018, ambas
regiones comparten hospitales de derivación y la serie hospitalaria larga solo existe para las dos juntas.

**Nada de lo que aquí se muestra es prevalencia ni incidencia.** Cada cifra cuenta episodios hospitalarios, ingresos a programas o personas
en seguimiento. Una razón mayor que 1 indica que un territorio se registra con más frecuencia que el país a iguales edades y sexo. No indica
que el autismo sea más frecuente allí.

## Qué encuentra el capítulo

- **El territorio es el más marcado del país, pero las doce comunas no son las doce más altas.** Entre las «n_ranked» comunas con cinco o más
  episodios elegibles, las cinco más altas son «top5», todas en Ñuble o Biobío, y dos de ellas («top5_outside_cluster») están fuera del
  conglomerado. Las dos regiones reúnen «top10_nb» de las 10 comunas más altas, «top20_nb» de las 20 más altas y las «hh_nominal» comunas del
  país que son altas y están rodeadas de vecinas altas. Las doce comunas del conglomerado ocupan los lugares «ranks»: «cluster_top15» están
  entre las 15 más altas y «cluster_below60» están por debajo del lugar 60. Un conglomerado de este tipo marca comunas altas *que además
  tienen vecinas altas*, lo que no equivale a ser las más altas.
- **El conglomerado no aumentó más rápido que el país.** Su razón respecto del país pasó de «r_hotspot_2019» en 2019 a «r_hotspot_2024» en
  2024, un cambio de «m_hot» que es compatible con la ausencia de diferencia (p = «m_hot_p»). La tasa se multiplicó por «fold_hotspot» en el
  conglomerado y por «fold_chile» en Chile.
- **Ñuble y Biobío como un solo territorio aumentaron más lento que el país.** La razón bajó de «r_nuble_biobio_2019» a
  «r_nuble_biobio_2024», y la proporción de los episodios elegibles del país que corresponde a sus residentes bajó de
  «share_nuble_biobio_2019»% a «share_nuble_biobio_2024»%, con «people_nuble_biobio_2024»% de los residentes. El exceso se estrecha, no se amplía.
- **Dentro del conglomerado las dos partes difieren.** Las siete comunas de Ñuble aumentaron más rápido que el país: «r_hot_nuble_2019» en
  2019, «r_hot_nuble_2021» en 2021 y «r_hot_nuble_2024» en 2024. La tendencia ajustada da un cambio de «m7_hot_nuble», menor que el que
  sugieren el primer y el último año porque la serie subió y luego bajó. Las cinco comunas del Gran Concepción se movieron con el país:
  «r_hot_conce_2019» en 2019 y «r_hot_conce_2024» en 2024, un cambio de «m7_hot_conce».
- **El exceso es anterior a la ventana.** En 2019 el territorio ya estaba en «r_nuble_biobio_2019» en episodios hospitalarios y, en los
  programas comunitarios de 2019–2020, en «a05_old_nuble_biobio» en ingresos con el código amplio que precedió al código específico de autismo.
- **En los registros, el exceso está en los hospitales y en su uso, no en cómo se registra a los residentes dentro de un hospital.** En 2024
  los residentes del territorio usaron los hospitales informantes «use_nuble_biobio_2024» veces lo que el país a iguales edades, esos
  hospitales registraron el código «level_nuble_biobio_2024» veces lo que el país y, dentro de un mismo hospital, los residentes se
  registraron como los demás pacientes («within_nuble_biobio_2024»).
- **No es solo un fenómeno hospitalario.** Los programas comunitarios ubicados en el territorio registran «a05_nuble_biobio» veces el nivel
  nacional de ingresos con el código específico de autismo y «p6p_nuble_biobio» veces el nivel nacional de personas en control en atención
  primaria.

Nada de esto identifica una causa. La sección [Qué pueden y qué no pueden decir los registros](#causes) expone con qué explicaciones son
compatibles las tablas y qué habría que verificar en terreno.

## Cómo se hace la comparación {#design}

**Territorios.** El conglomerado son las doce comunas que distinguió el análisis local del estudio (Alto–Alto, con una tasa de falsos
descubrimientos del 5%). Se divide por región en el *conglomerado en Ñuble*, siete comunas en torno a San Carlos, y el *conglomerado en el
Gran Concepción*, cinco comunas. El resto de ambas regiones, las dos regiones vecinas (Maule y La Araucanía) y el resto de Chile completan el
país, de modo que cada comuna pertenece a un solo territorio. Las regiones y los servicios de salud, que nadie eligió mirando el resultado,
sirven como un segundo conjunto de unidades.
""",
("tab", "H1"),
"""**La razón.** Para cada año, las tasas nacionales de ese año por sexo y grupo quinquenal de edad se aplican a los residentes de cada comuna.
El resultado es el número de episodios que tendría la comuna si se registrara como el país: su recuento esperado. La razón estandarizada es el
recuento observado sobre el esperado. Por construcción vale 1 para Chile en todos los años, de modo que **una razón plana significa que un
territorio aumentó exactamente como el país y una razón creciente significa que aumentó más rápido**. Esto permite comparar un territorio con
el país mientras ambos se multiplican casi por cuatro.

**Tres denominadores.** Los residentes (proyecciones del INE) son el principal. Los beneficiarios de FONASA muestran si la cobertura del
seguro explica las diferencias, y todos los episodios GRD de los residentes muestran si las explica el uso de los hospitales informantes.

**Cambio en el tiempo.** Modelos de Poisson con el recuento esperado como compensación, un nivel y una tendencia por territorio y errores
agrupados por comuna entregan el cambio de cada razón entre 2019 y 2024 y la diferencia entre territorios. El cambio es el de la tendencia
ajustada a los seis años, en la que cada año pesa según su número de episodios. No es el cociente entre la razón del último año y la del
primero, y ambos difieren cuando una serie no se mueve en línea recta. Un cambio de 1 significa que la razón no se movió, y las cifras
entre paréntesis son intervalos de confianza del 95%.

**Dónde está la concentración.** La I de Moran global, el estadístico local de Moran y Gi* de Getis–Ord se calculan sobre la razón suavizada
para cada año, para cada mitad de la ventana y para la ventana completa, con las vecindades (contigüidad reina), las permutaciones (999) y la
semilla del estudio.

**Números pequeños.** Como en el resto del sitio, ninguna tabla une una comuna con un recuento de uno a cuatro episodios, y ninguna permite
recuperar ese recuento por diferencia. No se publican recuentos comunales por año. Los recuentos comunales por mitad de la ventana quedan en
blanco en ambas mitades cuando alguna es pequeña («blanked» de las «period_rows» filas de la tabla comunal están en blanco). Los
territorios, los servicios de salud, las regiones y los hospitales llevan recuentos completos.

::: {.callout-warning}
## El conglomerado se eligió mirando el resultado

Las doce comunas se seleccionaron porque su razón de 2019–2024 era alta. Seguir esa misma razón en esos mismos años es en parte circular: un
grupo elegido por ser alto en un periodo se ve alto en él, y su tendencia queda arrastrada por los años que lo hicieron destacar. Por eso el
conglomerado se lee junto a unidades que no se eligieron de ese modo, las regiones y los servicios de salud, y junto a conglomerados
redefinidos con cada mitad de la ventana ([Figura H4](#plate-h4)).
:::

## ¿Son estas las comunas más marcadas del país? {#national}

La respuesta tiene dos partes que apuntan en direcciones distintas.

**Como territorio, sí.** «top5» son las cinco comunas más altas del país y las cinco están en Ñuble o Biobío. Las dos regiones reúnen
«top10_nb» de las 10 comunas más altas, «top20_nb» de las 20 más altas y «above15_nb» de las «above15» cuya razón supera 1,5 incluso en el
límite inferior de su intervalo. Las «hh_nominal» comunas de Chile que son altas y tienen vecinas altas están en estas dos regiones
(estadístico local de Moran, p ≤ 0,05), y también las «hh_bh» que conservan esa marca cuando se consideran las «n_graph» pruebas simultáneas.
Ninguna otra parte del país muestra una concentración de este tipo: las demás comunas de la lista de veinte («top20_elsewhere») son casos
aislados entre vecinas corrientes.

**Como lista de doce comunas, no.** Las comunas del conglomerado ocupan los lugares «ranks» entre «n_ranked». De ellas, «cluster_top15»
están entre las 15 más altas y otras «cluster_below60» están por debajo del lugar 60, con razones cercanas a 1: estas pertenecen al
conglomerado por sus vecinas y no por su propio nivel. En sentido contrario, Chillán (2.º lugar) y Hualpén (5.º lugar) están entre las comunas más altas de Chile
y no forman parte del conglomerado, porque el promedio de sus vecinas es más bajo.

**Entre las regiones, Ñuble y Biobío van a la cabeza por un margen que se reduce.** En 2019 las tres regiones más altas fueron
«regions_2019». En 2024 fueron «regions_2024». Magallanes pasó de «magallanes_2019» a «magallanes_2024» en los mismos años, de modo que una
razón regional alta no es un rasgo permanente.

### Figura H1 {#plate-h1}
""",
("fig", "H1"),
("tab", "H2"),
("tab", "H3"),
"""## El conglomerado y su territorio {#territory}

Las dos partes del conglomerado son de tamaño muy distinto. La parte de Ñuble tiene «pop_hot_nuble» residentes en siete comunas; la del Gran
Concepción tiene «pop_hot_conce» en cinco. Comuna por comuna, «cluster_sig» de las doce tienen una razón cuyo intervalo excluye 1. Las otras
«cluster_not_sig_n» («cluster_not_sig») tienen muy pocos episodios para que su propia razón se distinga de la del país, y deben su lugar en el
conglomerado a sus vecinas.

Por episodio GRD de residentes el mapa es más pálido que por residente. Una parte del exceso por residente es, por tanto, un mayor uso de los
hospitales informantes, y otra parte persiste cuando ese uso se mantiene constante.

### Figura H2 {#plate-h2}
""",
("fig", "H2"),
"""## ¿Aumentó más que el país y que su entorno? {#time}

El registro del código en episodios hospitalarios se multiplicó casi por cuatro en Chile entre 2019 y 2024: de «rate_chile_2019» a
«rate_chile_2024» episodios elegibles por 100 000 residentes, tasa estandarizada por edad («n_chile_2019» y «n_chile_2024» episodios). La
pregunta es si el conglomerado aumentó más que eso.

**En términos absolutos sí, porque partió de más arriba.** El conglomerado pasó de «rate_hotspot_2019» a «rate_hotspot_2024» por 100 000, un
aumento de «gain_hotspot» frente a «gain_chile» en el país.

**En términos relativos no.** La tasa se multiplicó por «fold_hotspot» en el conglomerado y por «fold_chile» en Chile. La razón respecto del
país pasó de «r_hotspot_2019» a «r_hotspot_2024» y el modelo sitúa el cambio en «m_hot» (p = «m_hot_p»). La respuesta se mantiene por
beneficiario de FONASA, en los 65 hospitales presentes todos los años y cuando se cuentan personas en lugar de episodios. Por episodio GRD de
residentes el conglomerado no cambió: «m_hot_episode».

**Frente a su entorno, depende de cuál.** El resto de Ñuble y Biobío bajó respecto del país, de «r_rest_nuble_biobio_2019» a
«r_rest_nuble_biobio_2024», de modo que el conglomerado ganó terreno frente a él: «m_hot_vs_rest». Maule y La Araucanía aumentaron más
rápido que el país, de «r_neighbours_2019» a «r_neighbours_2024», y frente a ellas el conglomerado perdió terreno, con un intervalo que
incluye la ausencia de diferencia: «m_hot_vs_neighbours». Frente al resto de Chile el conglomerado no difirió: «m_hot_vs_chile».

**Ñuble y Biobío como un solo territorio se acercaron al país.** La razón bajó de «r_nuble_biobio_2019» a «r_nuble_biobio_2024», un cambio de
«m_nb». La baja es más clara por episodio GRD, «m_nb_episode», y en los hospitales estables, «m_nb_fixed».

**Dentro del conglomerado.** La parte de Ñuble partió por debajo del país («r_hot_nuble_2019» en 2019, con «n_hot_nuble_2019» episodios), lo
superó en 2020, llegó a «r_hot_nuble_2021» en 2021 y ha bajado desde entonces, hasta «r_hot_nuble_2024». La razón del último año es
«fold_ratio_hot_nuble» veces la del primero, pero el primero descansa en pocos episodios y la serie no es una línea recta: la tendencia
ajustada a los seis años da un cambio de «m7_hot_nuble», y la segunda mitad de la ventana frente a la primera da «m7_late_hot_nuble». Las
tres lecturas coinciden en que aumentó más rápido que el país. La parte del Gran Concepción se mantuvo entre «r_hot_conce_min» y «r_hot_conce_max», un cambio de «m7_hot_conce». La
estabilidad del conglomerado en su conjunto es la suma de un aumento en Ñuble y una línea plana en el Gran Concepción, que tiene cerca de
«pop_ratio» veces más residentes.

### Figura H3 {#plate-h3}
""",
("fig", "H3"),
("tab", "H4"),
("tab", "H5"),
"""## ¿Depende la respuesta de cómo se dibuja el conglomerado? {#definition}

Un grupo elegido por ser alto en 2019–2024 solo puede seguirse con justicia si se varía la elección. Se siguieron tres alternativas: las
«k_alt_nominal» comunas de las dos regiones que son Alto–Alto con p ≤ 0,05 sin el umbral de multiplicidad, las «k_alt_early» que lo son solo
con 2019–2021 y las «k_alt_late» que lo son solo con 2022–2024.

El conglomerado definido con los primeros años baja después, de «r_alt_early_2019» a «r_alt_early_2024». El definido con los últimos años es
plano, «r_alt_late_2019» y «r_alt_late_2024». El publicado, definido con la ventana completa, sube levemente. Es el patrón que produce la
selección por el resultado: cada definición se ve mejor en los años que la definieron. Con ninguna de las cuatro el conglomerado se aleja del
país.

Los servicios de salud no fueron elegidos por nadie que mirara estos datos. Entre los cinco del territorio, Ñuble pasó de «hs_nuble_2019» a
«hs_nuble_2024», con un máximo de «hs_nuble_max» en «hs_nuble_peak»; Talcahuano subió de «hs_talcahuano_2019» a «hs_talcahuano_2024»;
Concepción se mantuvo cerca de «hs_concepcion_2019»; Biobío, el servicio de Los Ángeles, bajó de «hs_biobio_2019» a «hs_biobio_2024»; y Arauco
bajó de «hs_arauco_2019» a «hs_arauco_2024». El territorio no se mueve en bloque: el exceso crece en la costa al norte de Concepción y
retrocede en el interior y en el sur de Biobío.

Como proporción del país, las dos regiones tenían «share_nuble_biobio_2019»% de los episodios elegibles en 2019 y «share_nuble_biobio_2024»%
en 2024, con «people_nuble_biobio_2019»% y «people_nuble_biobio_2024»% de los residentes. El conglomerado tenía «share_hotspot_2019»% y
«share_hotspot_2024»% de los episodios con «people_hotspot_2024»% de los residentes.

### Figura H4 {#plate-h4}
""",
("fig", "H4"),
"""## Cuándo y dónde aparece la concentración {#space-time}

La concentración no tuvo la misma forma desde el comienzo. La I de Moran, que mide cuánto se parecen las comunas vecinas en todo el país, pasó
de «moran_2019» en 2019 a «moran_2020» en 2020 y «moran_2024» en 2024. El número de comunas que superan el umbral de
multiplicidad es «hh_early» solo con 2019–2021 y «hh_late» solo con 2022–2024.

De las «n_nb_communes» comunas de las dos regiones, «traj_persistent» son señaladas como concentración local (Gi*, p ≤ 0,05) en ambas mitades
de la ventana, «traj_emerging» solo desde 2021, «traj_receding» solo en los primeros años, «traj_sporadic» en años aislados y «traj_never»
en ninguno. Las doce comunas del conglomerado están en los dos primeros grupos, y «emerging_cluster» se sumaron desde 2021. Las comunas que
eran señaladas al comienzo y ya no lo son, la mayoría en el interior de Biobío en torno a Los Ángeles, son «receding_names».

Una concentración que cambia de lugar en seis años es lo que cabría esperar si siguiera a los servicios y al registro más que a un rasgo fijo
de los residentes. Los registros no pueden zanjarlo, pero sí descartan un mapa estable.

### Figura H5 {#plate-h5}
""",
("fig", "H5"),
"""## Dónde se registran los episodios {#hospitals}

Un episodio hospitalario se cuenta donde vive el paciente, pero se escribe donde se le atiende. El archivo GRD público tenía «n_hospitals»
hospitales en 2024, diez de ellos en Ñuble y Biobío. En 2022–2024, «flow_nuble_two»% de los episodios elegibles de los residentes del
conglomerado en Ñuble provino de dos hospitales (San Carlos y Chillán) y «flow_conce_two»% de los del conglomerado en el Gran Concepción de
otros dos (Guillermo Grant Benavente y Las Higueras). Lo que esos hospitales registran decide en gran medida lo que muestran las comunas.

**Los hospitales del territorio registran el código con más frecuencia que el país, con edad y sexo constantes.** El nivel nacional pasó de
«nat_rate_2019» a «nat_rate_2024» episodios elegibles por 100 000 episodios. En 2024, «top15_hospitals_nb» de los 15 hospitales con la razón
de registro más alta estaban en Ñuble o Biobío. Chillán estaba en «h_chillan_2019» en 2019 y en «h_chillan_2024» en 2024, San Carlos pasó de
«h_sancarlos_2019» a «h_sancarlos_2024» y Las Higueras de «h_higueras_2019» a «h_higueras_2024», mientras que Guillermo Grant Benavente bajó
de «h_grant_2019» a «h_grant_2024» y Los Ángeles de «h_losangeles_2019» a «h_losangeles_2024».

**Los cambios son escalones en hospitales determinados, no un aumento regional suave** (panel c). La tasa de Chillán casi se duplica entre
2020 y 2021 y se mantiene por encima de la de los hospitales de fuera del territorio. San Carlos está al nivel de ellos o por debajo hasta
comienzos de 2023, muy por encima entre mediados de 2023 y mediados de 2024 y de vuelta a su nivel en el segundo semestre de 2024. Los
Ángeles es el más alto del territorio en 2019 y está al nivel de los hospitales de fuera del territorio o por debajo desde el segundo
trimestre de 2021. Coronel se sitúa por encima de ellos en el segundo semestre de 2024.

**El propio archivo creció.** «n_new_hospitals» hospitales ingresaron al archivo público después de 2019, «n_new_hospitals_nb» de ellos en la
costa de Biobío: Lota y Tomé en 2023 y Penco–Lirquén en 2024. Penco–Lirquén ingresó con la razón de registro más alta del país
(«h_penco_2024»). Los episodios de residentes atendidos allí no eran visibles antes, lo que eleva la razón por residente de los últimos años
en las comunas que esos hospitales atienden sin que cambien sus residentes.

**La razón por residente se descompone exactamente en tres factores:** cuánto usan los residentes los hospitales informantes, con qué
frecuencia registran el código los hospitales que usan y cómo se registra a los residentes dentro de esos hospitales en comparación con los
demás pacientes del mismo hospital, edad y sexo. Para Ñuble y Biobío los tres factores fueron «use_nuble_biobio_2019»,
«level_nuble_biobio_2019» y «within_nuble_biobio_2019» en 2019, y «use_nuble_biobio_2024», «level_nuble_biobio_2024» y
«within_nuble_biobio_2024» en 2024. El nivel de los hospitales concentra la mayor parte del exceso y es el factor que bajó; el uso de la red
subió; el tercer factor vale 1. Para el conglomerado en Ñuble los tres factores en 2024 fueron «use_hot_nuble_2024», «level_hot_nuble_2024» y
«within_hot_nuble_2024».

**Dentro de un mismo hospital, los residentes del conglomerado se registran casi con la misma frecuencia que los demás.** Frente a los demás
pacientes del mismo hospital, año, tramo de edad y sexo, la razón de riesgos es «mh_hotspot» para el conglomerado, «mh_hot_nuble» para su
parte de Ñuble y «mh_hot_conce» para su parte del Gran Concepción. Las diferencias grandes están entre hospitales, no entre los residentes
de distintas comunas dentro de un hospital.

El nivel de un hospital no permite distinguir la práctica de registro de los pacientes que atiende. Un hospital puede registrar el código con
más frecuencia porque anota más diagnósticos secundarios, porque tiene servicios que usan los niños y niñas con autismo o porque más niños y
niñas de la población que atiende tienen un diagnóstico. Los registros no separan estas posibilidades.

### Figura H6 {#plate-h6}
""",
("fig", "H6"),
("tab", "H6"),
("tab", "H7"),
"""## El mismo territorio en los programas comunitarios y en la serie hospitalaria larga {#community}

Si el exceso fuera solo una cuestión de cómo codifican los hospitales, los programas comunitarios del mismo territorio, que informan por otro
sistema (REM), se verían como el país. No es así. Estas series se ubican según el establecimiento que informa y no según la residencia de la
persona.

- **Ingresos al programa de salud mental** con el código específico de autismo, 2021–2024: «a05_nuble_biobio» veces el nivel nacional en
  Ñuble y Biobío y «a05_hot_nuble» en el conglomerado en Ñuble. Con el código amplio de 2019–2020 el territorio ya estaba en
  «a05_old_nuble_biobio».
- **Personas en control en diciembre.** En atención primaria, «p6p_nuble_biobio» en el territorio y «p6p_hot_nuble» en el conglomerado en
  Ñuble. En especialidad, «p6s_nuble_biobio» en el territorio y «p6s_hot_conce» en el conglomerado en el Gran Concepción.
- **Niños, niñas y adolescentes en seguimiento en diciembre:** «p2_nuble_biobio» en el territorio y «p2_hot_nuble» en el conglomerado en
  Ñuble.
- **Tamizajes M-CHAT-R/F por menor de cinco años, 2023–2024:** «mchat_hot_nuble» en el conglomerado en Ñuble y «mchat_hot_conce» en el
  conglomerado en el Gran Concepción.
- **Ingresos a rehabilitación con condición de autismo informados por hospitales, 2023–2024:** los establecimientos del conglomerado en
  Ñuble informan «a28h_n» de los «a28h_total» ingresos del país («a28h_share»%), una razón de «a28h_hot_nuble». Una cifra de esta magnitud
  refleja cómo llena ese formulario un establecimiento más que a cuántas personas atiende.

Las series comunitarias sitúan al mismo territorio por encima del país y repiten su contraste interno: Ñuble es alto en atención primaria y
en tamizaje, y el Gran Concepción en especialidad. En Ñuble el exceso comunitario va a la baja, igual que en sus hospitales. El año 2025 es
provisional: varios establecimientos no lo habían completado en el archivo leído, la mayoría en La Araucanía.

La serie hospitalaria larga muestra cuándo apareció el exceso hospitalario. Cuenta los egresos con autismo como diagnóstico principal de
todos los hospitales del país, públicos y privados, según residencia. Ñuble y Biobío estaban por debajo del país en 2002–2006 («deis_2002»,
con «deis_n_2002» egresos), todavía por debajo en 2016–2018 («deis_2016») y por encima en 2019–2021 («deis_2019») y en 2022–2024
(«deis_2022»). En esta medida más estrecha el territorio cruzó el nivel nacional recién al final de la década pasada.

### Figura H7 {#plate-h7}
""",
("fig", "H7"),
("tab", "H8"),
"""## Cómo son los episodios {#profile}

Si los episodios del conglomerado fueran de otro tipo, su composición lo mostraría. En su mayor parte no lo muestra. En 2022–2024,
«secondary_hotspot»% de los episodios elegibles de los residentes del conglomerado llevan el código solo como diagnóstico secundario, frente a
«secondary_rest_chile»% en el resto de Chile: en ambos casos el episodio se debe a otra causa y el autismo queda anotado junto a ella. El
sexo, el tipo de ingreso y los capítulos del diagnóstico principal son parecidos a los del resto del país.

Destacan tres diferencias. El código es con más frecuencia F84.0 y con menos frecuencia inespecífico: «f840_hotspot»% frente a
«f840_rest_chile»% para F84.0 y «f849_hotspot»% frente a «f849_rest_chile»% para F84.9. Hay menos episodios de menores de cinco años:
«under5_hotspot»% frente a «under5_rest_chile»%. Y la caries dental es el diagnóstico principal de «k02_hot_nuble»% de los episodios del
conglomerado en Ñuble y de «k02_hot_conce»% de los del Gran Concepción, frente a «k02_rest_chile»% en el resto de Chile; la odontopediatría
es la especialidad de egreso de «dent_hot_nuble»% de los episodios del conglomerado en Ñuble y de «dent_rest_chile»% en el resto de Chile. La atención dental en hospital de niños y niñas que
ya tienen el diagnóstico es una vía concreta por la que un diagnóstico conocido llega a un registro hospitalario.

Los episodios del conglomerado en Ñuble llevan menos diagnósticos cada uno, «depth_hot_nuble» en promedio frente a «depth_rest_chile» en el
resto de Chile, de modo que el mayor registro allí no es un efecto de listas de diagnósticos más largas. Además, «fonasa_a_hot_nuble»% de
ellos corresponde al tramo A de FONASA, el de menores ingresos, frente a «fonasa_a_rest_chile»% en el resto de Chile.

### Figura H8 {#plate-h8}
""",
("fig", "H8"),
"""## Qué pueden y qué no pueden decir los registros sobre la causa {#causes}

Las tablas describen dónde y cuándo se registra el código. No contienen el motivo. Lo que permiten es decir con qué explicaciones son
compatibles y con cuáles no.

**Lo que es compatible con los registros**

1. *Más niños y niñas con un diagnóstico registrado que llegan con él al hospital.* Los programas comunitarios del territorio tienen más
   personas en control y registran más ingresos que el país, sobre todo en la atención primaria de Ñuble, y casi todos los episodios
   hospitalarios llevan el código como diagnóstico secundario. Donde más niños y niñas tienen un diagnóstico registrado, el código aparece
   con más frecuencia en cualquier contacto hospitalario.
2. *La práctica de registro de hospitales determinados.* El exceso está en el nivel del hospital, cambia en escalones propios de un hospital
   y de una fecha, y dentro de un hospital los residentes se registran como los demás pacientes.
3. *Un mayor uso de los hospitales públicos que informan.* Los residentes del territorio tienen más episodios en la red informante que el
   país a iguales edades, y la diferencia creció.
4. *Un archivo que creció.* Tres hospitales de la costa de Biobío ingresaron al archivo en 2023 y 2024.

**Lo que no es compatible**

- *Un conglomerado que se aleja del país.* El conglomerado aumentó como el país y las dos regiones juntas aumentaron menos.
- *Una aparición reciente.* En 2019 el territorio ya era alto en episodios hospitalarios y en los programas comunitarios.
- *Una sola causa para todo el territorio.* El conglomerado en Ñuble subió y baja desde 2021, el Gran Concepción se mantuvo plano y el
  interior de Biobío bajó.

**Lo que los registros no pueden decir**

Si el autismo es más frecuente entre los residentes de estas comunas. Nada de lo aquí presentado cuenta personas con autismo, y una
diferencia de registro de esta magnitud puede deberse por completo a los servicios. Los registros no respaldan ni descartan una diferencia de
frecuencia.

La Ley 21.545, de marzo de 2023, rige para todo el país. Es contexto del aumento nacional y por sí sola no puede producir una diferencia
entre territorios.

**Preguntas para el terreno que sugieren las tablas**

- En Chillán hacia el primer trimestre de 2021 y en San Carlos hacia el segundo trimestre de 2023: ¿qué cambió en el personal de
  codificación, en las reglas de codificación o en los servicios?
- En San Carlos: ¿qué programa genera los ingresos a rehabilitación informados en REM y desde cuándo?
- En la atención primaria de Ñuble: ¿cuándo se ampliaron el seguimiento de niños y niñas con autismo y el tamizaje M-CHAT-R/F, y con qué
  programa?
- En Los Ángeles: ¿qué explica la baja desde 2021?
- Sobre la vía dental: ¿se deriva con más frecuencia a odontología hospitalaria a niños y niñas con autismo en este territorio?
- En educación: ¿muestran el mismo territorio los registros de integración escolar, que cuentan otro servicio con otro registrador?

## Limitaciones

- **Selección por el resultado.** El conglomerado se eligió por su razón en los mismos años en que se le sigue.
- **Números pequeños.** El conglomerado en Ñuble tuvo «n_hot_nuble_2019» episodios elegibles en 2019. Las razones anuales de territorios
  pequeños son inestables y sus intervalos son amplios.
- **Episodios, no personas.** Una persona puede tener varios episodios y los identificadores no pueden seguirse entre 2020 y 2021. Las
  personas dentro de cada año se usan como verificación.
- **Cobertura del archivo hospitalario.** Contiene los hospitales públicos que informan. La atención privada está ausente y el conjunto de
  hospitales cambió.
- **La residencia** es la comuna anotada al egreso.
- **Las series comunitarias** se ubican por establecimiento y no por residencia, y 2025 es provisional.
- **La serie larga** cuenta solo diagnósticos principales, y la comuna está oculta en una parte de los egresos de 2023 y 2024.
- **Los estadísticos locales anuales** se apoyan en pocos eventos por comuna. Las señales con p ≤ 0,05 sin el umbral de multiplicidad son
  descriptivas: algunas se esperan por azar.
- **Lectura ecológica.** Nada de lo aquí presentado se aplica a individuos.

## Datos, código y controles {#reproducibility}

El capítulo se dibuja a partir de tablas agregadas que vienen con el repositorio, de modo que puede reconstruirse desde una copia sin los
microdatos.

| Paso | Qué hace | Requiere el disco de datos |
|---|---|---|
| `study/pipeline/18_hotspot_extract.py` | Lee los archivos GRD y DEIS y el catálogo de establecimientos y escribe agregados completos en `study/outputs/tidy/`, que git ignora | sí |
| `study/pipeline/19_hotspot_analysis.py` | Estandariza, ajusta los modelos, calcula los estadísticos espaciales y escribe las tablas públicas de `docs/study/data/hotspot/` con la regla de números pequeños aplicada | no |
| `docs/study/figuras_hotspot.py` | Dibuja las ocho figuras en inglés y en español y arma las tablas desde las tablas públicas | no |
| `scripts/build_hotspot_chapter.py` | Escribe esta página y su versión en inglés con ese código incluido | no |

```sh
python study/pipeline/18_hotspot_extract.py      # solo cuando cambian las fuentes
python study/pipeline/19_hotspot_analysis.py     # tablas públicas y controles
python scripts/build_hotspot_chapter.py          # ambas páginas
python -m pytest tests/test_hotspot_chapter.py   # las páginas coinciden con el módulo y se cumple la regla de números pequeños
```

Las figuras se exportan a 175 mm en `docs/study/figures/en/` y `docs/study/figures/es/` como PNG (300 ppp), SVG y PDF, y en cada una se
verifica que no haya texto fuera del lienzo ni superposiciones (`docs/study/qa/figuras_hotspot_qa.json` cuando el módulo se ejecuta por sí
solo). El diccionario de datos de las tablas públicas es `docs/study/data/hotspot/README.md`, en inglés. El módulo de análisis verifica sus
propios resultados contra las cifras publicadas del estudio, y se cumplen «controls_ok» de sus «n_controls» controles.
""",
("tab", "H9"),
]

TEXT = {"en": TEXT_EN, "es": TEXT_ES}


# ---------------------------------------------------------------------------------------------- the pages
def header(lang):
    title, subtitle = TITLE[lang]
    extra = "" if lang == "en" else 'lang: es\ncode-summary: "Mostrar el código que lo produjo"\n'
    return f'---\ntitle: "{title}"\nsubtitle: "{subtitle}"\n{extra}---\n'


def setup_chunk(lang, preamble):
    note = "\n".join(SETUP_NOTE[lang])
    return f"""
```{{python}}
#| label: preparacion
{note}
import sys
from pathlib import Path

ROOT = Path.cwd().parent if Path.cwd().name == "docs" else Path.cwd()
sys.path.insert(0, str(ROOT / "docs" / "study"))
sys.path.insert(0, str(ROOT / "scripts"))
from report_helpers import kpis, show_table

LANG = "{lang}"            # language of this page: figures, tables and numbers follow it

{preamble}
```
"""


def quoted_chunk(lang, source):
    cards = ",\n    ".join(f"({value}, {label!r})" for value, label in KPIS[lang])
    comment = {"en": "# The figures the text quotes: each one is an entry of `q`, computed here from the tables.",
               "es": "# Las cifras que cita el texto: cada una es una entrada de `q`, calculada aquí desde las tablas."}[lang]
    return f"""
```{{python}}
#| label: cifras
{comment}
{source}

q = quoted(LANG)
kpis([
    {cards},
])
```
"""


def figure_block(fig_id, source, lang):
    caption = CAPTIONS[fig_id][0 if lang == "en" else 1]
    assert '"' not in caption, fig_id
    return f"""```{{python}}
#| label: figura-{fig_id.lower()}
#| fig-cap: "{caption}"
{figure_chunk(fig_id, source, lang)}
```
"""


def table_block(tab_id, source):
    return f"""```{{python}}
#| label: tabla-{tab_id.lower()}
{source}

show_table(*tab{tab_id}(LANG))
```
"""


def build_page(lang):
    preamble, functions = module_parts()
    missing = [f"fig{f}" for f in FIGURES if f"fig{f}" not in functions] + [f"tab{t}" for t in TABLES if f"tab{t}" not in functions]
    if missing or "quoted" not in functions:
        raise SystemExit(f"not found in {MODULE.name}: {missing or ['quoted']}")
    out = [header(lang), setup_chunk(lang, preamble), quoted_chunk(lang, functions["quoted"])]
    used = {"fig": [], "tab": []}
    for block in TEXT[lang]:
        if isinstance(block, str):
            out.append(inline(block))
        else:
            kind, ident = block
            used[kind].append(ident)
            out.append(figure_block(ident, functions[f"fig{ident}"], lang) if kind == "fig" else table_block(ident, functions[f"tab{ident}"]))
    if used["fig"] != FIGURES or sorted(used["tab"]) != sorted(TABLES):
        raise SystemExit(f"the {lang} text does not place every figure and table once: {used}")
    return "\n".join(out)


def names_quoted(lang):
    """The «names» the text of a language uses, to check them against `quoted()`."""
    return sorted(set(re.findall(r"«([a-z0-9_]+)»", "".join(b for b in TEXT[lang] if isinstance(b, str)))))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if a page is not what this script would write")
    args = ap.parse_args()
    if names_quoted("en") != names_quoted("es"):
        only = sorted(set(names_quoted("en")) ^ set(names_quoted("es")))
        raise SystemExit(f"the two languages quote different figures: {only}")
    stale = []
    for lang, page in PAGES.items():
        text = build_page(lang)
        if args.check:
            if not page.exists() or page.read_text(encoding="utf-8") != text:
                stale.append(page.name)
        else:
            page.write_text(text, encoding="utf-8")
            print(f"written {page.relative_to(ROOT)}")
    if stale:
        raise SystemExit(f"out of date: {stale}; run python scripts/build_hotspot_chapter.py")
    if args.check:
        print("both pages match the module and the text")


if __name__ == "__main__":
    main()
