"""One-time locked Apr-Sep 2026 evaluation after development model/dataset choice."""
from pathlib import Path
import json,time,numpy as np,pandas as pd,joblib,torch
from sklearn.metrics import mean_absolute_error,root_mean_squared_error
from advanced_neural import TemporalResidualNet
ROOT=Path(__file__).resolve().parents[1];R=ROOT/'reports';P=ROOT/'data/processed';M=ROOT/'models'
# Compare only prior development scores; final test labels are not loaded until lock is written.
tags={'noaa_full':'noaa_full_daily_features.parquet','noaa_recent':'noaa_full_daily_features.parquet','snpp_aux_full':'snpp_aux_full_daily_features.parquet'}
# Hold final test until the issue-time atmospheric candidate is assessed, or explicitly blocked by data access.
while True:
 status=R/'fusion-model-status.json';f=json.loads(status.read_text()) if status.exists() else {}
 if f.get('stage')=='complete':tags['cams_fusion']='noaa_cams_issued_features.parquet';break
 if f.get('stage')=='blocked':break
 print('Final holdout remains locked while atmospheric fusion is being assessed.',flush=True);time.sleep(90)
while not (R/'adaptive_engine-benchmark.json').exists():
 print('Waiting for adaptive engine development benchmark.',flush=True);time.sleep(30)
tags['adaptive_engine']='noaa_full_daily_features.parquet'
reports={t:json.loads((R/(t+'-benchmark.json')).read_text()) for t in tags}
scores={t:r['models'][r['selection']['selected']]['robust_development_score'] for t,r in reports.items()}
tag=min(scores,key=scores.get);lock=reports[tag]['selection'];winner=lock['selected'];baseline=lock['baseline'];artifact=M/tag
lockpath=R/'final-holdout-lock.json'
if (R/'final-holdout-benchmark.json').exists():raise SystemExit('Final holdout already evaluated; do not repeat or tune on it.')
if lockpath.exists():
 old=json.loads(lockpath.read_text())
 if old['tag']!=tag or old['selected']!=winner:raise SystemExit('Final selection differs from existing lock.')
else:lockpath.write_text(json.dumps({'tag':tag,'selected':winner,'development_scores':scores,'selection':lock,'holdout':'2026-04-01 through 2026-09-30; NOAA only'},indent=2)+'\n')
d=pd.read_parquet(P/tags[tag]);d=d[d.target_next_day_frp.notna()&d.sensor_family.eq(0)&d.target_date.between('2026-04-01','2026-09-30')].copy().reset_index(drop=True)
assert len(d)>0 and (d.target_date-d.date).dt.days.eq(1).all()
X=d[lock['features']].astype(float);y=d.target_next_day_frp.to_numpy(float)
def back(v):return np.maximum(np.expm1(np.clip(v,0,9)),0)
def predict(n):
 if tag=='adaptive_engine':
  from adaptive_engine import predict_bundle
  return predict_bundle(d,joblib.load(artifact/'adaptive_bundle.joblib'),n)
 b={'Persistence':'frp_median','Rolling median 7':'rolling_median_7','Rolling median 14':'rolling_median_14','Expanding median':'expanding_median'}
 if n in b:return d[b[n]].to_numpy(float)
 if n=='Validation_blend':return sum(w*predict(m) for w,m in zip(lock['blend_weights'],lock['blend_members']) if w>0)
 if n=='HEATPRINT_TCN_attention':
  pre=joblib.load(artifact/'temporal_preprocessor.joblib');xx=pre['scaler'].transform(pre['imputer'].transform(X)).astype(np.float32)
  seq=np.zeros((len(d),14,5),np.float32)
  for pos,lag in enumerate(range(13,-1,-1)):
   frp=d.frp_median if lag==0 else d[f'frp_median_lag{lag}'];mx=d.frp_max if lag==0 else d[f'frp_max_lag{lag}'];ct=d.detections if lag==0 else d[f'detections_lag{lag}'];days=pd.Series(0,index=d.index) if lag==0 else d[f'days_ago{lag}']
   seq[:,pos,0]=np.log1p(frp.fillna(0));seq[:,pos,1]=np.log1p(mx.fillna(0));seq[:,pos,2]=np.log1p(ct.fillna(0));seq[:,pos,3]=np.log1p(days.fillna(0));seq[:,pos,4]=frp.notna()
  ckpt=torch.load(artifact/'temporal_residual.pt',map_location='cpu',weights_only=True);net=TemporalResidualNet(ckpt['n_features']);net.load_state_dict(ckpt['state_dict']);net.eval()
  with torch.no_grad():return back(net(torch.from_numpy(seq),torch.from_numpy(xx),torch.tensor(np.log1p(d.rolling_median_7.to_numpy()),dtype=torch.float32)).numpy())
 model=joblib.load(artifact/(n+'.joblib'));v=model['model'].predict(X);return back(v) if model['log_target'] else np.maximum(v,0)
