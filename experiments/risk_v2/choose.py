"""Choose on development data only, then freeze the prediction recipe."""
import argparse, joblib, os, sys
from datetime import datetime, timezone
from features import *
from scoring import evaluate,metrics,thresholds,predict,frozen_prediction
from train import split
from importlib.metadata import version

def read_predictions(stages):
    keys=['region','cell_id','target_date','y']
    out=None
    for stage in stages:
        df=pd.read_parquet(CACHE/(stage+'_development.parquet'))
        assert not df.duplicated(keys[:3]).any()
        assert not set(TEST)&set(df.region)
        if out is None:
            out=df
        else:
            pd.testing.assert_frame_equal(df[keys],out[keys],check_dtype=False)
            out=pd.concat([out,df.drop(columns=keys)],axis=1)
    assert out.columns.is_unique and not out.isna().any().any()
    assert out.target_date.between('2026-01-01','2026-03-31').all()
    return out,keys

def mixtures(df,keys):
    models={n:{n:1.} for n in df if n not in keys}
    blends={
        'boost_blend':['xgb_full','cat_compact','cat_full','xgb_shallow'],
        'tcn_gru':['tcn_42','tcn_193','gru_77'],
        'hybrid':['xgb_full','cat_compact','tcn_42','gru_77'],
        'curve':['curve_xgb','curve_cat'],
        'curve_trees':['curve_xgb','curve_cat','xgb_full','cat_compact'],
        'temporal':['temporal_recent','temporal_regional','temporal_xgb','temporal_cat'],
        'spatial_trees':['temporal_xgb','xgb_full','cat_full','temporal_regional'],
        'neural_curve':['tcn_42','gru_77','xgb_full','curve_xgb'],
        'cross_sensor':['aux_xgb','aux_compact','aux_cat','aux_all','aux_hist'],
        'cross_sensor_trees':['aux_xgb','aux_compact','xgb_full','cat_compact'],
        'cross_sensor_curve':['aux_xgb','aux_compact','curve_xgb','curve_cat'],
        'cross_sensor_sequence':['aux_xgb','aux_compact','tcn_42','gru_77','aux_all'],
        'diverse':['aux_xgb','cat_compact','curve_xgb','temporal_recent','tcn_42','xgb_full'],
        'conservative':['xgb_full','xgb_shallow','curve_xgb','aux_xgb'],
        'expanded_pair':['expanded_xgb','expanded_cat','expanded_regional','expanded_recent'],
        'expanded_hybrid':['expanded_xgb','cat_compact','aux_xgb','curve_xgb'],
        'expanded_diverse':['expanded_xgb','expanded_cat','xgb_full','aux_xgb','tcn_42'],
        'wide':['xgb_full','cat_full','aux_all','aux_compact','temporal_regional','curve_xgb','gru_77']
    }
    for n,parts in blends.items():
        if set(parts)<=set(df.columns):
            models[n]={k:1/len(parts) for k in parts}
    return models

def chronological(y,p,months):
    # Apply thresholds developed only on earlier months, without revisiting
    # either the legacy geographic tests or any final V2 score.
    pred=[]
    for m in [2,3]:
        t=thresholds(y[months<m],p[months<m])
        ix=months==m
        pred.append(evaluate(y[ix],p[ix],t))
    a=sum(s['accuracy']['tp']+s['accuracy']['tn'] for s in pred)/sum(s['n'] for s in pred)
    return dict(february=pred[0],march=pred[1],forward_accuracy=a)

def choose(df,keys):
    models=mixtures(df,keys)
    y=df.y.to_numpy()
    months=df.target_date.dt.month.to_numpy()
    rows={}
    for n,parts in models.items():
        p=sum(df[c].to_numpy(dtype=float)*w for c,w in parts.items())
        t=thresholds(y,p)
        detail=evaluate(y,p,t)
        rows[n]=dict(parts=parts,development=detail,thresholds=t,**chronological(y,p,months))
    # Prefer reliable alert ranking when the difference in accuracy is <= 0.1 pp.
    # Require improvement in development AP relative to V1 to avoid a trivial negative rule.
    ok=[n for n in rows if n!='v1' and rows[n]['development']['ap']>rows['v1']['development']['ap']
        and rows[n]['development']['accuracy']['tp']>0]
    best=max(rows[n]['forward_accuracy'] for n in ok)
    near=[n for n in ok if best-rows[n]['forward_accuracy']<=.001]
    champion=max(near,key=lambda n:(rows[n]['development']['ap'],rows[n]['forward_accuracy']))
    print('candidate, forward accuracy, Q1 accuracy, AP, AUROC, recall at strict cutoff, review F1, top10 hits')
    for n in sorted(rows,key=lambda a:-rows[a]['forward_accuracy']):
        r=rows[n]
        s=r['development']
        print(n,*[round(x,5) for x in [r['forward_accuracy'],s['accuracy']['accuracy'],s['ap'],s['auroc'],
                                         s['accuracy']['recall'],s['review']['f1']]],s['top_hits'])
    print('Selected by forward accuracy and AP:',champion,rows[champion]['thresholds'])
    return rows,champion

