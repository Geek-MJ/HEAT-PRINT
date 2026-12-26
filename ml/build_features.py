"""Stable 1 km projected grid, historical flare candidate matching and leakage-safe temporal features."""
from pathlib import Path
import pandas as pd,numpy as np,json
from pyproj import Transformer
from scipy.spatial import cKDTree
from sklearn.cluster import DBSCAN
import matplotlib;matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]; P=ROOT/'data/processed'; R=ROOT/'reports'; R.mkdir(exist_ok=True)
f=pd.read_parquet(P/'thermal_observations.parquet'); w=pd.read_parquet(P/'annual_flare_estimates.parquet'); gem=pd.read_parquet(P/'industrial_fields.parquet')
transform=Transformer.from_crs('EPSG:4326','EPSG:32613',always_xy=True); inverse=Transformer.from_crs('EPSG:32613','EPSG:4326',always_xy=True)
def xy(lon,lat):return np.column_stack(transform.transform(np.asarray(lon,dtype=float),np.asarray(lat,dtype=float)))
def near(df,coords,lon,lat):
 tree=cKDTree(xy(df[lon],df[lat])); d,idx=tree.query(coords,k=2); return d,idx
# World Bank records are retrospective annual estimates. Only positive observations dated prior to 2025 are used as candidate context.
prior=w[(w.Year<=2024)&(w.BCM>0)&w.lon.between(-104.1,-101.9)&w.lat.between(30.9,33.1)].sort_values(['Year','id']); prior=prior.drop_duplicates('id',keep='last').reset_index(drop=True)
coords=xy(f.longitude,f.latitude); d,idx=near(prior,coords,'lon','lat'); f['flare_candidate_id']=prior.id.iloc[idx[:,0]].to_numpy(); f['flare_distance_m']=d[:,0];f['second_flare_distance_m']=d[:,1];f['flare_match_status']=np.select([(d[:,0]<=750)&((d[:,1]-d[:,0])>=250),d[:,0]<=750],['near_single_candidate','ambiguous_near_candidates'],default='no_candidate_within_750m');
# GEM is a current registry; only displayed for investigations, not input to temporal learning.
g=gem[gem.Longitude.between(-105,-101)&gem.Latitude.between(30,34)].reset_index(drop=True); gd,gi=near(g,coords,'Longitude','Latitude');f['nearest_field_id']=g['Unit ID'].iloc[gi[:,0]].to_numpy();f['field_centroid_distance_m']=gd[:,0];f['nearest_field_location_accuracy']=g['Location accuracy'].iloc[gi[:,0]].to_numpy()
f['grid_x']=(coords[:,0]//1000).astype(int); f['grid_y']=(coords[:,1]//1000).astype(int);f['cell_id']=f.grid_x.astype(str)+'_'+f.grid_y.astype(str);f['date']=f.observed_utc.dt.tz_convert(None).dt.normalize();f['night']=f.daynight.eq('N').astype(int);f['high_conf']=f.confidence.eq('h').astype(int)
f.to_parquet(P/'thermal_enriched.parquet',index=False)
# Training source only standard quality; date range limited to archived 2024-12 + 2025.
s=f[f.quality_product.eq('standard')]; daily=s.groupby(['cell_id','date'],as_index=False).agg(grid_x=('grid_x','first'),grid_y=('grid_y','first'),frp_median=('frp','median'),frp_max=('frp','max'),frp_mean=('frp','mean'),detections=('frp','size'),night_share=('night','mean'),high_conf_share=('high_conf','mean'),nearest_flare_m=('flare_distance_m','min'))
daily=daily.sort_values(['cell_id','date']).reset_index(drop=True); group=daily.groupby('cell_id',sort=False); daily['prior_count']=group.cumcount();daily['target_date']=group.date.shift(-1);daily['target_next_day_frp']=group.frp_median.shift(-1); gap=(daily.target_date-daily.date).dt.days;daily.loc[gap.ne(1),'target_next_day_frp']=np.nan;daily['days_since_prev']=(daily.date-group.date.shift(1)).dt.days
for lag in range(1,7):
 for col in ['frp_median','detections']:
  daily[f'{col}_lag{lag}']=group[col].shift(lag)
 daily[f'days_ago{lag}']=(daily.date-group.date.shift(lag)).dt.days
for window in [3,7,14]:
 daily[f'rolling_median_{window}']=group.frp_median.transform(lambda x:x.rolling(window,min_periods=1).median());daily[f'rolling_mean_{window}']=group.frp_median.transform(lambda x:x.rolling(window,min_periods=1).mean());daily[f'prior_median_{window}']=group.frp_median.transform(lambda x:x.shift(1).rolling(window,min_periods=3).median())
daily['year_sin']=np.sin(2*np.pi*daily.date.dt.dayofyear/365.25);daily['year_cos']=np.cos(2*np.pi*daily.date.dt.dayofyear/365.25);daily['lon'],daily['lat']=inverse.transform(daily.grid_x*1000+500,daily.grid_y*1000+500)
# All features on row date t. Only next-calendar-day conditional on an observed detection is the regression target.
daily.to_parquet(P/'daily_cell_features.parquet',index=False)
q=daily[daily.target_next_day_frp.notna() & daily.date.dt.year.eq(2025)].copy(); splits={'train':q.target_date.lt('2025-09-01'),'validation':q.target_date.ge('2025-09-01')&q.target_date.lt('2025-11-01'),'test':q.target_date.ge('2025-11-01')&q.target_date.lt('2026-01-01')}; counts={k:int(v.sum()) for k,v in splits.items()}
# Cluster historical detections independently for descriptive map, not future-prediction training input.
# Limit to 2025 standard records, use 750m radius and five detections; recurrent days also required for priority.
c=s[s.date.dt.year.eq(2025)].copy(); ccoords=xy(c.longitude,c.latitude); c['cluster_id']=DBSCAN(eps=750,min_samples=5,n_jobs=2).fit_predict(ccoords); c.to_parquet(P/'historical_clusters_2025.parquet',index=False)
clusters=c[c.cluster_id.ge(0)].groupby('cluster_id',as_index=False).agg(latitude=('latitude','median'),longitude=('longitude','median'),observations=('frp','size'),distinct_days=('date','nunique'),median_frp_mw=('frp','median'),max_frp_mw=('frp','max'),median_nearest_flare_m=('flare_distance_m','median'),unmatched_share=('flare_match_status',lambda x:x.eq('no_candidate_within_750m').mean()));clusters['persistent_unmatched_candidate']=(clusters.distinct_days>=5)&(clusters.unmatched_share>=.8); clusters.to_parquet(P/'cluster_summary_2025.parquet',index=False)
report={'grid':'EPSG:32613, 1km approximate grid cells (not facility boundaries)','records':len(f),'candidate_match_counts':f.flare_match_status.value_counts().to_dict(),'daily_cells':len(daily),'unique_cells':daily.cell_id.nunique(),'forecast_label_rows_2025':len(q),'split_rows':counts,'split_target_dates':{k:[str(q.loc[v,'target_date'].min().date()),str(q.loc[v,'target_date'].max().date())] for k,v in splits.items() if v.any()},'descriptive_clusters':len(clusters),'persistent_unmatched_candidates':int(clusters.persistent_unmatched_candidate.sum()),'limitations':'No satellite coverage masks for FIRMS detections. No-detection is unknown, not zero; forecast only observed next-day median FRP conditional on detections. World Bank source is retrospective; candidate filter uses historical positive volume only. GEM current registry is display context only. Unmatched cluster is not an undisclosed factory or verified flare.'}
(R/'feature_audits').mkdir(parents=True, exist_ok=True)
(R/'feature_audits'/'feature-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2),flush=True)
fig,ax=plt.subplots(figsize=(11,6)); ax.scatter(c.longitude,c.latitude,s=3,c=np.log1p(c.frp),cmap='inferno',alpha=.5);ax.scatter(prior.lon,prior.lat,s=5,facecolors='none',edgecolors='#2476b9',linewidths=.3,label='Historical World Bank flare candidates');ax.set(xlabel='Longitude',ylabel='Latitude',title='2025 thermal detections and historical flare locations — pilot region');ax.legend(loc='lower left');fig.tight_layout();fig.savefig(R/'pilot-thermal-map.png',dpi=180);plt.close(fig)