pred=predict(winner);base=predict(baseline);diff=np.abs(y-base)-np.abs(y-pred);days=d.target_date.to_numpy();groups=[diff[days==day] for day in np.unique(days)];rng=np.random.default_rng(42);boot=[np.concatenate([groups[i] for i in rng.integers(0,len(groups),len(groups))]).mean() for _ in range(5000)]
q=reports[tag].get('development_comparison',{}).get('calibration_absolute_error_q90_mw');report={'tag':tag,'selected':winner,'baseline':baseline,'samples':len(d),'cells':d.cell_id.nunique(),'unique_target_days':len(groups),'target':[str(d.target_date.min().date()),str(d.target_date.max().date())],'selected_mae_mw':float(mean_absolute_error(y,pred)),'selected_rmse_mw':float(root_mean_squared_error(y,pred)),'baseline_mae_mw':float(mean_absolute_error(y,base)),'relative_mae_reduction':float(diff.mean()/mean_absolute_error(y,base)),'date_block_bootstrap_95pct_ci_mw':np.quantile(boot,[.025,.975]).tolist(),'absolute_error_p90_mw':float(np.quantile(np.abs(y-pred),.9)),'historical_calibration_q90_mw':q,'final_empirical_coverage':float(np.mean(np.abs(y-pred)<=q)) if q is not None else None,'decision':'If held-out improvement is inconclusive, retain baseline with experimental ML alongside; do not tune on final test. Conditional on satellite detections, not actual occurrence or emissions.'}
(R/'final-holdout-benchmark.json').write_text(json.dumps(report,indent=2)+'\n');pd.DataFrame({'cell_id':d.cell_id,'target_date':d.target_date,'actual':y,'predicted':pred,'baseline':base}).to_parquet(P/'final_holdout_predictions.parquet',index=False);print(json.dumps(report,indent=2),flush=True)
# Locked classifier evaluation uses the same independent NOAA time split, no retuning.
from sklearn.metrics import average_precision_score, roc_auc_score, brier_score_loss
rb=joblib.load(M/'elevated_activity/risk_bundle.joblib')
rd=pd.read_parquet(P/'noaa_full_daily_features.parquet')
rd=rd[rd.target_next_day_frp.notna()&rd.sensor_family.eq(0)&rd.prior_count.ge(5)&rd.target_date.between('2026-04-01','2026-09-30')].copy()
ref=rd.rolling_median_7.to_numpy();actual=rd.target_next_day_frp.to_numpy();yy=((actual>=2*ref)&(actual-ref>=1)).astype(int)
raw=rb['models'][rb['selected']].predict_proba(rd[rb['features']].astype(float))[:,1]
logit=np.log(np.clip(raw,1e-6,1-1e-6)/np.clip(1-raw,1e-6,1))
pp=rb['calibrators'][rb['selected']].predict_proba(logit[:,None])[:,1]
k=max(1,int(np.ceil(.1*len(yy))));top=np.argsort(-pp,kind='stable')[:k]
risk_report={'selected':rb['selected'],'samples':len(yy),'positive':int(yy.sum()),'prevalence':float(yy.mean()),'average_precision':float(average_precision_score(yy,pp)),'auroc':float(roc_auc_score(yy,pp)) if len(np.unique(yy))>1 else None,'brier':float(brier_score_loss(yy,pp)),'precision_top_10pct':float(yy[top].mean()),'recall_top_10pct':float(yy[top].sum()/max(1,yy.sum())),'target':rb['threshold_rule'],'scope':'Conditional observed thermal activity; not actual flare occurrence or emissions. No tuning on this benchmark.'}
(R/'final-risk-holdout-benchmark.json').write_text(json.dumps(risk_report,indent=2)+'\n');print(json.dumps(risk_report,indent=2),flush=True)
