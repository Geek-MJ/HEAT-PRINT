"""Development only. No path to any V2 holdout inputs during model fitting."""
import argparse, sys
import joblib
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from catboost import CatBoostClassifier
from xgboost import XGBClassifier
from features import *
from scoring import original_bundle, predict_single, frozen_prediction, thresholds, evaluate

def xgb(depth,rounds,rate,seed=421,l2=8,weight=1):
    return XGBClassifier(n_estimators=rounds,max_depth=depth,learning_rate=rate,
                reg_lambda=l2,reg_alpha=.25,min_child_weight=7,subsample=.85,
                colsample_bytree=.78,scale_pos_weight=weight,
                tree_method='hist',n_jobs=3,random_state=seed,eval_metric='logloss')

def cat(depth,rounds,rate,seed=421,l2=6,weight=1):
    return CatBoostClassifier(iterations=rounds,depth=depth,learning_rate=rate,
        l2_leaf_reg=l2,scale_pos_weight=weight,random_seed=seed,thread_count=3,
        verbose=False,allow_writing_files=False)

def sets(d):
    core=original_bundle()['features']
    allcols=sorted(set(d.columns)-EXCLUDE-{'sensor_family'})
    compact=[c for c in allcols if c.startswith(('rel_','diff_','over_gate_','near_gate_','event_rate_','varlog_','mad_','geom_')) or
             c in ['frp_median','detections','rolling_median_7','trigger_mw','log_change_1','log_change_7',
                    'night_share','area','high_conf_share','ti5_median','ti4_median','hour_last','edge_min','low_share',
                    'days_since_prev','prior_count','neighbor_observed_cells','obs_rate_14','prior_rise','sensor_count',
                    'range_today','end_start','normalized_trend','cycle_ratio_15','cycle_ratio_31','phase','log_threshold_gap']]
    for cols in [allcols,core,compact]:
        assert set(cols)<=set(d.columns) and not set(cols)&EXCLUDE
        assert all('target' not in c and 'future' not in c for c in cols)
    return core,allcols,compact

def configs(d):
    core,full,small=sets(d)
    yield 'xgb_base',xgb(4,300,.045),core,'flat'
    yield 'xgb_full',xgb(4,400,.035),full,'flat'
    yield 'cat_compact',cat(5,460,.04),small,'flat'
    yield 'cat_full',cat(6,450,.04),full,'flat'
    yield 'xgb_shallow',xgb(3,550,.035,l2=12),small,'regional'
    yield 'cat_balanced',cat(5,400,.04,weight=4),full,'regional'
    yield 'xgb_deep',xgb(6,270,.04,seed=11),full,'recent'
    yield 'extra_trees',make_pipeline(SimpleImputer(strategy='median',add_indicator=True),
             ExtraTreesClassifier(n_estimators=240,min_samples_leaf=6,max_features=.4,max_depth=18,n_jobs=3,random_state=123)),small,'flat'
    yield 'logistic',make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler(),
          LogisticRegression(max_iter=900,C=.035)),small,'flat'
    yield 'hist_small',HistGradientBoostingClassifier(max_iter=220,learning_rate=.045,
               max_leaf_nodes=15,min_samples_leaf=45,l2_regularization=7,
               early_stopping=False,random_state=33),small,'flat'

def split():
    d=load(LEARN+DEV)
    assert not set(TEST)&set(d.region)
    a=eligible(d,'2018-01-01','2025-08-31')
    b=eligible(d,'2025-09-01','2025-11-30')
    c=eligible(d,'2026-01-01','2026-03-31')
    assert set(a.region)<=set(LEARN) and set(b.region)<=set(LEARN)
    assert a.target_date.max()<=b.date.min() and b.target_date.max()<c.date.min()
    assert not d.duplicated(['region','cell_id','date']).any()
    assert not (set(a.region)&set(DEV))
    return a,b,c

def fit_one(name,est,cols,wt,tr,cal,dv):
    assert not (set(cols)&EXCLUDE) and all('target' not in c for c in cols)
    yt,yc=label(tr),label(cal)
    weights={}
    if wt=='regional':
        w=1/np.sqrt(tr.groupby('region').region.transform('size').clip(lower=400))
        weights={'sample_weight':(w/w.mean()).to_numpy()}
    if wt=='recent':
        w=np.where(tr.date>='2024-04-01',1.0,.38)
        weights={'sample_weight':w/w.mean()}
    est.fit(tr[cols].astype(float),yt,**weights)
    raw=est.predict_proba(cal[cols].astype(float))[:,1]
    calibrator=LogisticRegression(C=1,max_iter=400).fit(logit(np.clip(raw.astype(float),1e-6,1-1e-6))[:,None],yc)
    model={'name':name,'columns':cols,'estimator':est,'calibrator':calibrator,'scheme':wt}
    p=predict_single(model,dv)
    joblib.dump(model,MODEL/(name+'.joblib'),compress=2)
    return p

def run(grid,stage,dataset=None):
    if (REPORT/'selection.json').exists():
        raise SystemExit('Selection already locked')
    tr,cal,dv=split() if dataset is None else dataset
    print('train/calibration/dev',*[len(x) for x in (tr,cal,dv)])
    y=label(dv)
    preds=dv[['region','cell_id','target_date']].copy()
    preds['y']=y
    if stage=='first':
        preds['v1']=frozen_prediction(dv)
    for name,est,cols,wt in grid(tr):
        p=fit_one(name,est,cols,wt,tr,cal,dv)
        preds[name]=p
        scores=evaluate(y,p,thresholds(y,p))
        print(name,len(cols),'AP %.5f AUROC %.5f acc %.5f recall %.4f F1 %.4f Brier %.5f'%(
            scores['ap'],scores['auroc'],scores['accuracy']['accuracy'],scores['accuracy']['recall'],
            scores['review']['f1'],scores['brier']),flush=True)
        preds.to_parquet(CACHE/(stage+'_development.parquet'),index=False)

if __name__=='__main__':
    run(configs,'first')
