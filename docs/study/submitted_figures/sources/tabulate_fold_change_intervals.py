"""Version 12 (22 Sept 2026): endpoint fold changes with 95% intervals for the F80–F89 block comparison
(figure 1d, results, appendix B1) and for the age-specific resident-denominated indicators (figure 1f).

Estimator. For a category c with episode counts n_c,2019 and n_c,2024 and the same episode denominators
D_2019 and D_2024 (observed panel, all activity), the fold change is the rate ratio
R_c = (n_c,2024 / D_2024) / (n_c,2019 / D_2019). Treating the counts as Poisson, the standard error of
log R_c is sqrt(1/n_c,2019 + 1/n_c,2024) and the 95% interval is exp(log R_c ± 1.96 SE); the shared
denominators are fixed activity totals and add no sampling variance. The comparison between autism and
another category is the ratio of fold changes Q_c = R_F84 / R_c, with SE(log Q_c) = sqrt(SE(log R_F84)^2 +
SE(log R_c)^2), i.e. a Wald interval on the log scale; the two categories are not mutually exclusive, so
Q_c is a descriptive contrast of endpoint growth, not a test of independent series. The age-specific
changes use resident denominators (INE projections, both sexes) and the same Poisson log-scale interval.

Inputs: technical/data/f80_f89_episode_rates.csv (block categories, observed panel; the F84 row there counts
the whole family), technical/data/facts.json (eligible autism counts 2019 and 2024, without Rett) and
technical/data/grd_age_{hombre,mujer}_{2019,2024}.csv. Outputs: technical/data/f80_f89_fold_changes.csv and
technical/data/grd_age_change_intervals.csv.
"""
import json
from pathlib import Path
import numpy as np, pandas as pd

BASE = Path(__file__).resolve().parents[2]; assert BASE.name == 'version14', BASE
DATA = BASE/'technical/data'
Z = 1.959964

def ratio(n0, n1, d0, d1):
    r = (n1/d1)/(n0/d0); se = np.sqrt(1/n0 + 1/n1)
    return r, se, np.exp(np.log(r) - Z*se), np.exp(np.log(r) + Z*se)

facts = json.load(open(DATA/'facts.json'))['facts']
f8 = pd.read_csv(DATA/'f80_f89_episode_rates.csv')
obs = f8[(f8.panel == 'observed') & f8.sex.isna() & f8.age_group.isna()]
den = {int(r.year): int(r.n_episodes_total) for r in obs[obs.category == 'F83'].itertuples()}
n84 = (int(facts['grd19n']), int(facts['grd24n']))          # eligible codes, F84.2 excluded
assert n84 == (2334, 8731), n84
r84 = ratio(n84[0], n84[1], den[2019], den[2024])
rows = [{'category': 'F84_eligible', 'label_en': 'F84 eligible codes (F84.2 excluded)', 'n_2019': n84[0], 'n_2024': n84[1],
         'denominator_2019': den[2019], 'denominator_2024': den[2024], 'fold_change': r84[0], 'fold_lo': r84[2], 'fold_hi': r84[3],
         'ratio_to_autism': 1.0, 'ratio_lo': np.nan, 'ratio_hi': np.nan}]
for cat in ['F80', 'F81', 'F82', 'F83', 'F84', 'F88', 'F89']:
    g = obs[obs.category == cat].set_index('year')
    n0, n1 = int(g.loc[2019, 'n_episodes']), int(g.loc[2024, 'n_episodes'])
    r = ratio(n0, n1, den[2019], den[2024])
    q = r84[0]/r[0]; se = np.sqrt(r84[1]**2 + r[1]**2)
    rows.append({'category': cat if cat != 'F84' else 'F84_family', 'label_en': g.label_en.iloc[0] if cat != 'F84' else 'F84 whole family (with F84.2)',
                 'n_2019': n0, 'n_2024': n1, 'denominator_2019': den[2019], 'denominator_2024': den[2024],
                 'fold_change': r[0], 'fold_lo': r[2], 'fold_hi': r[3],
                 'ratio_to_autism': q, 'ratio_lo': np.exp(np.log(q) - Z*se), 'ratio_hi': np.exp(np.log(q) + Z*se)})
out = pd.DataFrame(rows)
out.to_csv(DATA/'f80_f89_fold_changes.csv', index=False, float_format='%.6f')

def load(y):
    h = pd.read_csv(DATA/f'grd_age_hombre_{y}.csv'); m = pd.read_csv(DATA/f'grd_age_mujer_{y}.csv')
    d = h.merge(m, on='age_group', suffixes=('_h', '_m'))
    return pd.DataFrame({'age_group': d.age_group, 'count': d.count_h + d.count_m, 'population': d.population_h + d.population_m}).set_index('age_group')
a, b = load(2019), load(2024)
age_rows = []
for g in a.index:
    n0, p0, n1, p1 = int(a.loc[g, 'count']), float(a.loc[g, 'population']), int(b.loc[g, 'count']), float(b.loc[g, 'population'])
    r = ratio(n0, n1, p0, p1)
    age_rows.append({'age_group': g, 'count_2019': n0, 'population_2019': p0, 'rate_2019_per_100k': n0/p0*1e5,
                     'count_2024': n1, 'population_2024': p1, 'rate_2024_per_100k': n1/p1*1e5,
                     'rate_ratio': r[0], 'ratio_lo': r[2], 'ratio_hi': r[3],
                     'pct_change': (r[0]-1)*100, 'pct_lo': (r[2]-1)*100, 'pct_hi': (r[3]-1)*100})
pd.DataFrame(age_rows).to_csv(DATA/'grd_age_change_intervals.csv', index=False, float_format='%.6f')

if __name__ == '__main__':
    pd.set_option('display.width', 200)
    print(out[['category', 'n_2019', 'n_2024', 'fold_change', 'fold_lo', 'fold_hi', 'ratio_to_autism', 'ratio_lo', 'ratio_hi']].round(3).to_string(index=False))
    print(pd.DataFrame(age_rows)[['age_group', 'count_2019', 'count_2024', 'pct_change', 'pct_lo', 'pct_hi']].round(0).to_string(index=False))
