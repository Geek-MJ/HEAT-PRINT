"""Retrospective replay from fixed earlier-trained pilot models; predictions/outcomes separately saved."""
from pathlib import Path
import json,numpy as np,pandas as pd,joblib
from snpp_inference import predict_snpp
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';OUT=P/'investigation_export'/'replay';OUT.mkdir(exist_ok=True)
d=pd.read_parquet(P/'noaa_full_daily_features.parquet')
b=joblib.load(ROOT/'models/elevated_activity/risk_bundle.joblib')
q=json.loads((ROOT/'reports/final-holdout-benchmark.json').read_text())['historical_calibration_q90_mw']
index=[]
# Fixed middle-of-month dates, not selected for forecast success; all eligible origin rows included, including no next-day observation.
for date in ['2026-04-15','2026-07-15','2026-09-15']:
 o=pd.Timestamp(date);target=o+pd.Timedelta(days=1);x=d[d.date.eq(o)&d.sensor_family.eq(0)&d.prior_count.ge(5)].copy()
 folder=OUT/date;folder.mkdir(exist_ok=True)
 if not len(x):
  index.append({'origin_date':date,'eligible':0,'status':'no eligible observations'});continue
 pred=predict_snpp(x,ROOT/'models/snpp_aux_full')
 raw=b['models'][b['selected']].predict_proba(x[b['features']].astype(float))[:,1]
 logit=np.log(np.clip(raw,1e-6,1-1e-6)/np.clip(1-raw,1e-6,1));p=b['calibrators'][b['selected']].predict_proba(logit[:,None])[:,1]
 lon,lat=Transformer.from_crs(32613,4326,always_xy=True).transform((x.grid_x.to_numpy()+.5)*1000,(x.grid_y.to_numpy()+.5)*1000)
 before=pd.DataFrame({'cell_id':x.cell_id.to_numpy(),'latitude':lat,'longitude':lon,'origin_date':date,'target_date':str(target.date()),'observed_median_mw':x.frp_median.to_numpy(),'reference_mw':x.rolling_median_7.to_numpy(),'forecast_mw':pred,'interval_low_mw':np.maximum(0,pred-q),'interval_high_mw':pred+q,'risk_probability_conditional':p,'prior_observation_days':x.prior_count.to_numpy()}).sort_values('risk_probability_conditional',ascending=False)
 before['rank']=np.arange(1,len(before)+1)
 actual=x.target_next_day_frp.to_numpy();base=x.rolling_median_7.to_numpy();detected=np.isfinite(actual)
 # Not observed -> unknown, not zero or negative event.
 after=pd.DataFrame({'cell_id':x.cell_id.to_numpy(),'actual_observed_mw':actual,'observed_next_day':detected,'elevated_observed_activity':[bool(a>=2*b and a-b>=1) if np.isfinite(a) else None for a,b in zip(actual,base)]})
 (folder/'predictions.json').write_text(before.to_json(orient='records',indent=2));(folder/'outcomes.json').write_text(after.to_json(orient='records',indent=2))
 index.append({'origin_date':date,'target_date':str(target.date()),'eligible':len(x),'subsequent_observed':int(detected.sum()),'mode':'retrospective standard archive, model trained earlier; not an original issue-time forecast'})
(OUT/'index.json').write_text(json.dumps(index,indent=2));print(json.dumps(index,indent=2))
