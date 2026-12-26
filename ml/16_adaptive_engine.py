"""Fit causal OOF adaptive ensemble, evaluate development periods only; untouched test not read for scoring."""
from pathlib import Path
import numpy as np,pandas as pd,json,joblib
from sklearn.metrics import mean_absolute_error,root_mean_squared_error
from adaptive_engine import base_fit,member_predictions,gate_fit,gate_predict,NAMES,predict_bundle
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';M=ROOT/'models/adaptive_engine';M.mkdir(exist_ok=True)
d=pd.read_parquet(P/'noaa_full_daily_features.parquet');d=d[d.target_next_day_frp.notna()&d.sensor_family.eq(0)&d.target_date.lt('2026-04-01')].copy().reset_index(drop=True)
# Exclude absolute grid coordinates: model should learn transferable local patterns, not region location.
features=[c for c in d.select_dtypes(include='number') if c not in ('target_next_day_frp','grid_x','grid_y')]
tr=d.target_date.lt('2025-09-01');va=d.target_date.between('2025-09-01','2025-10-31');cal=d.target_date.between('2025-11-01','2025-12-31');dev=d.target_date.between('2026-01-01','2026-03-31')
oof_d=[];oof_p=[];folds=[]
for start,end in [('2022-01-01','2022-12-31'),('2023-01-01','2023-12-31'),('2024-01-01','2024-12-31'),('2025-01-01','2025-08-31')]:
 fit=d[d.target_date.lt(start)];valid=d[d.target_date.between(start,end)];assert fit.target_date.max()<valid.target_date.min()
 models=base_fit(fit,features);p=member_predictions(valid,features,models);oof_d.append(valid);oof_p.append(p);folds.append({'train':len(fit),'validation':len(valid),'start':start,'end':end});print('OOF',start,len(fit),len(valid),flush=True)
gate=gate_fit(pd.concat(oof_d,ignore_index=True),np.concatenate(oof_p));members=base_fit(d[tr],features);bundle={'features':features,'members':members,'gate':gate,'names':NAMES};joblib.dump(bundle,M/'adaptive_bundle.joblib')
# All model selection on the two development periods; original holdout Q2/Q3 remains untouched.
p=member_predictions(d,features,members);adaptive,w=gate_predict(d,p,gate);pred={n:p[:,i] for i,n in enumerate(NAMES)};pred.update({'uniform_blend':p.mean(axis=1),'adaptive_gate':adaptive})
def mae(v,m):return float(mean_absolute_error(d.loc[m,'target_next_day_frp'],v[m]))
base=pred['rolling'];metrics={}
for n,v in pred.items():
 s=(mae(v,va)/mae(base,va)+mae(v,dev)/mae(base,dev))/2;metrics[n]={'validation_mae_mw':mae(v,va),'q1_development_mae_mw':mae(v,dev),'robust_development_score':s,'q1_rmse_mw':float(root_mean_squared_error(d.loc[dev,'target_next_day_frp'],v[dev]))};print(n,metrics[n],flush=True)
winner=min(metrics,key=lambda n:metrics[n]['robust_development_score']);v=pred[winner]
# Conditioned empirical intervals; calibration dates precede Q1. No guaranteed coverage under shift.
r=np.abs(d.target_next_day_frp.to_numpy()-v);global_q=float(np.quantile(r[cal],.9,method='higher'));bins=[0,1.5,4,float('inf')];group=np.digitize(d.rolling_median_7.to_numpy(),bins[1:-1]);q_by=[]
for i in range(3):
 mask=cal&(group==i);q_by.append(float(np.quantile(r[mask],.9,method='higher')) if mask.sum()>=80 else global_q)
cover=float(np.mean(r[dev]<=np.asarray(q_by)[group[dev]]));bundle['intervals']={'edges':[1.5,4],'q90_mw':q_by,'global_q90_mw':global_q};bundle['selected']=winner;joblib.dump(bundle,M/'adaptive_bundle.joblib')
lock={'selected':winner,'baseline':'rolling','features':features,'selection_metric':'Normalized MAE in Sep-Oct 2025 and Jan-Mar 2026; no final test selection'}
report={'selection':lock,'counts':{'training':int(tr.sum()),'oof':sum(x['validation'] for x in folds),'val':int(va.sum()),'q1_dev':int(dev.sum())},'folds':folds,'models':metrics,'gate_converged':gate['converged'],'average_gate_weights_q1':dict(zip(NAMES,w[dev].mean(0).tolist())),'development_comparison':{'calibration_absolute_error_q90_mw':global_q,'group_intervals_mw':q_by,'q1_empirical_interval_coverage':cover},'conditional':True}
(R/'adaptive_engine-benchmark.json').write_text(json.dumps(report,indent=2)+'\n');print('SELECTED',winner,'score',metrics[winner]['robust_development_score'],'coverage',cover,flush=True)
