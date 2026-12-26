"""V3 development. Both V1 and V2 holdouts remain excluded from fitting and selection."""
from regions import *
from features import label,eligible,LEARN,DEV,EXCLUDE
import joblib
from train import xgb,cat,sets
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from scoring import predict_single,predict,evaluate,thresholds,frozen_prediction
from independent import verify

def inputs():
    d=pd.read_parquet(P/'training_panel.parquet')
    assert set(d.region)<=set(LEARN+DEV)
    assert set(d.region).isdisjoint(TEST)
    assert not d.duplicated(['region','cell_id','date']).any()
    assert d.target_date.max()<=pd.Timestamp('2026-03-31')
    return d

def candidates(d):
    _,full,small=sets(d)
    loc=[c for c in full if c.startswith(('local_','agreement_'))]
    channel=[c for c in full if c.startswith('aux_')]
    core=sorted(set(small+loc+channel))
    focus=sorted(set([c for c in core if c.startswith(('local_','agreement_','rel_','aux_rel_','varlog_','event_rate_'))]+
           ['trigger_mw','log_change_7','area','night_share','days_since_prev','prior_count','neighbor_observed_cells','detections']))
    middle=sorted(set(core+[c for c in full if c.startswith(('hist_','transition_','adj_'))]))
    for n,est,cols,w,ext in [
        ('regional_core',xgb(4,410,.035,seed=82),core,'regional',False),
        ('context_cat',cat(5,520,.035,seed=198),core,'flat',True),
        ('context_xgb',xgb(4,550,.03,seed=817),middle,'flat',True),
        ('posterior_cat',cat(4,600,.028,seed=97,l2=10),focus,'regional',False),
        ('posterior_xgb',xgb(3,570,.035,seed=211,l2=14),focus,'recent',True),
        ('deep_core',xgb(6,270,.043,seed=90,l2=15),core,'flat',False),
        ('local_complete',cat(6,450,.04,seed=346,l2=10),full,'regional',True),
        ('local_recent',xgb(4,330,.04,seed=489),full,'recent',False),
        ('weighted_core',cat(5,420,.042,seed=187,weight=4),core,'flat',False),
        ('weighted_focus',xgb(4,430,.035,seed=403,weight=3),focus,'flat',True),
        ('compact_cat',cat(5,390,.044,seed=84,l2=9),small+loc,'regional',True),
        ('regularized_xgb',xgb(5,510,.029,seed=87,l2=18),middle,'regional',False)
    ]:
        yield n,est,cols,w,ext

def split(d,ext):
    stop='2025-10-31' if ext else '2025-08-31'
    start='2025-11-01' if ext else '2025-09-01'
    tr=eligible(d,'2018-01-01',stop)
    cal=eligible(d,start,'2025-11-30')
    assert set(tr.region)<=set(LEARN) and set(cal.region)<=set(LEARN)
    assert tr.target_date.max()<=cal.date.min() and cal.target_date.max()<pd.Timestamp('2025-12-01')
    return tr,cal

def main():
    if (R/'lock.json').exists():
        raise SystemExit('Locked')
    verify()
    d=inputs()
    dev=eligible(d,'2026-01-01','2026-03-31')
    y=label(dev)
    assert len(dev)==3866 and y.sum()==249
    out=dev[['region','cell_id','target_date']].copy()
    out['y']=y
    out['v2']=predict(joblib.load(M2/'selected.joblib'),dev)
    out['v1']=frozen_prediction(dev)
    s=json.loads((R2/'selection.json').read_text())
    local_check=json.loads((R2/'development.json').read_text())[s['model']]['development']
    dscore=evaluate(y,out.v2.to_numpy(),s['thresholds'])
    assert np.isclose(local_check['ap'],dscore['ap'],atol=1e-6)
    print('V2 development parity',dscore['ap'])
    for n,est,cols,w,ext in candidates(d):
        assert not set(cols)&EXCLUDE and all('future' not in c and 'target' not in c for c in cols)
        a,b=split(d,ext)
        weights=np.ones(len(a))
        if w=='regional':
            weights=1/np.sqrt(a.groupby('region').region.transform('size').clip(lower=750).to_numpy())
        if w=='recent':
            weights=np.where(a.date>='2024-04-01',1.0,.38)
        est.fit(a[cols].astype(float),label(a),sample_weight=weights/weights.mean())
        q=est.predict_proba(b[cols].astype(float))[:,1].astype(float)
        c=LogisticRegression().fit(logit(np.clip(q,1e-6,1-1e-6))[:,None],label(b))
        obj={'name':n,'columns':cols,'estimator':est,'calibrator':c,'scheme':w,
             'n_train':len(a),'n_cal':len(b),'last_train':str(a.target_date.max().date()),'first_cal':str(b.target_date.min().date())}
        joblib.dump(obj,M/(n+'.joblib'),compress=3)
        p=predict_single(obj,dev)
        out[n]=p
        z=evaluate(y,p,thresholds(y,p))
        print(n,len(a),len(b),'acc %.5f AP %.5f AUROC %.5f F1 %.5f top hits %d'%(
              z['accuracy']['accuracy'],z['ap'],z['auroc'],z['review']['f1'],z['top_hits']),flush=True)
        out.to_parquet(P/'dev_predictions.parquet',index=False)
if __name__=='__main__':
    main()
