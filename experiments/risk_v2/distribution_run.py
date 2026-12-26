from distribution import Exceedance
from train import *
from scoring import metrics

if __name__=='__main__':
    if (REPORT/'selection.json').exists():
        raise SystemExit('Selection already locked')
    tr,cal,dv=split()
    y=label(dv)
    cols=sets(tr)[1]
    result=dv[['region','cell_id','target_date']].copy()
    result['y']=y
    for kind in ['xgb','cat']:
        name='curve_'+kind
        est=Exceedance(kind,717).fit(tr[cols],tr.target_next_day_frp.to_numpy())
        q=est.predict_proba(cal[cols])[:,1].astype(float)
        platt=LogisticRegression().fit(logit(np.clip(q,1e-6,1-1e-6))[:,None],label(cal))
        model=dict(name=name,columns=cols,estimator=est,calibrator=platt,scheme='training-only multi-threshold')
        p=predict_single(model,dv)
        result[name]=p
        joblib.dump(model,MODEL/(name+'.joblib'),compress=2)
        print(name,evaluate(y,p,thresholds(y,p)),flush=True)
        result.to_parquet(CACHE/'curve_development.parquet',index=False)
