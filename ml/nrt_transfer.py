"""Frozen model transfer check on independent 2026 NRT observations; no refitting."""
from pathlib import Path
import json,numpy as np,pandas as pd,joblib,torch
from neural import TemporalFusionGRU,TemporalFusionLSTM
from sklearn.metrics import mean_absolute_error,root_mean_squared_error
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';M=ROOT/'models';R=ROOT/'reports'
f=pd.read_parquet(P/'live_thermal_observations.parquet');today=pd.Timestamp.now(tz='UTC').tz_localize(None).normalize();f=f[f.date.lt(today)].copy();f['high_conf']=f.confidence.eq('h').astype(int)
d=f.groupby(['cell_id','date'],as_index=False).agg(grid_x=('grid_x','first'),grid_y=('grid_y','first'),frp_median=('frp','median'),frp_max=('frp','max'),frp_mean=('frp','mean'),detections=('frp','size'),night_share=('night','mean'),high_conf_share=('high_conf','mean')).sort_values(['cell_id','date']).reset_index(drop=True)
g=d.groupby('cell_id');d['prior_count']=g.cumcount();d['target_date']=g.date.shift(-1);d['target_next_day_frp']=g.frp_median.shift(-1);d['days_since_prev']=(d.date-g.date.shift()).dt.days
for i in range(1,7):
 for c in ['frp_median','detections']:d[f'{c}_lag{i}']=g[c].shift(i)
 d[f'days_ago{i}']=(d.date-g.date.shift(i)).dt.days
for w in (3,7,14):
 for typ in ('mean','median'):d[f'rolling_{typ}_{w}']=g.frp_median.transform(lambda x:getattr(x.rolling(w,min_periods=1),typ)())
d['year_sin']=np.sin(2*np.pi*d.date.dt.dayofyear/365.25);d['year_cos']=np.cos(2*np.pi*d.date.dt.dayofyear/365.25)
d=d.copy().reset_index(drop=True); paired=(d.target_date-d.date).dt.days.eq(1).to_numpy()
if not paired.any():raise SystemExit('No paired completed days.')
y=d.target_next_day_frp.to_numpy(float);features=json.loads((M/'forecast-selection.json').read_text())['features'];X=d[features].astype(float)
def back(x):return np.maximum(np.expm1(np.clip(x,0,9)),0)
pred={'Persistence':d.frp_median.to_numpy(),'Rolling median 7':d.rolling_median_7.to_numpy()}
for n in ('ridge','histgradientboosting','randomforest'):pred[n]=back(joblib.load(M/(n+'.joblib')).predict(X))
seq=np.zeros((len(d),7,4),np.float32)
for pos,lag in enumerate(range(6,-1,-1)):
 frp=d.frp_median if lag==0 else d[f'frp_median_lag{lag}'];count=d.detections if lag==0 else d[f'detections_lag{lag}'];days=pd.Series(0,index=d.index) if lag==0 else d[f'days_ago{lag}'];seq[:,pos,0]=np.log1p(frp.fillna(0));seq[:,pos,1]=np.log1p(count.fillna(0));seq[:,pos,2]=np.log1p(days.fillna(0));seq[:,pos,3]=frp.notna()
for name,cls in [('gru',TemporalFusionGRU),('lstm',TemporalFusionLSTM)]:
 pre=joblib.load(M/(name+'_preprocessor.joblib'));xa=pre['scaler'].transform(pre['imputer'].transform(X)).astype(np.float32);ckpt=torch.load(M/('temporal_'+name+'.pt'),map_location='cpu',weights_only=True);net=cls(ckpt['n_features'],hidden=ckpt['hidden']);net.load_state_dict(ckpt['state_dict']);net.eval()
 with torch.no_grad():pred[name]=back(net(torch.from_numpy(seq),torch.from_numpy(xa)).numpy())
report={'status':'Independent 2026 NRT transfer check, frozen 2025 standard-product models; no refitting or selection from this evaluation','paired_examples':int(paired.sum()),'target_dates':[str(d.loc[paired,'target_date'].min().date()),str(d.loc[paired,'target_date'].max().date())],'metrics':{n:{'mae_mw':float(mean_absolute_error(y[paired],v[paired])),'rmse_mw':float(root_mean_squared_error(y[paired],v[paired]))} for n,v in pred.items()},'limitations':'Conditional on detection both dates, sparse histories, product and time domain shift. Not gas volume or event occurrence.'}
(R/'nrt-transfer-benchmark.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))

# Serve only completed-day forecasts supported by >=5 earlier observed days.
out=d.loc[d.prior_count.ge(5),['cell_id','date','grid_x','grid_y','prior_count']].copy();out['forecast_target_date']=out.date+pd.Timedelta(days=1);out['rolling_reference_mw']=pred['Rolling median 7'][out.index];out['experimental_rf_mw']=pred['randomforest'][out.index];out['experimental_gru_mw']=pred['gru'][out.index];out['experimental_lstm_mw']=pred['lstm'][out.index];out['status']='conditional_on_next_day_detection';out.to_parquet(P/'live_conditional_forecasts.parquet',index=False); print('Forecast rows:',len(out),'latest completed day:',len(out[out.date.eq(today-pd.Timedelta(days=1))]))
