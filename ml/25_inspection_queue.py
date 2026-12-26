"""Generate real map-ready inspection leads; no label of illegality or confirmed flaring."""
from pathlib import Path
import json,numpy as np,pandas as pd
from sklearn.neighbors import BallTree
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports'
summary=json.loads((R/'live_intelligence_summary.json').read_text())
origin=pd.Timestamp(summary['origin_date'])
d=pd.read_parquet(P/'live_intelligence_daily_features.parquet')
d=d[d.date.eq(origin)&d.sensor_family.eq(0)].copy()
f=pd.read_parquet(P/'live_intelligence_forecasts.parquet')
f=f[f.origin_date.eq(str(origin.date()))].copy()
d=d.merge(f[['cell_id','forecast_median_mw','interval_low_mw','interval_high_mw','elevated_activity_probability','snpp_aux_candidate_mw']],on='cell_id',how='left',validate='one_to_one')
lng,lat=Transformer.from_crs(32613,4326,always_xy=True).transform((d.grid_x.to_numpy()+.5)*1000,(d.grid_y.to_numpy()+.5)*1000)
d['longitude']=lng;d['latitude']=lat
def match(table,latcol,loncol):
 t=table.copy();t[latcol]=pd.to_numeric(t[latcol],errors='coerce');t[loncol]=pd.to_numeric(t[loncol],errors='coerce');t=t[t[latcol].between(-90,90)&t[loncol].between(-180,180)].reset_index(drop=True)
 if not len(t) or not len(d):return [],[]
 dist,idx=BallTree(np.radians(t[[latcol,loncol]].to_numpy()),metric='haversine').query(np.radians(d[['latitude','longitude']].to_numpy()),k=1)
 return dist[:,0]*6371.0088,t.iloc[idx[:,0]].reset_index(drop=True)
fields=pd.read_parquet(P/'industrial_fields.parquet');dist,matched=match(fields,'Latitude','Longitude')
if len(d):
 d['nearest_field_km']=dist;d['nearest_field_id']=matched['Unit ID'].to_numpy();d['nearest_field_name']=matched['Unit Name'].to_numpy()
 d['registry_context']=np.where(d.nearest_field_km.le(5),'field_centroid_within_5km','no_listed_field_centroid_within_5km')
 annual=pd.read_parquet(P/'annual_flare_estimates.parquet');year=int(pd.to_numeric(annual.Year,errors='coerce').max());dist2,m=match(annual[pd.to_numeric(annual.Year,errors='coerce').eq(year)],'lat','lon')
 d['nearest_annual_flare_km']=dist2;d['annual_flare_year']=year;d['annual_flare_reference_id']=m.id.to_numpy();d['annual_flare_million_m3']=pd.to_numeric(m['Flaring Vol (million m3)'],errors='coerce').where(dist2<=1).to_numpy()
else:year=None
d['history_sufficient']=d.prior_count.ge(5)&d.prior_median_7.notna()
d['observed_escalation']=d.history_sufficient&(d.frp_median>=2*d.prior_median_7)&(d.frp_median-d.prior_median_7>=1)
d['observed_change_mw']=d.frp_median-d.prior_median_7
d['forecast_watch']=False
eligible=d[d.elevated_activity_probability.notna()]
if len(eligible)>=10:
 d.loc[eligible.nlargest(int(np.ceil(.1*len(eligible))),'elevated_activity_probability').index,'forecast_watch']=True
d['priority']=np.select([d.observed_escalation,d.forecast_watch,~d.history_sufficient],['observed_escalation','forecast_watch','insufficient_history'],default='routine_observed')
d['priority_order']=d.priority.map({'observed_escalation':0,'forecast_watch':1,'routine_observed':2,'insufficient_history':3})
d=d.sort_values(['priority_order','elevated_activity_probability','observed_change_mw'],ascending=[True,False,False])
props=['cell_id','priority','forecast_watch','observed_escalation','frp_median','prior_median_7','observed_change_mw','prior_count','detections','high_conf_share','forecast_median_mw','interval_low_mw','interval_high_mw','elevated_activity_probability','snpp_aux_candidate_mw','nearest_field_km','nearest_field_id','nearest_field_name','registry_context','nearest_annual_flare_km','annual_flare_year','annual_flare_reference_id','annual_flare_million_m3']
rows=json.loads(d.reindex(columns=props+['longitude','latitude']).to_json(orient='records'));features=[]
for r in rows:
 lon=r.pop('longitude');lat=r.pop('latitude');r['observation_date']=str(origin.date());r['forecast_date']=summary['forecast_date'];r['forecast_status']='provisional_conditional' if r.get('forecast_median_mw') is not None else 'unavailable';r['region']='permian';r['registry_caveat']='Nearest centroid is not a facility attribution; registry snapshot not proof of completeness.'
 features.append({'type':'Feature','geometry':{'type':'Point','coordinates':[lon,lat]},'properties':r})
out={'type':'FeatureCollection','features':features}
(R/'inspection_queue.geojson').write_text(json.dumps(out,indent=2)+'\n')
status={'origin_date':str(origin.date()),'cells':len(d),'priority_counts':d.priority.value_counts().to_dict(),'generated_at_utc':summary['generated_at_utc'],'source':'NASA NOAA20/21 FIRMS; GEM field centroid context; annual flare estimates; provisional adaptive models','warning':'Observed escalation and forecast watch are investigation leads, not verified flare or legal violation. No detection means no observation, not safe. Annual volume is separate from MW. Watch is a top-decile ranking, not an absolute hazard score.'}
(R/'inspection_queue_summary.json').write_text(json.dumps(status,indent=2)+'\n');print(json.dumps(status,indent=2))