def freeze(df,rows,winner,stages):
    if (REPORT/'selection.json').exists() or (REPORT/'holdout.json').exists():
        raise SystemExit('Existing test lock. No reselection.')
    assert (REPORT/'checks_aux.json').is_file()
    assert json.loads((REPORT/'checks_aux.json').read_text())['status']=='pass'
    for m in [REPORT/'manifest.json',REPORT/'aux/manifest.json',REPORT/'expansion/manifest.json']:
        manifest=json.loads(m.read_text())
        assert not manifest['failures'] and manifest['expected']==manifest['processed']
        assert manifest['protocol_sha256']==sha(HERE/'protocol.json')
    tr,cal,dv=split()
    assert set(df.region)<=set(DEV+['permian']) and len(df)==len(dv)
    assert df.y.to_numpy().tolist()==label(dv).tolist()
    assert set(TEST).isdisjoint(set(tr.region)|set(cal.region)|set(dv.region))
    assert not list(CACHE.glob('holdout*'))
    assert not any((CACHE/f'{n}.parquet').exists() for n in TEST)
    recipe=rows[winner]
    parts=[joblib.load(MODEL/(k+'.joblib')) for k in recipe['parts']]
    assert all(not set(m['columns'])&EXCLUDE for m in parts)
    bundle=dict(version='risk_v2',parts=parts,weights=list(recipe['parts'].values()),
                thresholds=recipe['thresholds'],name=winner,protocol=CFG)
    file=MODEL/'selected.joblib'
    joblib.dump(bundle,file,compress=3)
    # Verify a reloaded model reproduces development scores across all eligible cases.
    rich=pd.read_parquet(CACHE/'dev_augmented.parquet')
    pd.testing.assert_frame_equal(df[['region','cell_id','target_date']],rich[['region','cell_id','target_date']],check_dtype=False)
    xp=sum(df[k].to_numpy(dtype=float)*weight for k,weight in recipe['parts'].items())
    np.testing.assert_allclose(predict(joblib.load(file),rich),xp,atol=1e-6,rtol=1e-6)
    np.testing.assert_allclose(frozen_prediction(rich),df.v1.to_numpy(),atol=1e-6,rtol=1e-6)
    s=dict(model=winner,selected=recipe['parts'],thresholds=recipe['thresholds'],
        v1_thresholds=rows['v1']['thresholds'],test_regions=TEST,model_hash=sha(file),
        protocol_hash=sha(HERE/'protocol.json'),created_utc=datetime.now(timezone.utc).isoformat(),
        choice='Apply earlier development-month cutoffs to Feb and Mar. Within 0.1 percentage point of highest forward accuracy among nontrivial models beating V1 development AP, maximize full Q1 AP. Lock two Q1 cutoffs for max accuracy and max F1.',
        software={k:version(k) for k in ['numpy','pandas','torch','scikit-learn','catboost','xgboost','pyproj']},
        scripts={p.name:sha(p) for p in HERE.glob('*.py')},
        data={str(p.relative_to(REPORT)):sha(p) for p in [REPORT/'manifest.json',REPORT/'aux/manifest.json',REPORT/'expansion/manifest.json',REPORT/'expansion/audit.json',REPORT/'expansion/regions.json',REPORT/'checks_aux.json',REPORT/'development.json']},
        candidates=len(rows)-1,training_rows_by_component={k:(json.loads((REPORT/'expansion/audit.json').read_text())['rows'] if k.startswith('expanded_') else len(tr)) for k in recipe['parts']},base_training_rows=len(tr),calibration_rows=len(cal),development_rows=len(dv))
    with (REPORT/'selection.json').open('x') as out:
        json.dump(s,out,indent=2,allow_nan=False)
    print('Verified bundle and wrote one-time selection lock.')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--lock',action='store_true')
    parser.add_argument('--first-only',action='store_true')
    args=parser.parse_args()
    if (REPORT/'selection.json').exists():
        raise SystemExit('Selection already locked')
    stages=['first','second','neural','curve']
    if not args.first_only:
        stages.extend(['auxiliary','expanded'])
    df,keys=read_predictions(stages)
    rows,winner=choose(df,keys)
    if args.lock:
        assert not args.first_only
        assert len(rows)==49
        (REPORT/'development.json').write_text(json.dumps(rows,indent=2,allow_nan=False)+'\n')
        freeze(df,rows,winner,stages)
