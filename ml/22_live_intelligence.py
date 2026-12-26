"""Operational inference preview; conditional on next-day observations, not probabilities of a flare."""
from pathlib import Path
import argparse, json, joblib, numpy as np, pandas as pd
from pyproj import Transformer
from adaptive_engine import member_predictions, gate_predict, NAMES
ROOT=Path(__file__).resolve().parents[1]; P=ROOT/'data/processed'; R=ROOT/'reports'; M=ROOT/'models'
parser=argparse.ArgumentParser();parser.add_argument('--as-of',default=None);a=parser.parse_args()
now=pd.Timestamp(a.as_of) if a.as_of else pd.Timestamp.now(tz='UTC')
if now.tzinfo is None: now=now.tz_localize('UTC')
now=now.tz_convert('UTC');today=now.tz_localize(None).normalize();origin=today-pd.Timedelta(days=1)
d=pd.read_parquet(P/'live_intelligence_daily_features.parquet')
d=d[d.sensor_family.eq(0)&d.date.le(today)]
latest=d.date.max();x=d[d.date.eq(origin)&d.prior_count.ge(5)].copy()
b=joblib.load(M/'adaptive_engine/adaptive_bundle.joblib'); rb=joblib.load(M/'elevated_activity/risk_bundle.joblib')
cols=['cell_id','origin_date','target_date','longitude','latitude','observed_median_mw','rolling_reference_mw','forecast_median_mw','interval_low_mw','interval_high_mw','elevated_activity_probability','prior_observed_days','model','status','snpp_aux_candidate_mw']+['weight_'+n for n in NAMES]
out=pd.DataFrame(columns=cols)
if len(x):
    p=member_predictions(x,b['features'],b['members']);pred,w=gate_predict(x,p,b['gate'])
    ref=x.rolling_median_7.to_numpy();q=np.asarray(b['intervals']['q90_mw'])[np.digitize(ref,b['intervals']['edges'])]
    raw=rb['models'][rb['selected']].predict_proba(x[rb['features']].astype(float))[:,1]
    logit=np.log(np.clip(raw,1e-6,1-1e-6)/np.clip(1-raw,1e-6,1))
    risk=rb['calibrators'][rb['selected']].predict_proba(logit[:,None])[:,1]
    lng,lat=Transformer.from_crs(32613,4326,always_xy=True).transform((x.grid_x.to_numpy()+.5)*1000,(x.grid_y.to_numpy()+.5)*1000)
    out=pd.DataFrame({'cell_id':x.cell_id.to_numpy(),'origin_date':str(origin.date()),'target_date':str(today.date()),'longitude':lng,'latitude':lat,'observed_median_mw':x.frp_median.to_numpy(),'rolling_reference_mw':ref,'forecast_median_mw':pred,'interval_low_mw':np.maximum(0,pred-q),'interval_high_mw':pred+q,'elevated_activity_probability':risk,'prior_observed_days':x.prior_count.to_numpy(),'model':'adaptive_gate_provisional','status':'conditional_on_detection'})
    for i,n in enumerate(NAMES):out['weight_'+n]=w[:,i]
    if (M/'snpp_aux_full/selection.json').exists():
        from snpp_inference import predict_snpp
        out['snpp_aux_candidate_mw']=predict_snpp(x,M/'snpp_aux_full')
    out=out.sort_values('elevated_activity_probability',ascending=False)
out.to_parquet(P/'live_intelligence_forecasts.parquet',index=False)
summary={'generated_at_utc':now.isoformat(),'origin_date':str(origin.date()),'forecast_date':str(today.date()),'latest_observation_date':str(latest.date()) if pd.notna(latest) else None,'origin_observed_cells':int(d.date.eq(origin).sum()),'today_observed_cells_partial':int(d.date.eq(today).sum()),'eligible_forecasts':len(out),'region':'Permian pilot (-104,31,-102,33)','sources':'NOAA20/21 NASA FIRMS standard archive + NRT; late-arriving rows may change recent days','status':'provisional_conditional_forecast' if len(out) else 'no_eligible_origin_data','risk_definition':'conditional next-day observed median FRP >=2x rolling reference and +1 MW; at least five prior observed days','interpretation':'MW is fire radiative power, not gas concentration or emissions; no detection is not zero; empirical historical 90% interval, not guaranteed; current UTC day partial.'}
(R/'live_intelligence_summary.json').write_text(json.dumps(summary,indent=2)+'\n'); (R/'live_intelligence_preview.json').write_text(out.head(20).to_json(orient='records',indent=2)+'\n');print(json.dumps(summary,indent=2))
