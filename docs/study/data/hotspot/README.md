# docs/study/data/hotspot: the Ñuble–Biobío cluster in time and territory

Public tables written by `study/pipeline/19_hotspot_analysis.py` from the aggregates of `18_hotspot_extract.py`. They are
what `docs/study/figuras_hotspot.py` and the chapters `docs/hotspot.qmd` and `docs/hotspot_es.qmd` read, so the chapter can be
rebuilt from a clone without the microdata. Do not edit them by hand: run the module again.

Every count is administrative recognition (hospital episodes, programme entries, follow-up stocks), never prevalence or
incidence. Hospital episodes are located by the commune of residence and community series by the reporting establishment.

## The small-number rule

No table here pairs a commune with a count of one to four events, and none lets such a count be recovered by subtraction:

- commune counts by year are not written;
- in `commune_period.csv` a count of one to four is blank, and both halves of the window are blank when either is small,
  because the full window is their sum;
- no single commune is a linear combination of the territories published by year. For that reason Navidad and Rapa Nui,
  whose networks depend on a health service based in another region, and Antártica, which has no establishment, are grouped
  with a health service of their own region;
- territories, health services, regions and hospitals carry complete counts, as elsewhere on the site.

`controls.csv` records these checks and `tests/test_hotspot_chapter.py` repeats them on the files.

## Tables

### `commune_period.csv` (2,052 rows)

The commune table: counts, ratios and local statistics by commune for the whole window (full), 2019–2021 (early) and 2022–2024 (late), per resident and per GRD episode of residents. Counts of one to four are blank, and both halves are blank when either is small.

