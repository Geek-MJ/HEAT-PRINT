"""Portable, region-balanced regression and risk; untouched regions evaluated only after selection."""
from pathlib import Path
import json,joblib,numpy as np,pandas as pd
from xgboost import XGBRegressor,XGBClassifier
from sklearn.metrics import average_precision_score,roc_auc_score,brier_score_loss
from sklearn.linear_model import LogisticRegression
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';M=ROOT/'models/global_engine_provisional';M.mkdir(exist_ok=True)
cfg=json.loads((ROOT/'scripts/global_regions.json').read_text())
if (R/'global-provisional-selection-lock.json').exists():raise SystemExit('Model selection already locked; no overwrite')
def load(region,path):
 d=pd.read_parquet(path);d['region']=region;return d
def eligible(d):
 return d[d.target_next_day_frp.notna()&d.prior_count.ge(5)].copy()
frames=[load('permian',P/'snpp_aux_full_daily_features.parquet')]+[load(n,P/f'global_{n}_daily_features.parquet') for n in cfg['train'] if n!='kazakhstan']
d=eligible(pd.concat(frames,ignore_index=True));d=d[d.target_date.lt('2025-07-01')]
# Kazakhstan excluded from fitting; geographic development for selection. June held back for calibration.
tr=d[d.region.ne('oman')&d.target_date.lt('2025-06-01')].copy()
dev=d[d.region.eq('oman')&d.target_date.between('2025-04-01','2025-05-31')].copy()
cal=d[d.region.ne('oman')&d.target_date.between('2025-06-01','2025-06-30')].copy()
assert len(tr)>0 and len(dev)>0 and len(cal)>0
assert tr.target_date.max()<cal.target_date.min()
features=[c for c in tr.select_dtypes(include='number') if c not in ['grid_x','grid_y','target_next_day_frp']]
def X(a):return a[features].astype(float)
def base(a):return a.rolling_median_7.to_numpy(float)
def y(a):return a.target_next_day_frp.to_numpy(float)
# Balance geographical regions, not just the largest or most active region.
counts=tr.groupby('region').region.transform('size');w=(1/counts).to_numpy();w=w/w.mean()
params=dict(n_estimators=350,max_depth=5,learning_rate=.04,subsample=.85,colsample_bytree=.85,reg_lambda=6,min_child_weight=5,n_jobs=4,random_state=42,tree_method='hist')
models={}
for n,target in [('direct',y(tr)),('residual',np.log1p(y(tr))-np.log1p(base(tr)))]:
 m=XGBRegressor(**params,objective='reg:absoluteerror');m.fit(X(tr),target,sample_weight=w);models[n]=m
def preds(a):
 direct=np.maximum(0,models['direct'].predict(X(a)));res=np.maximum(0,np.expm1(np.clip(np.log1p(base(a))+models['residual'].predict(X(a)),0,9)))
 return {'rolling':base(a),'direct':direct,'residual':res,'blend':.5*direct+.5*res}
def metrics(a,p):
 e=np.abs(y(a)-p);b=np.abs(y(a)-base(a))
 return {'pairs':len(a),'mae_mw':float(np.mean(e)),'baseline_mae_mw':float(np.mean(b)),'improvement':float(1-e.mean()/b.mean()) if b.mean()>0 else None}
dp=preds(dev);dev_scores={n:metrics(dev,v) for n,v in dp.items()};selected=min(dev_scores,key=lambda n:dev_scores[n]['mae_mw'])
# Calibrate uncertainty using June dates, untouched during fitting/selection.
cp=preds(cal)[selected];scale=1+base(cal);q=float(np.quantile(np.abs(y(cal)-cp)/scale,.9,method='higher'))
def label(a):return ((y(a)>=2*base(a))&(y(a)-base(a)>=1)).astype(int)
risk=XGBClassifier(**params,eval_metric='logloss');yy=label(tr);risk.fit(X(tr),yy,sample_weight=w)
def raw(a):
 p=risk.predict_proba(X(a))[:,1];return np.log(np.clip(p,1e-6,1-1e-6)/np.clip(1-p,1e-6,1))
calibrator=LogisticRegression().fit(raw(cal)[:,None],label(cal))
bundle={'features':features,'models':models,'selected':selected,'interval_q90_relative':q,'risk':risk,'risk_calibrator':calibrator,'train_regions':sorted(tr.region.unique()),'target':'Conditional next-day observed median FRP, MW; risk >=2x rolling median and +1 MW'}
joblib.dump(bundle,M/'global_bundle.joblib')
report={'selected':selected,'dev_geography':'oman','development':dev_scores,'train_pairs':len(tr),'calibration_pairs':len(cal),'train_regions':tr.region.value_counts().to_dict(),'interval_q90_relative':q,'test':{},'prior_transfer_diagnostics':{},'scope':'Regional geographic tests; no claim of worldwide validated site-level generalization. Prior Basra diagnostic overlaps Kuwait training bbox; not a new geographic holdout.'}
lock=R/'global-provisional-selection-lock.json'
if lock.exists():raise SystemExit('Global model selection already locked; do not overwrite final evaluation')
lock.write_text(json.dumps({k:v for k,v in report.items() if k not in ['test','prior_transfer_diagnostics']},indent=2))
def assess(a):
 a=a[a.target_date.between('2026-09-01','2026-09-30')]
 if not len(a):return {'pairs':0,'status':'no eligible observations'}
 pred=preds(a)[selected];z=label(a);p=calibrator.predict_proba(raw(a)[:,None])[:,1];k=max(1,int(np.ceil(.1*len(a))));top=np.argsort(-p)[:k]
 out=metrics(a,pred);out.update({'coverage_empirical_90':float(np.mean(np.abs(y(a)-pred)<=q*(1+base(a)))),'risk_prevalence':float(z.mean()),'risk_top10_precision':float(z[top].mean()),'risk_ap':float(average_precision_score(z,p)) if z.sum() else None,'risk_auroc':float(roc_auc_score(z,p)) if len(np.unique(z))>1 else None,'risk_brier':float(brier_score_loss(z,p))})
 return out
for n in []:
 a=eligible(load(n,P/f'global_{n}_daily_features.parquet'));report['test'][n]={str(int(f)):assess(g) for f,g in a.groupby('sensor_family')}
for n in ['bakken','basra','niger_delta']:
 a=eligible(load(n,P/f'transfer_{n}_daily_features.parquet'));report['prior_transfer_diagnostics'][n]=assess(a)
(R/'global-provisional-benchmark.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
