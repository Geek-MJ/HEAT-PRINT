"""Lock V3 using development months and development geographies only."""
from regions import *
from fit import inputs,candidates
from features import eligible,label,EXCLUDE
from scoring import predict,evaluate,thresholds
from choose import chronological
from independent import verify
import joblib
from datetime import datetime,timezone

def build():
    if (R/'lock.json').exists():
        raise SystemExit('Locked')
    second=verify()
    preds=pd.read_parquet(P/'dev_predictions.parquet')
    dv=eligible(inputs(),'2026-01-01','2026-03-31')
    names=[a[0] for a in candidates(dv)]
    assert set(names)<=set(preds) and len(names)==12
    assert (preds[['region','cell_id','target_date']]==dv[['region','cell_id','target_date']]).all().all()
    assert set(preds.region).isdisjoint(TEST)
    y=label(dv)
    assert np.array_equal(preds.y,y)
    months=dv.target_date.dt.month.to_numpy()
    menus={n:[n] for n in names}
    menus.update({
        'local_mean':names,
        'local_trees':['context_cat','context_xgb','regional_core','local_complete'],
        'prior_mix':['posterior_xgb','posterior_cat','weighted_focus'],
        'full_prior_mix':['context_xgb','posterior_cat','local_recent','compact_cat'],
        'recent_regional':['regularized_xgb','local_complete','posterior_xgb','local_recent'],
        'v2_local':['v2','regional_core','context_cat'],
        'v2_posterior':['v2','posterior_xgb','posterior_cat'],
        'v2_complete':['v2','local_complete'],
        'v2_early':['v2','regional_core','local_recent','regularized_xgb'],
        'v2_hybrid':['v2','v2','context_xgb','weighted_core','posterior_xgb','local_complete'],
        'v2_temporal':['v2','context_cat','compact_cat','regularized_xgb'],
        'v2_compact':['v2','compact_cat'],
        'v2_regional':['v2','regional_core'],
        'v2_weighted':['v2','weighted_focus','weighted_core'],
        'v2_focused':['v2','context_xgb'],
        'v2_blend':['v2','v2','v2','v2','context_cat','context_xgb','local_complete','regional_core']
    })
    results={}
    for name,pieces in menus.items():
        p=preds[pieces].mean(axis=1).to_numpy()
        cuts=thresholds(y,p)
        m=evaluate(y,p,cuts)
        results[name]=dict(weights={c:pieces.count(c)/len(pieces) for c in sorted(set(pieces))},
                       thresholds=cuts,development=m,**chronological(y,p,months))
    valid=[n for n,s in results.items() if s['development']['accuracy']['tp']>0 and s['development']['ap']>
           evaluate(y,preds.v1.to_numpy(),second['v1_thresholds'])['ap']]
    best=max(results[n]['forward_accuracy'] for n in valid)
    pool=[n for n in valid if results[n]['forward_accuracy']>=best-.001]
    choice=max(pool,key=lambda n:(results[n]['development']['ap'],results[n]['forward_accuracy']))
    ranking=sorted(results,key=lambda n:-results[n]['forward_accuracy'])
    for n in ranking:
        row=results[n]
        r=row['development']
        print(n,*[round(x,6) for x in [row['forward_accuracy'],r['accuracy']['accuracy'],r['ap'],r['auroc'],r['review']['f1']]])
    print('Selection',choice,results[choice]['thresholds'])
    return results,choice,preds,dv,second

def lock():
    results,choice,preds,dv,second=build()
    assert geography()==json.loads((R/'geographic_selection.json').read_text())
    manifest=json.loads((R/'manifest.json').read_text())
    assert manifest['processed']==manifest['expected']==450 and not manifest['failures']
    assert manifest['protocol_sha256']==sha(V3/'protocol.json')
    assert not list(P.glob('test*.parquet'))
    assert not (R/'holdout.json').exists()
    group=results[choice]
    parts=[]
    weights=[]
    for n,w in group['weights'].items():
        if n=='v2':
            b=joblib.load(M2/'selected.joblib')
            parts.extend(b['parts'])
            weights.extend([w*j for j in b['weights']])
        else:
            parts.append(joblib.load(M/(n+'.joblib')))
            weights.append(w)
    assert all(not set(a['columns'])&EXCLUDE for a in parts) and np.isclose(sum(weights),1.)
    bundle={'parts':parts,'weights':weights,'thresholds':group['thresholds'],'name':choice,'version':'risk_v3','protocol':CONFIG}
    file=M/'selected.joblib'
    joblib.dump(bundle,file,compress=3)
    p=predict(joblib.load(file),dv)
    compare=sum(preds[n].to_numpy()*w for n,w in group['weights'].items())
    np.testing.assert_allclose(p,compare,atol=1e-6,rtol=1e-6)
    (R/'development.json').write_text(json.dumps(results,indent=2,allow_nan=False)+'\n')
    threshold_dict={'v3':group['thresholds'],'v2':second['thresholds'],'v1':second['v1_thresholds']}
    noaa=json.loads((R/'noaa.json').read_text())
    assert noaa['sha']==sha(M2/'selected_noaa.joblib')
    threshold_dict['noaa']=noaa['thresholds']
    lock=dict(noaa_sha=noaa['sha'],utc=datetime.now(timezone.utc).isoformat(),selection=choice,weights=group['weights'],thresholds=threshold_dict,
        candidates=len(results),train_by_component={a['name']:a.get('n_train',30970) for a in parts},
        calibration_by_component={a['name']:a.get('n_cal',9712) for a in parts},
        model=sha(file),v2=sha(M2/'selected.joblib'),v2_lock=sha(R2/'selection.json'),regions=TEST,
        protocol=sha(V3/'protocol.json'),manifest=sha(R/'manifest.json'),development=sha(R/'development.json'),
        rule='Same two-stage selection as V2 using earlier-month thresholds on later development months. No model selection on external results.',
        code={f.name:sha(f) for f in V3.glob('*.py')})
    with (R/'lock.json').open('x') as out:
        json.dump(lock,out,indent=2,allow_nan=False)
    print('V3 selection verified and locked.')

if __name__=='__main__':
    if '--lock' in sys.argv:
        lock()
    else:
        build()
