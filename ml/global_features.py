"""Build expanded standard-product archive features. Frozen earlier pipeline remains untouched."""
from pathlib import Path
import numpy as np,pandas as pd,json,argparse
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1];RAW=ROOT/'data/raw';P=ROOT/'data/processed';R=ROOT/'reports'
parser=argparse.ArgumentParser();parser.add_argument('--region',required=True);parser.add_argument('--group',choices=['train','fresh_holdout','live'],required=True);a=parser.parse_args()
cfg=json.loads((ROOT/'scripts/global_regions.json').read_text());region=({'permian':{'bbox':[-104,31,-102,33],'epsg':32613},**cfg['train'],**cfg['fresh_holdout']} if a.group=='live' else cfg[a.group])[a.region];bbox,epsg=region['bbox'],region['epsg'];a.tag=('global_live_' if a.group=='live' else 'global_')+a.region
paths=sorted((RAW/'global_regions'/a.group/a.region).glob('*_NRT_*.csv' if a.group=='live' else '*_SP_*.csv'))
if not paths:raise SystemExit('No validated source files')
frames=[]
for p in paths:
 d=pd.read_csv(p,dtype={'acq_time':'string'});d['source_file']=p.name;frames.append(d)
f=pd.concat(frames,ignore_index=True);raw=len(f);f['acq_time']=f.acq_time.str.zfill(4)
f['observed_utc']=pd.to_datetime(f.acq_date+' '+f.acq_time,format='%Y-%m-%d %H%M',utc=True,errors='coerce')
for c in ['frp','latitude','longitude','scan','track','bright_ti4','bright_ti5']:f[c]=pd.to_numeric(f[c],errors='coerce')
f=f[f.observed_utc.notna()&f.frp.ge(0)&f.latitude.between(bbox[1],bbox[3])&f.longitude.between(bbox[0],bbox[2])].drop_duplicates(['satellite','acq_date','acq_time','latitude','longitude']).copy()
f['date']=f.observed_utc.dt.tz_localize(None).dt.normalize()
t=Transformer.from_crs(4326,epsg,always_xy=True);x,y=t.transform(f.longitude.to_numpy(),f.latitude.to_numpy());f['grid_x']=(x//1000).astype(int);f['grid_y']=(y//1000).astype(int);f['cell_id']=f.grid_x.astype(str)+'_'+f.grid_y.astype(str)
f['night']=f.daynight.eq('N').astype(int);f['high_conf']=f.confidence.eq('h').astype(int);f['sensor_family']=f.source_file.str.startswith('VIIRS_SNPP').astype(int); f['cell_id']=f.cell_id+np.where(f.sensor_family.eq(1),'_SNPP','');f['n20']=f.satellite.eq('N20').astype(int);f['n21']=f.satellite.eq('N21').astype(int)
d=f.groupby(['cell_id','date'],as_index=False).agg(grid_x=('grid_x','first'),grid_y=('grid_y','first'),frp_median=('frp','median'),frp_max=('frp','max'),frp_mean=('frp','mean'),detections=('frp','size'),night_share=('night','mean'),high_conf_share=('high_conf','mean'),sensor_count=('satellite','nunique'),frp_std=('frp','std'),sensor_family=('sensor_family','first'),n20_share=('n20','mean'),n21_share=('n21','mean'),scan_median=('scan','median'),track_median=('track','median'),ti4_median=('bright_ti4','median'),ti5_median=('bright_ti5','median')).sort_values(['cell_id','date']).reset_index(drop=True)
g=d.groupby('cell_id',sort=False)
d['prior_count']=g.cumcount();d['target_date']=g.date.shift(-1);d['target_next_day_frp']=g.frp_median.shift(-1);d.loc[(d.target_date-d.date).dt.days.ne(1),'target_next_day_frp']=np.nan;d['days_since_prev']=(d.date-g.date.shift()).dt.days
for i in range(1,15):
 for c in ['frp_median','detections','frp_max']:
  d[f'{c}_lag{i}']=g[c].shift(i)
 d[f'days_ago{i}']=(d.date-g.date.shift(i)).dt.days
for w in (3,7,14,30):
 for typ in ('mean','median','std','max','min'):
  d[f'rolling_{typ}_{w}']=g.frp_median.transform(lambda x:getattr(x.rolling(w,min_periods=1),typ)())
 d[f'prior_median_{w}']=g.frp_median.transform(lambda x:x.shift().rolling(w,min_periods=1).median())
 d[f'rolling_count_{w}']=g.detections.transform(lambda x:x.rolling(w,min_periods=1).mean())
d['expanding_median']=g.frp_median.transform(lambda x:x.expanding().median())
d['expanding_mean']=g.frp_median.transform(lambda x:x.expanding().mean())
d['ewm_median_proxy']=g.frp_median.transform(lambda x:x.ewm(span=5,adjust=False).mean())
d['log_change_1']=np.log1p(d.frp_median)-np.log1p(d.frp_median_lag1)
d['log_change_7']=np.log1p(d.frp_median)-np.log1p(d.prior_median_7)
d['year_sin']=np.sin(2*np.pi*d.date.dt.dayofyear/365.25);d['year_cos']=np.cos(2*np.pi*d.date.dt.dayofyear/365.25)
# Same completed UTC day neighbours, available at forecast cutoff. Missing neighbours are explicitly count=0, not zero FRP.
# Shift nearby observations onto candidate anchor coordinates and aggregate matched neighbouring cells.
d['thermal_band_difference']=d.ti4_median-d.ti5_median
base=d[['date','grid_x','grid_y','sensor_family','frp_median','detections']].copy()
neighbors=[]
for dx,dy in [(a,b) for a in range(-1,2) for b in range(-1,2) if (a,b)!=(0,0)]:
 n=base.copy();n['grid_x']+=dx;n['grid_y']+=dy;neighbors.append(n)
near=pd.concat(neighbors,ignore_index=True).groupby(['date','grid_x','grid_y','sensor_family'],as_index=False).agg(neighbor_observed_cells=('frp_median','size'),neighbor_median_frp=('frp_median','median'),neighbor_max_frp=('frp_median','max'),neighbor_detection_count=('detections','sum'))
d=d.merge(near,on=['date','grid_x','grid_y','sensor_family'],how='left',validate='one_to_one')
d['neighbor_observed_cells']=d.neighbor_observed_cells.fillna(0);d['neighbor_detection_count']=d.neighbor_detection_count.fillna(0)
d=d.sort_values(['cell_id','date']).reset_index(drop=True)
# Explicit assertions of target and origin; features exclude target columns, no future aggregate.
l=d[d.target_next_day_frp.notna()]
assert (l.target_date-l.date).dt.days.eq(1).all()
assert not d.duplicated(['cell_id','date']).any()
counts={'train':int(l.target_date.lt('2025-09-01').sum()),'validation':int(l.target_date.between('2025-09-01','2025-10-31').sum()),'retrospective_2025':int(l.target_date.between('2025-11-01','2025-12-31').sum()),'independent_2026':int(l.target_date.between('2026-01-01','2026-03-31').sum())}
d.to_parquet(P/(a.tag+'_daily_features.parquet'),index=False)
report={'raw_rows':raw,'valid_unique':len(f),'files':len(paths),'range':[str(f.date.min().date()),str(f.date.max().date())],'daily_rows':len(d),'cells':d.cell_id.nunique(),'by_year':f.date.dt.year.value_counts().sort_index().to_dict(),'target_pairs':counts,'rows_by_sensor_family':d.sensor_family.value_counts().to_dict(),'features':'Current and prior observed cell data; same completed day neighbor summaries. No gas/registry variables used, no interpolated no-detection labels. Next-day target requires detections both days.'}
(R/'feature_audits').mkdir(parents=True, exist_ok=True)
(R/'feature_audits'/(a.tag+'-feature-audit.json')).write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
