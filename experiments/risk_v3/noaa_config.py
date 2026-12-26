"""Bundle the existing V2 NOAA-only finalists for snapshots without S-NPP input."""
from regions import *
from independent import verify
from scoring import predict,evaluate
from choose import read_predictions,choose
import joblib
def package():
    if (R/'lock.json').exists():
        raise SystemExit('Locked')
    verify()
    df,keys=read_predictions(['first','second','neural','curve'])
    results,selected=choose(df,keys)
    entry=results[selected]
    models=[joblib.load(M2/(k+'.joblib')) for k in entry['parts']]
    assert all(not c.startswith('aux_') for m in models for c in m['columns'])
    b=dict(version='risk_v2_noaa',name=selected,parts=models,weights=list(entry['parts'].values()),
           thresholds=entry['thresholds'])
    file=M2/'selected_noaa.joblib'
    joblib.dump(b,file,compress=3)
    dev=pd.read_parquet(C2/'dev_augmented.parquet')
    p=predict(joblib.load(file),dev)
    np.testing.assert_allclose(p,sum(w*df[n].to_numpy() for n,w in entry['parts'].items()),atol=1e-6,rtol=1e-6)
    meta=dict(name=selected,weights=entry['parts'],thresholds=b['thresholds'],sha=sha(file),
        reason='No S-NPP observations in current NRT archive. Same V2 forward selection rule, NOAA-only branch chosen on development before six-region evaluation.',
        development=entry['development'])
    (R/'noaa.json').write_text(json.dumps(meta,indent=2,allow_nan=False))
    print('NOAA-only verified',selected,entry['parts'])
if __name__=='__main__':
    package()
