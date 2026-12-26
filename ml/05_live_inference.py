"""Score actual NRT observations; preserve the frozen 2025 research benchmark."""
from pathlib import Path
import json
import numpy as np,pandas as pd,joblib,torch
from torch import nn
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1]; P=ROOT/'data/processed'; R=ROOT/'reports'; M=ROOT/'models'
today=pd.Timestamp.now(tz='UTC').tz_localize(None).normalize()
files=sorted((ROOT/'data/raw/firms').glob('*_NRT_*.csv'))
frames=[]
for p in files:
 d=pd.read_csv(p,dtype={'acq_time':'string'});d['source_file']=p.name;frames.append(d)
f=pd.concat(frames,ignore_index=True);f['acq_time']=f.acq_time.str.zfill(4)
f['observed_utc']=pd.to_datetime(f.acq_date+' '+f.acq_time,format='%Y-%m-%d %H%M',utc=True,errors='coerce')
for c in ['frp','latitude','longitude']:f[c]=pd.to_numeric(f[c],errors='coerce')
f=f[f.observed_utc.notna()&f.frp.ge(0)&f.latitude.between(31,33)&f.longitude.between(-104,-102)].drop_duplicates(['satellite','acq_date','acq_time','latitude','longitude'],keep='last').copy()
f['date']=f.observed_utc.dt.tz_localize(None).dt.normalize()
f=f[f.date.between(today-pd.Timedelta(days=60),today)].copy()
if f.empty:raise SystemExit('No recent usable detections; live status unavailable.')
t=Transformer.from_crs(4326,32613,always_xy=True); inv=Transformer.from_crs(32613,4326,always_xy=True)
x,y=t.transform(f.longitude.to_numpy(),f.latitude.to_numpy());f['grid_x']=(x//1000).astype(int);f['grid_y']=(y//1000).astype(int);f['cell_id']=f.grid_x.astype(str)+'_'+f.grid_y.astype(str);f['night']=f.daynight.eq('N').astype(int)
d=f.groupby(['cell_id','date'],as_index=False).agg(grid_x=('grid_x','first'),grid_y=('grid_y','first'),frp_median=('frp','median'),frp_max=('frp','max'),detections=('frp','size'),night_share=('night','mean')).sort_values(['cell_id','date'])
g=d.groupby('cell_id');d['prior_count']=g.cumcount();d['prior_median_14']=g.frp_median.transform(lambda x:x.shift(1).rolling(14,min_periods=5).median());d['days_since_prev']=(d.date-g.date.shift()).dt.days
d['rolling_median_7']=g.frp_median.transform(lambda x:x.rolling(7,min_periods=5).median());d['lon'],d['lat']=inv.transform(d.grid_x*1000+500,d.grid_y*1000+500)
d['provisional_day']=d.date.eq(today);d['score_available']=d.prior_median_14.notna()&~d.provisional_day
d['next_day_conditional_median_mw']=d.rolling_median_7.where(d.score_available);d['forecast_target_date']=d.date+pd.Timedelta(days=1)
m=d.score_available
for c in ['Historical_log_ratio','IsolationForest','DenoisingAutoencoder']:d[c]=np.nan
if m.any():
 a=d.loc[m];med=a.frp_median.to_numpy();mx=a.frp_max.to_numpy();base=a.prior_median_14.to_numpy()
 X=np.column_stack([np.log1p(med),np.log1p(mx),np.log1p(a.detections),np.log1p(med)-np.log1p(base),np.log1p(mx)-np.log1p(med),np.log1p(base),np.log1p(a.days_since_prev),a.night_share])
 d.loc[m,'Historical_log_ratio']=X[:,3]
 iso=joblib.load(M/'isolation_forest.joblib');z=iso['scaler'].transform(X).astype(np.float32);d.loc[m,'IsolationForest']=-iso['model'].score_samples(z)
 ckpt=torch.load(M/'anomaly_autoencoder.pt',map_location='cpu',weights_only=True);n=ckpt['input_dim']
 net=nn.Sequential(nn.Linear(n,32),nn.LayerNorm(32),nn.GELU(),nn.Linear(32,12),nn.GELU(),nn.Linear(12,3),nn.Linear(3,12),nn.GELU(),nn.Linear(12,32),nn.GELU(),nn.Linear(32,n));net.load_state_dict(ckpt['state_dict']);net.eval()
 with torch.no_grad():q=torch.from_numpy(z);d.loc[m,'DenoisingAutoencoder']=((net(q)-q)**2).mean(dim=1).numpy()
th=json.loads((M/'anomaly-thresholds.json').read_text())
for c,k in th.items():d[c+'_flag']=(d[c]>=k).astype('boolean').where(m)
d['priority_flag']=d['Historical_log_ratio_flag']
d['data_status']=np.select([d.provisional_day,d.score_available],['partial_utc_day','scored_exploratory'],default='insufficient_observed_history')
f.to_parquet(P/'live_thermal_observations.parquet',index=False);d.to_parquet(P/'live_daily_scores.parquet',index=False)
last=today-pd.Timedelta(days=1);q=d[d.date.eq(last)]; flags=q[q.priority_flag.fillna(False)]
def summarize(date):
 a=d[d.date.eq(date)];return {'date':str(date.date()),'observations':int(a.detections.sum()),'cells':len(a),'scored':int(a.score_available.sum()),'priority_flags':int(a.priority_flag.sum()),'unscored':int((~a.score_available).sum())}
report={'generated_at_utc':pd.Timestamp.now(tz='UTC').isoformat(),'source':'NASA FIRMS VIIRS NOAA-20/21 NRT','files':len(files),'unique_recent_detections':len(f),'observed_dates':[str(f.date.min().date()),str(f.date.max().date())],'observed_days':int(f.date.nunique()),'current_utc_day':summarize(today),'previous_utc_day':summarize(last),'total_scored_cell_days':int(m.sum()),'top_previous_day_review_leads':json.loads(flags.nlargest(10,'Historical_log_ratio')[['cell_id','lon','lat','frp_median','prior_median_14','prior_count','Historical_log_ratio','IsolationForest_flag','DenoisingAutoencoder_flag']].to_json(orient='records')),'limitations':'NRT domain shift from 2025 standard training; thresholds exploratory, not validated for live data. Partial UTC day unscored. No detection means unknown. Conditional next-day FRP estimate only, not a forecast of occurrence or emissions. No verified anomaly labels.'}
(R/'live-inference.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
