"""Forecast elevated next-day observed FRP risk (not flare occurrence or regulatory violation)."""
from pathlib import Path
import numpy as np,pandas as pd,json,joblib
from sklearn.metrics import average_precision_score,roc_auc_score,brier_score_loss,log_loss
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from xgboost import XGBClassifier
from catboost import CatBoostClassifier
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';M=ROOT/'models/elevated_activity';M.mkdir(exist_ok=True)
d=pd.read_parquet(P/'noaa_full_daily_features.parquet');d=d[d.target_next_day_frp.notna()&d.sensor_family.eq(0)&d.prior_count.ge(5)&d.target_date.lt('2026-04-01')].copy().reset_index(drop=True)
# Rule locked before evaluating: next observed median >=2x 7-observation origin reference and >=1 MW increase.
base=d.rolling_median_7.to_numpy(float);future=d.target_next_day_frp.to_numpy(float);y=((future>=2*base)&(future-base>=1)).astype(int)
features=[c for c in d.select_dtypes(include='number') if c not in ('target_next_day_frp','grid_x','grid_y')]
X=d[features].astype(float);tr=d.target_date.lt('2025-09-01');va=d.target_date.between('2025-09-01','2025-10-31');cal=d.target_date.between('2025-11-01','2025-12-31');dev=d.target_date.between('2026-01-01','2026-03-31')
ratio=(1-y[tr].mean())/max(y[tr].mean(),1e-8)
models={'XGBoost':XGBClassifier(n_estimators=400,max_depth=4,learning_rate=.035,subsample=.85,colsample_bytree=.8,reg_lambda=5,min_child_weight=5,scale_pos_weight=ratio,n_jobs=4,random_state=42,eval_metric='logloss'),'CatBoost':CatBoostClassifier(iterations=450,depth=5,learning_rate=.035,l2_leaf_reg=6,auto_class_weights='Balanced',thread_count=4,verbose=False,allow_writing_files=False,random_seed=42),'RandomForest':make_pipeline(SimpleImputer(strategy='median',add_indicator=True),RandomForestClassifier(n_estimators=250,max_depth=12,min_samples_leaf=8,class_weight='balanced',n_jobs=4,random_state=42))}
raw={'Historical_change':np.log1p(d.frp_median.to_numpy())-np.log1p(d.prior_median_7.fillna(d.frp_median).to_numpy()),'Climatology':np.full(len(d),y[tr].mean())}
for n,m in models.items():
 m.fit(X.loc[tr],y[tr]);p=m.predict_proba(X)[:,1];raw[n]=np.log(np.clip(p,1e-6,1-1e-6)/np.clip(1-p,1e-6,1));print('Trained risk',n,flush=True)
calibrators={};prob={}
for n,s in raw.items():
 if n=='Climatology':prob[n]=s;continue
 c=LogisticRegression(C=1.0);c.fit(s[cal,None],y[cal]);prob[n]=c.predict_proba(s[:,None])[:,1];calibrators[n]=c
def metrics(p,m):
 z=y[m];q=p[m];k=max(1,int(np.ceil(.1*len(z))));top=np.argsort(-q,kind='stable')[:k];return {'pairs':len(z),'positive':int(z.sum()),'prevalence':float(z.mean()),'average_precision':float(average_precision_score(z,q)),'auroc':float(roc_auc_score(z,q)) if len(np.unique(z))>1 else None,'brier':float(brier_score_loss(z,q)),'precision_top_10pct':float(z[top].mean()),'recall_top_10pct':float(z[top].sum()/max(1,z.sum()))}
report={'target':'Conditional elevated observed FRP: next-day median >=2 times rolling 7-observation median and >=1 MW increase; at least five prior observed days. Only paired detections, not actual occurrence, emissions, or legal violation.','calibration':'Platt calibration on Nov-Dec 2025; no independent guarantee.','models':{},'features':features}
for n,p in prob.items():
 report['models'][n]={'validation':metrics(p,va),'q1_development':metrics(p,dev)};print(n,report['models'][n]['q1_development'],flush=True)
winner=max([n for n in prob if n not in ['Climatology','Historical_change']],key=lambda n:(report['models'][n]['validation']['average_precision']+report['models'][n]['q1_development']['average_precision'])/2)
report['selected']=winner;report['selection']='Mean average precision across 2025 validation and Q1 2026 development; final period untouched.'
joblib.dump({'models':models,'calibrators':calibrators,'features':features,'selected':winner,'threshold_rule':'2x rolling median and +1 MW; >=5 prior observations'},M/'risk_bundle.joblib')
(R/'elevated-activity-risk-benchmark.json').write_text(json.dumps(report,indent=2)+'\n');print('SELECTED',winner,flush=True)
