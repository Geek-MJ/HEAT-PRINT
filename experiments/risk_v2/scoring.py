"""Score risk probabilities. Every eligible cell-day receives a decision."""
import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score
from features import label, ROOT, sha, json, np, pd
import joblib
from scipy.special import logit

def counts(y,p,t):
    y=np.asarray(y,dtype=bool)
    z=np.asarray(p)>=t
    tp=int((z&y).sum())
    tn=int((~z&~y).sum())
    fp=int((z&~y).sum())
    fn=int((~z&y).sum())
    recall=tp/max(1,tp+fn)
    return dict(n=len(y),tp=tp,fp=fp,tn=tn,fn=fn,accuracy=(tp+tn)/len(y),
                recall=recall,precision=tp/(tp+fp) if tp+fp else None,
                specificity=tn/max(1,tn+fp),balanced_accuracy=.5*(recall+tn/max(1,tn+fp)),
                f1=2*tp/max(1,2*tp+fp+fn),cutoff=float(t))

def metrics(y,p):
    y=np.asarray(y)
    p=np.asarray(p)
    assert len(y)==len(p) and len(y)>0 and np.isfinite(p).all()
    k=max(1,int(np.ceil(.10*len(y))))
    ix=np.argsort(-p,kind='stable')[:k]
    return dict(n=len(y),positive=int(y.sum()),prevalence=float(y.mean()),always_normal=float(1-y.mean()),
                auroc=float(roc_auc_score(y,p)) if 0<y.sum()<len(y) else None,
                ap=float(average_precision_score(y,p)) if y.sum()>0 else None,
                brier=float(np.mean((y-p)**2)),top_k=k,top_hits=int(y[ix].sum()),
                top_precision=float(y[ix].mean()),top_recall=int(y[ix].sum())/max(1,int(y.sum())))

def thresholds(y,p):
    # Fixed grid. Break equal-accuracy ties in favor of detecting more events.
    grid=[counts(y,p,k/100) for k in range(1,96)]
    strict=max(grid,key=lambda r:(r['accuracy'],r['recall']))
    # Maximizing F1 is a separate choice for operational review.
    alert=max(grid,key=lambda r:(r['f1'],r['recall']))
    return {'accuracy':strict['cutoff'],'review':alert['cutoff']}

def evaluate(y,p,t):
    s=metrics(y,p)
    for k,c in t.items():
        s[k]=counts(y,p,c)
    return s

def original_bundle():
    key='models/global_engine/global_bundle.joblib'
    file=ROOT/key
    assert sha(file)==json.loads((ROOT/'reports/ai-model-freeze.json').read_text())['artifacts'][key]
    return joblib.load(file)

def frozen_prediction(d):
    b=original_bundle()
    raw=b['risk'].predict_proba(d[b['features']].astype(float))[:,1]
    score=np.log(np.clip(raw,1e-6,1-1e-6)/np.clip(1-raw,1e-6,1))
    return b['risk_calibrator'].predict_proba(score[:,None])[:,1]

def predict_single(model,d):
    raw=model['estimator'].predict_proba(d[model['columns']].astype(float))[:,1]
    return model['calibrator'].predict_proba(logit(np.clip(raw.astype(float),1e-6,1-1e-6))[:,None])[:,1]

def predict(bundle,d):
    return sum(weight*predict_single(m,d) for m,weight in zip(bundle['parts'],bundle['weights'],strict=True))