| Column | Meaning |
|---|---|
| `cut_comuna` | commune code (CUT, current division with Ñuble as a region) |
| `name` | commune name |
| `cut_region` | region code |
| `unit7` | the exclusive territory the commune belongs to: hot_nuble, hot_conce, rest_nuble, rest_biobio, maule, araucania or rest_chile |
| `window` | full, early or late |
| `basis` | resident or episode (the denominator of the expected count) |
| `observed` | observed count |
| `expected` | expected count |
| `sir` | standardised ratio, observed over expected (country of the same year = 1) |
| `sir_lo` | lower limit of the exact Poisson 95% interval of the ratio |
| `sir_hi` | upper limit of the exact Poisson 95% interval of the ratio |
| `sir_eb` | ratio smoothed by empirical Bayes (Marshall), the value mapped and tested |
| `eb_weight` | weight of the commune's own ratio in the smoothed ratio |
| `small_cell` | true when the row is blank under the small-number rule |
| `quadrant` | quadrant of the Moran scatterplot: HH, HL, LH or LL (own value, neighbours' value) |
| `lisa_p` | pseudo p-value of the local Moran statistic (999 permutations) |
| `lisa_class` | quadrant when the local Moran statistic holds at a false discovery rate of 5% (Benjamini–Hochberg), otherwise ns |
| `lisa_nominal` | quadrant when the pseudo p-value is at most 0.05, otherwise ns |
| `gi_z` | z score of Getis–Ord Gi* (the commune and its neighbours against the country) |
| `gi_p` | pseudo p-value of Gi* (999 permutations) |
| `gi_class` | hot or cold when Gi* holds at a false discovery rate of 5%, otherwise ns |
| `gi_nominal` | hot or cold when the pseudo p-value of Gi* is at most 0.05, otherwise ns |

### `commune_year_local.csv` (696 rows)

Local statistics of the yearly smoothed ratio per resident for the communes of Maule, Ñuble, Biobío and La Araucanía. No counts.

| Column | Meaning |
|---|---|
| `cut_comuna` | commune code (CUT, current division with Ñuble as a region) |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `quadrant` | quadrant of the Moran scatterplot: HH, HL, LH or LL (own value, neighbours' value) |
| `lisa_p` | pseudo p-value of the local Moran statistic (999 permutations) |
| `lisa_class` | quadrant when the local Moran statistic holds at a false discovery rate of 5% (Benjamini–Hochberg), otherwise ns |
| `lisa_nominal` | quadrant when the pseudo p-value is at most 0.05, otherwise ns |
| `gi_z` | z score of Getis–Ord Gi* (the commune and its neighbours against the country) |
| `gi_p` | pseudo p-value of Gi* (999 permutations) |
| `gi_class` | hot or cold when Gi* holds at a false discovery rate of 5%, otherwise ns |
| `gi_nominal` | hot or cold when the pseudo p-value of Gi* is at most 0.05, otherwise ns |

### `communes.csv` (346 rows)

The 346 communes with the territories they belong to and their local trajectory. No counts.

| Column | Meaning |
|---|---|
| `cut_comuna` | commune code (CUT, current division with Ñuble as a region) |
| `name` | commune name |
| `cut_region` | region code |
| `region` | region name |
| `health_service` | health service; Navidad, Rapa Nui and Antártica are grouped with a service of their own region (see the rule below) |
| `unit7` | the exclusive territory the commune belongs to: hot_nuble, hot_conce, rest_nuble, rest_biobio, maule, araucania or rest_chile |
| `published_lisa_class` | class of the commune in the published analysis of the study (module 15b) |
| `published_quadrant` | quadrant in the published analysis |
| `published_p` | pseudo p-value in the published analysis |
| `published_gi_class` | Gi* class in the published analysis |
| `published_sir_eb` | smoothed ratio 2019–2024 in the published analysis |
| `non_continental` | true for the four communes left out of the spatial graph |
| `population_2024` | residents in 2024 |
| `in_zone` | true for communes of Maule, Ñuble, Biobío and La Araucanía |
| `alt_nominal` | true for the communes of Ñuble and Biobío that are High–High at p ≤ 0.05 in the published analysis |
| `alt_early` | true for the communes of Ñuble and Biobío that are High–High at p ≤ 0.05 with 2019–2021 alone |
| `alt_late` | true for the communes of Ñuble and Biobío that are High–High at p ≤ 0.05 with 2022–2024 alone |
| `years_hot` | years from 2019 to 2024 in which the commune is flagged by Gi* at p ≤ 0.05 (communes of the four regions only) |
| `years_hot_early` | the same, 2019–2021 |
| `years_hot_late` | the same, 2022–2024 |
| `first_year_hot` | first year flagged |
| `gi_z_2019` | Gi* z score in 2019 |
| `gi_z_2024` | Gi* z score in 2024 |
| `kendall_tau` | Kendall's tau of the yearly Gi* z score against the year |
| `kendall_p` | its p-value |
| `trajectory` | persistent (flagged in both halves), emerging (only from 2021 on), receding (only in 2019–2021), sporadic (isolated years) or never |

### `controls.csv` (23 rows)

Checks of this module against the published figures of the study and against its own rules.

| Column | Meaning |
|---|---|
| `control` | name of the check |
| `expected` | expected value |
| `observed` | observed value |
| `match` | true when the check holds |
| `note` | what it checks |
| `note_es` | the same in Spanish |

### `decomposition.csv` (366 rows)

The ratio per resident of the main series as the product of three factors.

| Column | Meaning |
|---|---|
| `unit_type` | exclusive (the seven territories that partition the country), composite (sums of them), region, health_service or alternative (the cluster defined otherwise) |
| `unit` | identifier of the territory (see units.csv) |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `observed` | observed count |
| `exp_resident` | expected count from residents |
| `exp_episode_band` | expected count from the GRD episodes of residents |
| `exp_hospital` | expected count from the hospitals used |
| `sir_resident` | ratio per resident |
| `sir_resident_lo` | lower 95% limit |
| `sir_resident_hi` | upper 95% limit |
| `utilisation` | exp_episode_band over exp_resident: use of the reporting hospitals |
| `hospital_level` | exp_hospital over exp_episode_band: recording level of the hospitals used |
| `within_hospital` | observed over exp_hospital: residents within those hospitals |
| `within_hospital_lo` | lower 95% limit |
| `within_hospital_hi` | upper 95% limit |

### `deis_unit_year.csv` (667 rows)

Discharges with an eligible F84 code as principal diagnosis from every hospital of the country (DEIS), by territory of residence, 2002–2024.

| Column | Meaning |
|---|---|
| `unit_type` | exclusive (the seven territories that partition the country), composite (sums of them), region, health_service or alternative (the cluster defined otherwise) |
| `unit` | identifier of the territory (see units.csv) |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `observed` | observed count |
| `exp_resident` | expected count per resident (age band and sex) |
| `exp_discharge` | expected count per discharge of residents |
| `population` | residents of the denominator (INE projections based on the 2017 census, 30 June) |
| `discharges` | all discharges of residents |
| `national_unlinked` | eligible discharges of the country without a usable commune |

### `flows.csv` (452 rows)

Where the residents of each territory are recorded: episodes by territory of residence, year and hospital.

| Column | Meaning |
|---|---|
| `unit` | identifier of the territory (see units.csv) |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `COD_HOSPITAL` | hospital code, or other for the hospitals with few eligible episodes of residents of Ñuble and Biobío |
| `hospital` | hospital name |
| `n_episodes` | all GRD episodes |
| `n_eligible` | episodes with an eligible F84 code (F84 other than F84.2) in any diagnostic position |

### `hospital_quarter.csv` (224 rows)

Quarterly series of the hospitals of Ñuble and Biobío, of the hospitals outside and of the country.

| Column | Meaning |
|---|---|
| `group` | hospital or group of hospitals |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `quarter` | quarter of discharge |
| `n_episodes` | all GRD episodes |
| `n_eligible` | episodes with an eligible F84 code (F84 other than F84.2) in any diagnostic position |
| `depth_mean` | mean number of diagnoses coded per episode |
| `rate` | eligible episodes per 100 000 episodes |

### `hospital_year.csv` (400 rows)

The hospitals of the GRD file by year. The commune is where the hospital is, not where patients live.

| Column | Meaning |
|---|---|
| `COD_HOSPITAL` | hospital code of the GRD file |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `n_episodes` | all GRD episodes |
| `n_eligible` | episodes with an eligible F84 code (F84 other than F84.2) in any diagnostic position |
| `n_eligible_principal` | eligible episodes with the code as principal diagnosis |
| `expected` | eligible episodes expected from the national share by age band and sex |
| `n_episodes_u20` | episodes of patients under 20 |
| `n_eligible_u20` | eligible episodes of patients under 20 |
| `depth_mean` | mean number of diagnoses coded per episode |
| `hospital` | hospital name |
| `cut_comuna` | commune code (CUT, current division with Ñuble as a region) |
| `commune` | commune of the hospital |
| `cut_region` | region code |
| `unit7` | the exclusive territory the commune belongs to: hot_nuble, hot_conce, rest_nuble, rest_biobio, maule, araucania or rest_chile |
| `health_service` | health service; Navidad, Rapa Nui and Antártica are grouped with a service of their own region (see the rule below) |
| `fixed65` | true when the hospital is one of the 65 present in the GRD file in every year from 2019 to 2024 |
| `first_year` | first year of the hospital in the GRD file |
| `national_rate` | eligible episodes per 100 000 episodes in the country |
| `national_rate_u20` | the same under 20 |
| `rate` | eligible episodes per 100 000 episodes |
| `rate_u20` | the same under 20 |
| `ratio_age_sex` | recording ratio: n_eligible over expected (country of the same year = 1) |
| `ratio_lo` | lower 95% limit |
| `ratio_hi` | upper 95% limit |

### `hospitals_points.csv` (72 rows)

Location of the hospitals of the GRD file.

| Column | Meaning |
|---|---|
| `COD_HOSPITAL` | hospital code of the GRD file |
| `hospital` | hospital name |
| `cut_comuna` | commune code (CUT, current division with Ñuble as a region) |
| `commune` | commune of the hospital |
| `cut_region` | region code |
| `unit7` | the exclusive territory the commune belongs to: hot_nuble, hot_conce, rest_nuble, rest_biobio, maule, araucania or rest_chile |
| `health_service` | health service; Navidad, Rapa Nui and Antártica are grouped with a service of their own region (see the rule below) |
| `fixed65` | true when the hospital is one of the 65 present in the GRD file in every year from 2019 to 2024 |
| `first_year` | first year of the hospital in the GRD file |
| `latitude` | latitude (WGS84) |
| `longitude` | longitude (WGS84) |

### `models.csv` (1,520 rows)

Poisson models with the expected count as offset and errors clustered by commune. grouping: two units (Ñuble–Biobío and the rest), four units (cluster, rest of Ñuble–Biobío, Maule and La Araucanía, rest of Chile) or seven units. spec: linear (a level and a yearly trend per territory) or period (2022–2024 against 2019–2021).

| Column | Meaning |
|---|---|
| `indicator` | series counted (listed under the table) |
| `denominator` | resident, fonasa or episode |
| `grouping` | set of territories |
| `spec` | linear or period |
| `unit` | identifier of the territory (see units.csv) |
| `term` | ratio_at_start (2019), ratio_at_end (2024), annual_change, change_2019_2024 (five annual changes), late_vs_early, relative_change_2019_2024 and relative_late_vs_early (the change of the territory over that of the reference) |
| `reference` | territory of comparison for the relative terms |
| `estimate` | ratio estimated |
| `lo` | lower 95% limit |
| `hi` | upper 95% limit |
| `p_value` | p-value against 1 |
| `n_obs` | commune-years in the model |
| `n_communes` | communes (clusters) |
| `events` | events in the model |

### `moran.csv` (12 rows)

Global Moran's I of the smoothed ratio by window, with the number of High–High communes.

| Column | Meaning |
|---|---|
| `window` | a year, early, late or full |
| `basis` | resident or episode |
| `years` | years of the window |
| `value` | variable tested |
| `n_high_high_bh` | High–High communes at a false discovery rate of 5% |
| `n_high_high_nominal` | High–High communes at p ≤ 0.05 |
| `morans_i` | Moran's I |
| `expected_i` | its expectation under no spatial association |
| `p_sim` | pseudo p-value |
| `z_sim` | z score from the permutations |
| `n` | communes in the graph |
| `permutations` | permutations |
| `seed` | random seed |
| `bh_critical_p` | largest p-value accepted by the Benjamini–Hochberg rule in that window |

### `profile.csv` (1,509 rows)

Composition of the eligible episodes by territory of residence and period. dimension: activity, admission_type, age_band, chapter and principal_code3 (of the principal diagnosis), depth_bin and depth_sum (diagnoses coded), insurance, los_bin and los_days_sum (length of stay), persons, position (of the F84 code), provenance, sex, specialty and subcode.

| Column | Meaning |
|---|---|
| `unit` | identifier of the territory (see units.csv) |
| `period` | 2019–2021, 2022–2024 or 2019–2024 |
| `dimension` | characteristic |
| `level` | category of the characteristic, or mean for depth_sum and los_days_sum |
| `n_eligible` | episodes with an eligible F84 code (F84 other than F84.2) in any diagnostic position |
| `total` | eligible episodes of the territory and period (person-years for the dimension persons) |
| `share` | n_eligible over total (the mean for depth_sum and los_days_sum) |

### `rem_unit_year.csv` (2,745 rows)

Community series (REM) by territory of the reporting establishment. Indicators: a05_autism (entries to the mental-health programme under the autism-specific code), a05_family (the same for the F84 family without Rett), a05_broad_pre2021 (broader code of 2019–2020), p2_december (children and adolescents in follow-up in December), p6_primary_autism and p6_specialty_autism (people under control in December), p6_primary_broad_pre2021, a28_primary and a28_hospital (rehabilitation entries with an autism condition), a03_mchat_rf (M-CHAT-R/F screenings), a03_mchat_rf_high (high-risk results) and a03_control_18m (18-month check-ups). The year 2025 is provisional.

| Column | Meaning |
|---|---|
| `unit_type` | exclusive (the seven territories that partition the country), composite (sums of them), region, health_service or alternative (the cluster defined otherwise) |
| `unit` | identifier of the territory (see units.csv) |
| `indicator` | series counted (listed under the table) |
| `expected_basis` | denominator of the expected count: age_sex (residents by age and sex), all_ages, under_20 or under_5 |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `observed` | observed count |
| `expected` | expected count, rescaled so that the country is 1 in every year |
| `population` | residents of the denominator (INE projections based on the 2017 census, 30 June) |
| `n_establishments` | establishments that report the series |
| `observed_stable` | count in the establishments that report in every year |
| `n_stable_establishments` | those establishments |
| `sir` | standardised ratio, observed over expected (country of the same year = 1) |
| `sir_lo` | lower limit of the exact Poisson 95% interval of the ratio |
| `sir_hi` | upper limit of the exact Poisson 95% interval of the ratio |

### `unit_year.csv` (2,562 rows)

Observed and expected counts and standardised ratios by territory, series and year. Indicators: grd_eligible (eligible episodes, the main series), grd_fixed65 (the same in the 65 stable hospitals), grd_principal (code as principal diagnosis), grd_hospitalisation, grd_cma (major ambulatory surgery), grd_family (F84 including F84.2) and grd_persons (persons within the year).

| Column | Meaning |
|---|---|
| `unit_type` | exclusive (the seven territories that partition the country), composite (sums of them), region, health_service or alternative (the cluster defined otherwise) |
| `unit` | identifier of the territory (see units.csv) |
| `indicator` | series counted (listed under the table) |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `observed` | observed count |
| `exp_resident` | expected count from the national rates of the year by sex and five-year age group applied to residents |
| `exp_resident_fixed` | the same with the national rates of the whole window instead of those of each year |
| `exp_fonasa` | expected count with FONASA beneficiaries as denominator |
| `exp_episode` | expected count with all GRD episodes of residents as denominator, by sex and five-year age group |
| `exp_episode_band` | the same by sex and age band (the bands of the hospital tables); main series only |
| `exp_hospital` | expected count from the share of episodes carrying the code in each hospital, by sex and age band; main series only |
| `population` | residents of the denominator (INE projections based on the 2017 census, 30 June) |
| `fonasa` | FONASA beneficiaries |
| `episodes` | all GRD episodes of residents |
| `sir_resident` | ratio per resident |
| `sir_resident_lo` | lower 95% limit |
| `sir_resident_hi` | upper 95% limit |
| `sir_fonasa` | ratio per FONASA beneficiary |
| `sir_fonasa_lo` | lower 95% limit |
| `sir_fonasa_hi` | upper 95% limit |
| `sir_episode` | ratio per GRD episode of residents |
| `sir_episode_lo` | lower 95% limit |
| `sir_episode_hi` | upper 95% limit |

### `unit_year_agesex.csv` (12,376 rows)

Counts and denominators by exclusive territory, year, sex and five-year age group, for direct standardisation. Includes the REM entries a05_autism and a05_family.

| Column | Meaning |
|---|---|
| `indicator` | series counted (listed under the table) |
| `unit` | identifier of the territory (see units.csv) |
| `year` | calendar year (of discharge for GRD and DEIS, of the report for REM) |
| `sex` | HOMBRE (male) or MUJER (female) |
| `age_group` | five-year age group, 80+ open |
| `count` | count of the series |
| `population` | residents of the denominator (INE projections based on the 2017 census, 30 June) |
| `beneficiaries` | FONASA beneficiaries (GRD series) |
| `episodes` | all GRD episodes of residents (GRD series) |

### `units.csv` (61 rows)

The territories compared, one row each.

| Column | Meaning |
|---|---|
| `unit` | identifier of the territory (see units.csv) |
| `unit_type` | exclusive (the seven territories that partition the country), composite (sums of them), region, health_service or alternative (the cluster defined otherwise) |
| `label_en` | name in English |
| `label_es` | name in Spanish |
| `n_communes` | communes in the territory |
| `population_2024` | residents in 2024 |
| `in_zone` | true when every commune is in Maule, Ñuble, Biobío or La Araucanía |
| `regions` | region codes the territory touches, separated by | |

### `within_hospital.csv` (36 rows)

Mantel–Haenszel risk ratio of carrying the code for the residents of a territory against the other patients of the same hospital, year, age band and sex.

| Column | Meaning |
|---|---|
| `unit` | identifier of the territory (see units.csv) |
| `period` | 2019–2021, 2022–2024 or 2019–2024 |
| `ages` | all ages or under 20 |
| `rr` | risk ratio |
| `lo` | lower 95% limit (Greenland–Robins variance) |
| `hi` | upper 95% limit |
| `strata` | strata with residents and other patients |
| `events_exposed` | eligible episodes of residents |
| `events_unexposed` | eligible episodes of other patients |
| `episodes_exposed` | episodes of residents |
| `episodes_unexposed` | episodes of other patients |

### `geometry.geojson` and `geometry_chile.geojson`

Simplified commune polygons for drawing only (EPSG:4326, rounded coordinates; apply `make_valid()` on read). The first holds the
communes of Maule, Ñuble, Biobío and La Araucanía (layer `commune`) and the outlines of the 16 regions (layer `region`); the
second holds every continental commune, coarser. Derived from `data/comunas.shp`, which git ignores for its size.

### `facts.json`

The twelve communes of the cluster, the alternative clusters, the ratio per resident of the main territories by year, the seed,
the permutations and the small-number threshold of the run.
