"""Fixed final-model metrics and transparent baselines, no training or selection using holdout labels."""
from pathlib import Path
import json,numpy as np,pandas as pd,joblib
from sklearn.metrics import average_precision_score,roc_auc_score,brier_score_loss
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';OUT=P/'investigation_export'
def load(path,start,end,family=0):
 d=pd.read_parquet(path);d=d[d.sensor_family.eq(family)].sort_values(['cell_id','date']).copy()
 event=(d.frp_median.ge(2*d.prior_median_7)&(d.frp_median-d.prior_median_7).ge(1)&d.prior_count.ge(5)).astype(float)
 d['previous_elevated_frequency']=event.groupby(d.cell_id).transform(lambda s:s.shift().rolling(30,min_periods=1).mean())
 return d[d.target_next_day_frp.notna()&d.prior_count.ge(5)&d.target_date.between(start,end)].reset_index(drop=True)
def score_prob(d,b,pilot):
 x=d[b['features']].astype(float);raw=(b['models'][b['selected']] if pilot else b['risk']).predict_proba(x)[:,1]
 z=np.log(np.clip(raw,1e-6,1-1e-6)/np.clip(1-raw,1e-6,1));cal=b['calibrators'][b['selected']] if pilot else b['risk_calibrator']
 return cal.predict_proba(z[:,None])[:,1]
def evaluate(d,p):
 ref=d.rolling_median_7.to_numpy();a=d.target_next_day_frp.to_numpy();y=((a>=2*ref)&(a-ref>=1)).astype(int)
 scores={'learned_ranker':p,'ratio_prior_reference':d.frp_median.to_numpy()/np.maximum(d.prior_median_7.to_numpy(),.01),'ratio_rolling_reference':d.frp_median.to_numpy()/np.maximum(ref,.01),'absolute_rise':d.frp_median.to_numpy()-d.prior_median_7.to_numpy(),'previous_elevated_frequency':d.previous_elevated_frequency.to_numpy()}
 scores={n:np.nan_to_num(s,nan=-1e9) for n,s in scores.items()};k=max(1,int(np.ceil(.1*len(y))));metrics={}
 for n,s in scores.items():
  ix=np.argsort(-s,kind='stable')[:k];hits=int(y[ix].sum());metrics[n]={'top_k':k,'hits':hits,'precision':hits/k,'recall':hits/int(y.sum()) if y.sum() else None,'average_precision':float(average_precision_score(y,s)),'auroc':float(roc_auc_score(y,s))}
 metrics['learned_ranker']['brier']=float(brier_score_loss(y,p))
 groups=[np.flatnonzero(d.target_date.to_numpy()==day) for day in d.target_date.unique()]
 rng=np.random.default_rng(42);boot=[]
 for _ in range(1000):
  ix=np.concatenate([groups[i] for i in rng.integers(0,len(groups),len(groups))]);kk=max(1,int(np.ceil(.1*len(ix))))
  a1=ix[np.argsort(-scores['learned_ranker'][ix],kind='stable')[:kk]];a2=ix[np.argsort(-scores['ratio_prior_reference'][ix],kind='stable')[:kk]]
  boot.append(float(y[a1].mean()-y[a2].mean()))
 return {'samples':len(y),'positives':int(y.sum()),'prevalence':float(y.mean()),'methods':metrics,'precision_difference_vs_prior_ratio_date_bootstrap_95pct':np.quantile(boot,[.025,.975]).tolist()}
pilot=joblib.load(ROOT/'models/elevated_activity/risk_bundle.joblib');global_b=joblib.load(ROOT/'models/global_engine/global_bundle.joblib')
d=load(P/'noaa_full_daily_features.parquet','2026-04-01','2026-09-30')
report={'interpretation':'All risk metrics conditional on next-day detected observation; not verified industrial anomalies or illegal activity. No holdout model tuning. Bootstrap uncertain with sparse region events.','pilot_risk':evaluate(d,score_prob(d,pilot,True)),'geographic_risk':{},'pilot_forecast':json.loads((R/'final-holdout-benchmark.json').read_text()),'global_forecast_selection':global_b['selected'],'global_benchmark':json.loads((R/'global-engine-benchmark.json').read_text()),'anomaly_validation':'No verified labels for true unexplained heat or regulation breaches. Evidence rules are deterministic; previous perturbation experiments are synthetic sensitivity only.'}
for name in ['neuquen','libya','saudi_east']:
 d=load(P/f'global_{name}_daily_features.parquet','2026-09-01','2026-09-30')
 report['geographic_risk'][name]=evaluate(d,score_prob(d,global_b,False))
(R/'frozen-ai-track-record.json').write_text(json.dumps(report,indent=2,allow_nan=False));(OUT/'benchmark.json').write_text(json.dumps(report,indent=2,allow_nan=False))
for n,r in [('pilot',report['pilot_risk']),*report['geographic_risk'].items()]:
 print(n,r['samples'],r['positives'],{k:v['hits'] for k,v in r['methods'].items()},'95% CI',r['precision_difference_vs_prior_ratio_date_bootstrap_95pct'],flush=True)
