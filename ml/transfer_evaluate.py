"""Frozen geographical transfer checks: only new regions, no refitting, July-August context."""
from pathlib import Path
import numpy as np,pandas as pd,json,joblib
from sklearn.metrics import mean_absolute_error,root_mean_squared_error,average_precision_score,roc_auc_score,brier_score_loss
from adaptive_engine import predict_bundle
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';M=ROOT/'models'
bundle=joblib.load(M/'adaptive_engine/adaptive_bundle.joblib');risk=joblib.load(M/'elevated_activity/risk_bundle.joblib');old=json.loads((R/'noaa_full-benchmark.json').read_text())['selection'];old_models={n:joblib.load(M/'noaa_full'/(n+'.joblib')) for n,w in zip(old['blend_members'],old['blend_weights']) if w>0 and not n.startswith('Rolling')}
def old_predict(d):
 X=d[old['features']].astype(float);v=np.zeros(len(d))
 for n,w in zip(old['blend_members'],old['blend_weights']):
  if not w:continue
  if n=='Rolling median 7':p=d.rolling_median_7.to_numpy()
  else:
   obj=old_models[n];p=obj['model'].predict(X);p=np.maximum(np.expm1(np.clip(p,0,9)),0) if obj['log_target'] else np.maximum(p,0)
  v+=w*p
 return v
result={'status':'Untouched geographical diagnostic; frozen models trained only in Permian, standard products, September test with July-August local history. No model selection or tuning on these results.','regions':{}}
for region in ['bakken','basra','niger_delta']:
 d=pd.read_parquet(P/f'transfer_{region}_daily_features.parquet');d=d[d.target_next_day_frp.notna()&d.target_date.between('2026-09-01','2026-09-30')].copy().reset_index(drop=True)
 if d.empty:result['regions'][region]={'samples':0,'status':'insufficient paired observations'};continue
 y=d.target_next_day_frp.to_numpy(float);base=d.rolling_median_7.to_numpy(float);pred=predict_bundle(d,bundle,bundle['selected']);oldp=old_predict(d);pers=d.frp_median.to_numpy()
 def stats(p):return {'mae_mw':float(mean_absolute_error(y,p)),'rmse_mw':float(root_mean_squared_error(y,p))}
 r={'samples':len(d),'cells':d.cell_id.nunique(),'unique_days':d.target_date.nunique(),'adaptive':stats(pred),'previous_ensemble':stats(oldp),'rolling':stats(base),'persistence':stats(pers),'relative_improvement_vs_rolling':float(1-mean_absolute_error(y,pred)/mean_absolute_error(y,base))}
 sub=d[d.prior_count.ge(5)].copy()
 if len(sub):
  a=sub.target_next_day_frp.to_numpy();b=sub.rolling_median_7.to_numpy();truth=((a>=2*b)&(a-b>=1)).astype(int);n=risk['selected'];p=risk['models'][n].predict_proba(sub[risk['features']].astype(float))[:,1];s=np.log(np.clip(p,1e-6,1-1e-6)/np.clip(1-p,1e-6,1));q=risk['calibrators'][n].predict_proba(s[:,None])[:,1];k=max(1,int(np.ceil(.1*len(truth))));top=np.argsort(-q)[:k];r['elevated_activity']={'samples':len(truth),'positive':int(truth.sum()),'prevalence':float(truth.mean()),'average_precision':float(average_precision_score(truth,q)) if truth.sum() else None,'auroc':float(roc_auc_score(truth,q)) if len(np.unique(truth))>1 else None,'brier':float(brier_score_loss(truth,q)),'precision_top_10pct':float(truth[top].mean())}
 result['regions'][region]=r;print(region,json.dumps(r),flush=True)
(R/'geographic-transfer-benchmark.json').write_text(json.dumps(result,indent=2)+'\n')
