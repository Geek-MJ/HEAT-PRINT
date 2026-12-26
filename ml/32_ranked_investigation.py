"""Active regional V2 risk ranking. Preserves V1 evidence-first triage over real near-real-time observations.
No accusation, no source attribution, and no fabricated no-detection labels.
"""
from pathlib import Path
import json,re,numpy as np,pandas as pd
from sklearn.neighbors import BallTree
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';OUT=P/'investigation_export';(OUT/'cases').mkdir(parents=True,exist_ok=True)
cfg=json.loads((ROOT/'scripts/global_regions.json').read_text())
regions={'permian':{'bbox':[-104,31,-102,33],'epsg':32613},**cfg['train'],**cfg['fresh_holdout']}
live_status=json.loads((R/'global-live-summary.json').read_text());origin=pd.Timestamp(live_status['origin_date'])
from active_risk import upgrade,LABELS
live=upgrade(pd.read_parquet(P/'global_live_forecasts.parquet'),regions,origin)
pilot_forecasts=pd.read_parquet(P/'live_intelligence_forecasts.parquet').set_index('cell_id')
pilot_bench=json.loads((R/'final-holdout-benchmark.json').read_text())
global_bench=json.loads((R/'global-engine-benchmark.json').read_text())
fields=pd.read_parquet(P/'industrial_fields.parquet');annual=pd.read_parquet(P/'annual_flare_estimates.parquet')
annual['Year']=pd.to_numeric(annual.Year,errors='coerce');latest_year=int(annual.Year.max())
def catalog_tree(d,lat,lon):
 d=d.copy();d[lat]=pd.to_numeric(d[lat],errors='coerce');d[lon]=pd.to_numeric(d[lon],errors='coerce')
 d=d[d[lat].between(-90,90)&d[lon].between(-180,180)].reset_index(drop=True)
 return d,BallTree(np.radians(d[[lat,lon]].to_numpy()),metric='haversine')
allcat,alltree=catalog_tree(annual,'lat','lon');newcat,newtree=catalog_tree(annual[annual.Year.eq(latest_year)],'lat','lon');fc,ft=catalog_tree(fields,'Latitude','Longitude')
def clean(obj):
 if isinstance(obj,dict):return {str(k):clean(v) for k,v in obj.items()}
 if isinstance(obj,(list,tuple)):return [clean(v) for v in obj]
 if isinstance(obj,(np.integer,)):return int(obj)
 if isinstance(obj,(np.floating,float)):return float(obj) if np.isfinite(obj) else None
 if isinstance(obj,(np.bool_,bool)):return bool(obj)
 if isinstance(obj,(pd.Timestamp,)):return obj.isoformat()
 if obj is None or pd.isna(obj):return None
 return obj
