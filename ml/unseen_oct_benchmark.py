"""One-time fresh NRT transfer check, independent of final reserved Apr–Sep test. No fitting."""
from pathlib import Path
import json,numpy as np,pandas as pd,joblib,torch
from sklearn.metrics import mean_absolute_error,root_mean_squared_error
from advanced_neural import TemporalResidualNet
ROOT=Path(__file__).resolve().parents[1];R=ROOT/'reports';P=ROOT/'data/processed';M=ROOT/'models'
result=R/'unseen-oct-2026-benchmark.json'
if result.exists():raise SystemExit('Existing evaluation preserved; no repeated selection on this set.')
d=pd.read_parquet(P/'unseen_oct_daily_features.parquet')
d=d[d.target_next_day_frp.notna()&d.sensor_family.eq(0)&d.date.ge('2026-10-01')&d.target_date.le('2026-10-24')].copy().reset_index(drop=True)
assert len(d)>0 and (d.target_date-d.date).dt.days.eq(1).all()
y=d.target_next_day_frp.to_numpy(float)
def back(v):return np.maximum(np.expm1(np.clip(v,0,9)),0)
b={'Persistence':'frp_median','Rolling median 7':'rolling_median_7','Rolling median 14':'rolling_median_14','Expanding median':'expanding_median'}
pred={n:d[c].to_numpy(float) for n,c in b.items()}
def load_family(tag,all_candidates):
 bench=json.loads((R/(tag+'-benchmark.json')).read_text());lock=bench['selection'];artifact=M/tag;X=d[lock['features']].astype(float);cache={}
 def predict(n):
  if n in cache:return cache[n]
  if n in b:return pred[n]
  if n=='Validation_blend':v=sum(w*predict(m) for w,m in zip(lock['blend_weights'],lock['blend_members']) if w>0)
  elif n=='HEATPRINT_TCN_attention':
   pre=joblib.load(artifact/'temporal_preprocessor.joblib');xx=pre['scaler'].transform(pre['imputer'].transform(X)).astype(np.float32)
   seq=np.zeros((len(d),14,5),np.float32)
   for pos,lag in enumerate(range(13,-1,-1)):
    frp=d.frp_median if lag==0 else d[f'frp_median_lag{lag}'];mx=d.frp_max if lag==0 else d[f'frp_max_lag{lag}'];ct=d.detections if lag==0 else d[f'detections_lag{lag}'];days=pd.Series(0,index=d.index) if lag==0 else d[f'days_ago{lag}']
    seq[:,pos,0]=np.log1p(frp.fillna(0));seq[:,pos,1]=np.log1p(mx.fillna(0));seq[:,pos,2]=np.log1p(ct.fillna(0));seq[:,pos,3]=np.log1p(days.fillna(0));seq[:,pos,4]=frp.notna()
   ckpt=torch.load(artifact/'temporal_residual.pt',map_location='cpu',weights_only=True);net=TemporalResidualNet(ckpt['n_features']);net.load_state_dict(ckpt['state_dict']);net.eval()
   with torch.no_grad():v=back(net(torch.from_numpy(seq),torch.from_numpy(xx),torch.tensor(np.log1p(d.rolling_median_7.to_numpy()),dtype=torch.float32)).numpy())
  else:
   obj=joblib.load(artifact/(n+'.joblib'));p=obj['model'].predict(X);v=back(p) if obj['log_target'] else np.maximum(p,0)
  cache[n]=v;return v
 names=[n for n in bench['models'] if n not in b] if all_candidates else [lock['selected']]
 for n in names:pred[tag+'/'+n]=predict(n)
 return tag+'/'+lock['selected']
frozen=load_family('noaa_full',True);recent=load_family('noaa_recent',False)
metrics={n:{'mae_mw':float(mean_absolute_error(y,v)),'rmse_mw':float(root_mean_squared_error(y,v)),'median_abs_error_mw':float(np.median(np.abs(y-v))),'p90_abs_error_mw':float(np.quantile(np.abs(y-v),.9))} for n,v in pred.items()}
base=pred['Rolling median 7'];v=pred[frozen];diff=np.abs(y-base)-np.abs(y-v);days=d.target_date.to_numpy();groups=[diff[days==day] for day in np.unique(days)];rng=np.random.default_rng(42);boot=[np.concatenate([groups[i] for i in rng.integers(0,len(groups),len(groups))]).mean() for _ in range(5000)]
out={'status':'Fresh, previously untested October 1–24 2026 NRT diagnostic; no refit or model selection. Separate April–September final test remains untouched. Standard history up to Sep 30 used as causal context, both origin and target in October NRT.','samples':len(d),'cells':d.cell_id.nunique(),'unique_target_days':len(groups),'target_dates':[str(d.target_date.min().date()),str(d.target_date.max().date())],'frozen_noaa_selected':frozen,'frozen_recent_selected':recent,'metrics':metrics,'comparison_to_rolling_7':{'mae_difference_mw':float(diff.mean()),'relative_mae_reduction':float(diff.mean()/mean_absolute_error(y,base)),'date_block_bootstrap_95pct_ci_mw':np.quantile(boot,[.025,.975]).tolist(),'note':'Exploratory; repeated cells/spatial dependence not fully represented.'},'limitations':'Conditional on detection both dates, not flare occurrence or emission forecast. Same pilot region, not geographic generalization. NRT vs standard product domain shift.'}
result.write_text(json.dumps(out,indent=2)+'\n');p=pd.DataFrame({'cell_id':d.cell_id,'origin':d.date,'target_date':d.target_date,'actual':y});p=pd.concat([p,pd.DataFrame(pred)],axis=1);p.to_parquet(P/'unseen_oct_predictions.parquet',index=False)
print('Test pairs',len(d),'cells',out['cells'],'days',len(groups),'range',out['target_dates'])
for n,m in sorted(metrics.items(),key=lambda z:z[1]['mae_mw']):print(f"{n:45s} {m['mae_mw']:.5f} MAE  {m['rmse_mw']:.5f} RMSE")
print('Frozen selection:',frozen,metrics[frozen]);print(out['comparison_to_rolling_7']);print('Saved',result)
