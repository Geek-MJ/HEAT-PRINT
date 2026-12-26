"""Experimental multi-region live forecast export; preserve sensor family and point cell scope."""
from pathlib import Path
import json,joblib,numpy as np,pandas as pd
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports'
cfg=json.loads((ROOT/'scripts/global_regions.json').read_text());regions={'permian':{'bbox':[-104,31,-102,33],'epsg':32613},**cfg['train'],**cfg['fresh_holdout']}
b=joblib.load(ROOT/'models/global_engine/global_bundle.joblib')
now=pd.Timestamp.now(tz='UTC');origin=now.tz_localize(None).normalize()-pd.Timedelta(days=1)
rows=[];status={}
for n,r in regions.items():
 path=P/f'global_live_{n}_daily_features.parquet'
 if not path.exists():status[n]={'state':'no_data'};continue
 d=pd.read_parquet(path);d=d[d.date.eq(origin)].copy()
 status[n]={'observed_cells':len(d),'eligible':int(d.prior_count.ge(5).sum())}
 if not len(d):continue
 d['region']=n;d['forecast_median_mw']=np.nan;d['risk_probability']=np.nan;d['interval_low_mw']=np.nan;d['interval_high_mw']=np.nan
 e=d[d.prior_count.ge(5)].copy()
 if len(e):
  x=e[b['features']].astype(float);ref=e.rolling_median_7.to_numpy();direct=np.maximum(0,b['models']['direct'].predict(x));res=np.maximum(0,np.expm1(np.clip(np.log1p(ref)+b['models']['residual'].predict(x),0,9)))
  pred={'rolling':ref,'direct':direct,'residual':res,'blend':.5*(direct+res)}[b['selected']]
  pp=b['risk'].predict_proba(x)[:,1];logit=np.log(np.clip(pp,1e-6,1-1e-6)/np.clip(1-pp,1e-6,1));risk=b['risk_calibrator'].predict_proba(logit[:,None])[:,1];q=b['interval_q90_relative']*(1+ref)
  for c,v in [('forecast_median_mw',pred),('risk_probability',risk),('interval_low_mw',np.maximum(0,pred-q)),('interval_high_mw',pred+q)]:d.loc[e.index,c]=v
 lng,lat=Transformer.from_crs(r['epsg'],4326,always_xy=True).transform((d.grid_x.to_numpy()+.5)*1000,(d.grid_y.to_numpy()+.5)*1000)
 d['longitude']=lng;d['latitude']=lat;d['source_family']=np.where(d.sensor_family.eq(1),'Suomi-NPP VIIRS','NOAA20/21 VIIRS');d['observation_date']=str(origin.date());d['forecast_date']=str((origin+pd.Timedelta(days=1)).date());d['model_status']='experimental_region_transfer';d['priority']='routine_observed'
 d.loc[d.prior_count.lt(5),'priority']='insufficient_history'
 d.loc[d.prior_count.ge(5)&d.frp_median.ge(2*d.prior_median_7)&(d.frp_median-d.prior_median_7).ge(1),'priority']='observed_escalation'
 for fam,g in d[d.risk_probability.notna()].groupby('sensor_family'):
  if len(g)>=10:
   top=g.nlargest(int(np.ceil(.1*len(g))),'risk_probability').index
   d.loc[top[d.loc[top,'priority'].eq('routine_observed')],'priority']='forecast_watch'
 rows.append(d[['region','cell_id','longitude','latitude','source_family','observation_date','forecast_date','model_status','frp_median','prior_median_7','prior_count','forecast_median_mw','risk_probability','interval_low_mw','interval_high_mw','priority']])
out=pd.concat(rows,ignore_index=True) if rows else pd.DataFrame()
out.to_parquet(P/'global_live_forecasts.parquet',index=False)
features=[]
for r in json.loads(out.to_json(orient='records')):
 lon=r.pop('longitude');lat=r.pop('latitude');features.append({'type':'Feature','geometry':{'type':'Point','coordinates':[lon,lat]},'properties':r})
(R/'global-live-inspection.geojson').write_text(json.dumps({'type':'FeatureCollection','features':features},indent=2))
(R/'global-live-summary.json').write_text(json.dumps({'generated_at_utc':now.isoformat(),'origin_date':str(origin.date()),'region_status':status,'warning':'Experimental conditional forecast; separate NOAA and SNPP observation families, no non-detection zeroes; no site attribution; interval coverage not guaranteed in unseen geography.'},indent=2))
print('Exported',len(out),'region/sensor/cell observations')