def dump(p,v):p.write_text(json.dumps(clean(v),indent=2,allow_nan=False)+'\n')
def raw_region(name,region):
 parts=[]
 for p in sorted((ROOT/'data/raw/global_regions/live'/name).glob('*_NRT_*.csv')):
  x=pd.read_csv(p,dtype={'acq_time':'string'});x['source_file']=p.name;parts.append(x)
 if not parts:return pd.DataFrame()
 f=pd.concat(parts,ignore_index=True);f['acq_time']=f.acq_time.str.zfill(4)
 f['observed_utc']=pd.to_datetime(f.acq_date+' '+f.acq_time,format='%Y-%m-%d %H%M',utc=True,errors='coerce')
 for c in ['frp','latitude','longitude']:f[c]=pd.to_numeric(f[c],errors='coerce')
 b=region['bbox'];f=f[f.observed_utc.notna()&f.frp.ge(0)&f.latitude.between(b[1],b[3])&f.longitude.between(b[0],b[2])].drop_duplicates(['satellite','acq_date','acq_time','latitude','longitude']).copy()
 f['date']=f.observed_utc.dt.tz_localize(None).dt.normalize();f=f[f.date.between(origin-pd.Timedelta(days=29),origin)].copy()
 if not len(f):return f
 x,y=Transformer.from_crs(4326,region['epsg'],always_xy=True).transform(f.longitude.to_numpy(),f.latitude.to_numpy());f['cell_id']=(x//1000).astype(int).astype(str)
 f['cell_id']=pd.Series(f['cell_id'],index=f.index)+'_'+pd.Series((y//1000).astype(int).astype(str),index=f.index)+np.where(f.source_file.str.startswith('VIIRS_SNPP'),'_SNPP','')
 coords=np.radians(f[['latitude','longitude']].to_numpy())
 for prefix,tree in [('latest_flare',newtree),('historic_flare',alltree)]:
  dist,ix=tree.query(coords,k=1);f[prefix+'_distance_m']=dist[:,0]*6371008.8;f[prefix+'_index']=ix[:,0]
 return f
def passes(f):
 if not len(f):return 0
 count=0
 for _,g in f.groupby('satellite'):
  ts=g.observed_utc.sort_values();count+=1+int(ts.diff().dt.total_seconds().ge(45*60).sum())
 return count
def context_for(name,day):
 d=ROOT/'data/raw/copernicus/region_context'/name/day
 return [] if not d.exists() else list(d.glob('*/status.json'))
def case_context(name,day,lon,lat):
 for p in context_for(name,day):
  x=json.loads(p.read_text());point=x.get('point',[])
  if len(point)==2 and abs(point[0]-lon)<.001 and abs(point[1]-lat)<.001:
   import rasterio
   coverage={}
   for raster in p.parent.glob('*.tif'):
    try:
     with rasterio.open(raster) as ds:
      mask=ds.read(ds.count)>0;record={'valid_mask_fraction':float(mask.mean()),'pixels':int(mask.size)}
      if raster.stem=='s2' and ds.count>=8:
       scl=ds.read(7);record['cloud_shadow_snow_or_cloud_fraction_of_valid']=float(np.isin(scl[mask],[3,8,9,10,11]).mean()) if mask.any() else None
      coverage[raster.stem]=record
    except Exception:coverage[raster.stem]={'status':'unable_to_validate'}
   return {'status':'cached','metadata_path':str(p.relative_to(ROOT)),'layers':x.get('results',{}),'validated_pixel_coverage':coverage,'coverage_note':'Download status alone is not valid-pixel or cloud-free coverage.'}
 return {'status':'not_requested','request':{'region':name,'day':day,'lon':lon,'lat':lat}}
cases=[]
for name,region in regions.items():
 rr=live[live.region.eq(name)].copy()
 if not len(rr):continue
 raw=raw_region(name,region);h=pd.read_parquet(P/f'global_live_{name}_daily_features.parquet')
 if name=='permian':
  long=pd.read_parquet(P/'live_intelligence_daily_features.parquet')
  h=pd.concat([long[long.sensor_family.eq(0)],h[h.sensor_family.eq(1)]],ignore_index=True)
 # Risk watch rank calculated within region and source family; pilot uses local validated classifier.
 for i,r in rr.iterrows():
  if name=='permian' and r.source_family=='NOAA20/21 VIIRS' and r.cell_id in pilot_forecasts.index:
   pp=pilot_forecasts.loc[r.cell_id];rr.loc[i,'risk_probability']=pp.elevated_activity_probability;rr.loc[i,'forecast_median_mw']=pp.snpp_aux_candidate_mw
 for fam,g in rr.groupby('source_family'):
  eligible=g[g.risk_probability.notna()].sort_values(['risk_probability','cell_id'],ascending=[False,True]);n=len(eligible)
  ranks={k:i+1 for i,k in enumerate(eligible.cell_id)}
  for _,r in g.iterrows():
   cell=r.cell_id;hist=h[h.cell_id.eq(cell)&h.date.le(origin)].sort_values('date');cur=hist[hist.date.eq(origin)]
   if len(cur)!=1:continue
   c=cur.iloc[0];prior=hist[hist.date.lt(origin)];recent=prior[prior.date.ge(origin-pd.Timedelta(days=29))]
   px=raw[raw.cell_id.eq(cell)].copy() if len(raw) else pd.DataFrame()
   today=px[px.date.eq(origin)].copy() if len(px) else pd.DataFrame()
   recent_days=int(px.date.nunique()) if len(px) else 0
   prev_count=len(prior);ref=float(prior.tail(7).frp_median.median()) if prev_count else np.nan
   current=float(c.frp_median);delta=current-ref;ratio=current/ref if np.isfinite(ref) and ref>0 else np.nan
   prev_max=float(prior.frp_median.max()) if len(prior) else np.nan
   prev_q90=float(prior.frp_median.quantile(.9)) if len(prior) else np.nan
   currentpasses=passes(today)
   historical_escalations=int(((recent.frp_median>=2*recent.prior_median_7)&((recent.frp_median-recent.prior_median_7)>=1)&recent.prior_count.ge(5)).sum())
   sufficient=prev_count>=5;escalation=bool(sufficient and current>=2*ref and delta>=1)
   latest_dist=float(px.latest_flare_distance_m.min()) if len(px) else np.nan
   all_dist=float(px.historic_flare_distance_m.min()) if len(px) else np.nan
   related=bool(np.isfinite(all_dist) and all_dist<=375)
   unmatched=bool(np.isfinite(all_dist) and all_dist>375)
   persistent_unmatched=bool(unmatched and recent_days>=3 and sufficient)
   strong_unmatched=bool(persistent_unmatched and recent_days>=7 and all_dist>1000)
   # Corroboration: at least two separately timed satellite passes today, or an earlier elevated observed day.
   corroborated=currentpasses>=2 or historical_escalations>=1
   rank=ranks.get(cell);watch=bool(rank is not None and n>=10 and rank<=int(np.ceil(n*.1)))
   supports=[];cautions=[]
   if escalation:supports.append(f'Latest observed median {current:.2f} MW is {ratio:.2f}x the earlier seven-observation median ({ref:.2f} MW) and at least 1 MW higher.')
   if watch:supports.append(f'Conditional elevated-activity model rank {rank} of {n} eligible cells in this region and sensor family.')
   if persistent_unmatched:supports.append(f'Detected on {recent_days} distinct recent days; no annual flare-catalog location within 375 m of any recorded recent pixel.')
   elif unmatched:supports.append('No annual flare-catalog location within 375 m of the recorded recent pixels; incomplete catalog coverage remains possible.')
   if corroborated:supports.append(f'Corroboration: {currentpasses} approximate independent satellite passes today; {historical_escalations} earlier elevated observed days within 30 days.')
   if persistent_unmatched and not strong_unmatched:cautions.append('Persistent candidate is sensitive to distance/coverage assumptions: review-first requires at least seven observed days and over 1 km from every catalog point, unless an independently corroborated high-ranked escalation exists.')
   if related:cautions.append(f'A 2012–2025 catalog flare estimate is within {all_dist:.0f} m of at least one recent recorded pixel; source attribution is unverified.')
   if len(today)==1:cautions.append('Latest cell reading rests on a single detected pixel; it is not corroborated within that day.')
   if np.isfinite(prev_max) and current<=prev_max:cautions.append(f'An earlier observed day reached {prev_max:.2f} MW, at least as high as today.')
   if not sufficient:cautions.append('Fewer than five earlier observed days; no learned forecast should be trusted.')
   if not np.isfinite(all_dist):cautions.append('Raw pixel catalog proximity could not be calculated.')
   if len(today)==0:cautions.append('Latest raw pixel metadata unavailable in the bounded recent archive.')
   if strong_unmatched or (escalation and corroborated and watch):
    priority='review_first';reason='Persistent catalog-unmatched thermal observations' if strong_unmatched else 'Corroborated escalation and high conditional model rank';next_step='Inspect dated optical imagery and verify source records before any field inspection.'
   elif escalation or watch or unmatched:
    priority='watch';reason='Uncorroborated observed escalation' if escalation and not corroborated else 'Elevated forecast rank or catalog context warrants observation';next_step='Wait for another clear satellite pass and compare source records.'
   elif not sufficient:
    priority='insufficient_history';reason='Not enough earlier observed days';next_step='Acquire more observations before ranking.'
   else:
    priority='routine_observed';reason='No escalation or priority condition met';next_step='Continue monitoring; not a determination of safety.'
   nearest=None;histnear=None
   if len(px):
    q=px.loc[px.latest_flare_distance_m.idxmin()];v=newcat.iloc[int(q.latest_flare_index)]
    nearest={'distance_m':latest_dist,'catalog_id':v.id,'year':latest_year,'estimated_flared_volume_million_m3':v['Flaring Vol (million m3)'] if latest_dist<=375 else None,'pixel_observed_utc':q.observed_utc,'meaning':'Annual estimated flare volume, not daily measured emissions or verified source attribution.'}
    q=px.loc[px.historic_flare_distance_m.idxmin()];v=allcat.iloc[int(q.historic_flare_index)]
    histnear={'distance_m':all_dist,'catalog_id':v.id,'year':int(v.Year),'pixel_observed_utc':q.observed_utc}
   fd,fi=ft.query(np.radians([[r.latitude,r.longitude]]),k=1);frow=fc.iloc[int(fi[0,0])]
   field={'name':frow['Unit Name'],'id':frow['Unit ID'],'distance_km':float(fd[0,0]*6371.0088),'location_accuracy':frow['Location accuracy'],'meaning':'Nearest field centroid to cell center, not attribution.'}
   # Use selected model for the supported pilot and rolling reference elsewhere.
   pilot=bool(name=='permian' and fam=='NOAA20/21 VIIRS' and cell in pilot_forecasts.index)
   pred=float(r.forecast_median_mw) if pd.notna(r.forecast_median_mw) and sufficient else None
   p=float(r.risk_probability) if pd.notna(r.risk_probability) and sufficient else None
   if pilot and pred is not None:
    q=pilot_bench['historical_calibration_q90_mw'];low=max(0,pred-q);high=pred+q;emp=pilot_bench['final_empirical_coverage'];model='SNPP auxiliary trained TCN-attention/XGB; CatBoost risk (Permian NOAA pilot)'
   else:
    low=float(r.interval_low_mw) if pred is not None else None;high=float(r.interval_high_mw) if pred is not None else None;emp=None;model=LABELS[r.risk_version]
   timeline=[{'date':str(t.date.date()),'observed_median_mw':t.frp_median,'pixel_count':t.detections,'prior_reference_mw':t.prior_median_7} for t in hist.tail(120).itertuples()]
   pixels=[{'observed_utc':z.observed_utc,'latitude':z.latitude,'longitude':z.longitude,'satellite':z.satellite,'confidence':z.confidence,'frp_mw':z.frp,'source_file':z.source_file} for z in today.itertuples()]
   cid=re.sub(r'[^a-zA-Z0-9_-]','_',name+'__'+cell)
   this={'risk_model_version':('unavailable' if p is None else 'permian_catboost_v1' if pilot else r.risk_version),'case_id':cid,'region':name,'cell_id':cell,'source_family':fam,'latitude':r.latitude,'longitude':r.longitude,'observation_date':str(origin.date()),'generated_utc':live_status['generated_at_utc'],'priority':priority,'reason':reason,'next_step':next_step,'latest_observed_mw':current,'prior_7_observed_median_mw':ref,'prior_observation_days':prev_count,'historical_max_mw':prev_max,'historical_p90_mw':prev_q90,'recent_distinct_observed_days':recent_days,'today_pixel_count':len(today),'today_approx_pass_count':currentpasses,'earlier_escalated_days_30d':historical_escalations,'observed_escalation':escalation,'persistent_catalog_unmatched':persistent_unmatched,'strong_persistent_catalog_unmatched':strong_unmatched,'catalog_status':'near_catalog' if related else 'unmatched_recent_pixels' if unmatched else 'not_available','latest_catalog':nearest,'any_historical_catalog':histnear,'nearest_field':field,'risk_probability_conditional':p,'risk_rank_within_region_sensor':rank,'risk_eligible_count':n,'forecast':{'value_mw':pred,'target_date':r.forecast_date,'interval_low_mw':low,'interval_high_mw':high,'historical_interval_nominal':.9 if pred is not None else None,'pilot_holdout_empirical_coverage':emp,'model':model,'status':'retrospective_same_target_day_conditional' if pred is not None else 'unavailable','condition':'Only if thermal activity is detected on the target day; not a forecast of detection occurrence or flaring.'},'supports':supports,'cautions':cautions,'timeline':timeline,'latest_pixels':pixels,'satellite_context':case_context(name,str(origin.date()),float(r.longitude),float(r.latitude)),'limits':['No detection does not mean zero thermal activity.','A cell or nearest catalog record does not identify a source or prove a violation.','Risk is elevated observed thermal activity, not illegal activity or emissions.','Recent NRT may be revised; generated during target UTC day, not an earlier issued forecast.','Registry and annual catalog are incomplete snapshots; not contemporaneous historical ground truth.']}
   cases.append(clean(this))
order={'review_first':0,'watch':1,'routine_observed':2,'insufficient_history':3}
# Evidence tiers are global; risk is a secondary ordering, not a calibrated global probability comparison.
cases.sort(key=lambda c:(order[c['priority']],not c['persistent_catalog_unmatched'],-(c['risk_probability_conditional'] or 0),c['case_id']))
queue=[];features=[]
for i,c in enumerate(cases,1):
 c['queue_rank']=i;dump(OUT/'cases'/f"{c['case_id']}.json",c)
 row={k:c[k] for k in ['case_id','queue_rank','region','cell_id','source_family','risk_model_version','latitude','longitude','observation_date','priority','reason','latest_observed_mw','prior_7_observed_median_mw','prior_observation_days','today_pixel_count','today_approx_pass_count','catalog_status','persistent_catalog_unmatched','strong_persistent_catalog_unmatched','risk_probability_conditional','risk_rank_within_region_sensor','risk_eligible_count']}
 queue.append(row);props={k:v for k,v in row.items() if k not in ['latitude','longitude']};features.append({'type':'Feature','geometry':{'type':'Point','coordinates':[c['longitude'],c['latitude']]},'properties':props})
dump(OUT/'leads.json',queue);dump(OUT/'map.geojson',{'type':'FeatureCollection','features':features})
summary={'specification':'HEATPRINT autonomous evidence-first environmental investigation. Human verdict required.','origin_date':str(origin.date()),'generated_utc':live_status['generated_at_utc'],'cases':len(cases),'by_priority':pd.Series([x['priority'] for x in cases]).value_counts().to_dict(),'regions_observed':sorted(set(c['region'] for c in cases)),'regional_coverage':live_status['region_status'],'known_catalog_coverage':'2012–2025 annual flare estimate locations; 375 m candidate radius applied to actual recent pixels, not cell centers.','forecast_scope':'Conditional next-day observed median FRP; generated during target day; no detection or illegality prediction.'}
from active_risk import metadata
summary['risk_models']=pd.Series([x['risk_model_version'] for x in cases]).value_counts().to_dict()
metadata(OUT,summary)
dump(OUT/'summary.json',summary);print(json.dumps(summary,indent=2))
