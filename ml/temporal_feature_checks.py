"""Independent prefix checks for historical features and same-day neighbourhood aggregation."""
from pathlib import Path
import pandas as pd,numpy as np,json
ROOT=Path(__file__).resolve().parents[1];d=pd.read_parquet(ROOT/'data/processed/noaa_full_daily_features.parquet').sort_values(['cell_id','date']).reset_index(drop=True)
rng=np.random.default_rng(42);idx=rng.choice(len(d),size=min(500,len(d)),replace=False);groups={k:g for k,g in d.groupby('cell_id')};lookup={(r.date,r.grid_x,r.grid_y):r.frp_median for r in d[['date','grid_x','grid_y','frp_median']].itertuples(index=False)}
checks=0
def check(a,b):
 global checks
 assert np.isclose(a,b,equal_nan=True),(a,b);checks+=1
for i in idx:
 row=d.iloc[i];history=groups[row.cell_id];prefix=history[history.date.le(row.date)];earlier=prefix.iloc[:-1];assert len(earlier)==row.prior_count;checks+=1
 for n in (3,7,14,30):
  check(row[f'rolling_median_{n}'],prefix.frp_median.tail(n).median());check(row[f'prior_median_{n}'],earlier.frp_median.tail(n).median() if len(earlier) else np.nan)
 for lag in (1,3,7,13):check(row[f'frp_median_lag{lag}'],prefix.frp_median.iloc[-1-lag] if len(prefix)>lag else np.nan)
 near=[lookup[(row.date,row.grid_x+x,row.grid_y+y)] for x in (-1,0,1) for y in (-1,0,1) if (x or y) and (row.date,row.grid_x+x,row.grid_y+y) in lookup]
 check(row.neighbor_observed_cells,len(near));check(row.neighbor_median_frp,np.median(near) if near else np.nan)
 nextrow=history[history.date.eq(row.date+pd.Timedelta(days=1))]
 check(row.target_next_day_frp,nextrow.frp_median.iloc[0] if len(nextrow) else np.nan)
report={'sampled_origins':len(idx),'assertions_passed':checks,'result':'PASS','note':'Prefix and neighbor checks do not prove absence of all forms of leakage; they verify key causal feature definitions on sampled NOAA rows.'};(ROOT/'reports/temporal-feature-checks.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
