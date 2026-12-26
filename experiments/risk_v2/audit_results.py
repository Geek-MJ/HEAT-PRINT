"""Verify the sealed prediction table, score arithmetic and unchanged V1 hashes."""
import joblib
from features import *
from independent import verify
from sklearn.metrics import confusion_matrix,roc_auc_score,average_precision_score,accuracy_score
from scoring import predict
from auxiliary import more_features

def main():
    s=verify()
    report=json.loads((REPORT/'holdout.json').read_text())
    assert sha(REPORT/'selection.json')==report['lock_hash']
    assert sha(CACHE/'holdout_predictions.parquet')==report['predictions_hash']
    assert sha(CACHE/'holdout_scored.parquet')==report['scored_hash']
    origins=pd.read_parquet(CACHE/'holdout_predictions.parquet')
    z=pd.read_parquet(CACHE/'holdout_scored.parquet')
    assert set(origins.region)==set(TEST)
    assert 'event' not in origins and 'target_next_day_frp' not in origins
    pd.testing.assert_frame_equal(origins,z[origins.columns],check_dtype=False)
    assert (z.target_next_day_frp.isna()==z.event.isna()).all()
    assert z.prior_count.ge(5).all()
    recipe=joblib.load(MODEL/'selected.joblib')
    for n in TEST:
        src=load([n])
        d=eligible(src,'2026-07-01','2026-09-30')
        observed=z[z.region.eq(n)&z.event.notna()].reset_index(drop=True)
        for col in ['cell_id','date','target_date','frp_median','rolling_median_7','target_next_day_frp']:
            assert np.array_equal(d[col],observed[col]),(n,col)
        assert np.array_equal(label(d),observed.event.to_numpy(dtype=int))
        assert not src.date.lt('2026-06-01').any()
        # Forecast on an independent prefix without any future observations or outcomes.
        cutoff=pd.Timestamp('2026-07-31')
        small=src.loc[src.date.le(cutoff)].drop(columns=['target_date','target_next_day_frp']).reset_index(drop=True)
        r=more_features(small)
        r=r.loc[r.prior_count.ge(5)&r.date.ge('2026-06-30')]
        got=z.loc[z.region.eq(n)&z.date.le(cutoff)]
        assert len(r)==len(got)
        if len(r):
            np.testing.assert_allclose(predict(recipe,r),got.probability.to_numpy(),rtol=1e-6,atol=1e-6)
    for name in ['pooled']+TEST:
        q=z if name=='pooled' else z[z.region.eq(name)]
        stats=report['pooled'] if name=='pooled' else report['by_region'][name]
        d=q.dropna(subset=['event'])
        assert len(q)==stats['eligible_origins'] and len(d)==stats['scorable']
        if not len(d):
            continue
        y=d.event.to_numpy(dtype=int)
        for model,col in [('v2','probability'),('v1','v1_probability')]:
            p=d[col].to_numpy()
            m=stats[model]
            if len(np.unique(y))>1:
                assert np.isclose(roc_auc_score(y,p),m['auroc'])
                assert np.isclose(average_precision_score(y,p),m['ap'])
            for mode in ['accuracy','review']:
                t=m[mode]
                call=p>=t['cutoff']
                tn,fp,fn,tp=confusion_matrix(y,call,labels=[0,1]).ravel()
                assert [tn,fp,fn,tp]==[t['tn'],t['fp'],t['fn'],t['tp']]
                assert np.isclose(t['accuracy'],accuracy_score(y,call))
                assert np.isclose(t['recall'],tp/max(1,tp+fn))
                if tp+fp:
                    assert np.isclose(t['precision'],tp/(tp+fp))
                print(name,model,mode,len(y),int(y.sum()),int(tp),int(fp),int(tn),int(fn),round(accuracy_score(y,call),6))
    result=dict(status='pass',frozen_hashes='verified',test_regions=TEST,origins=len(z),paired=int(z.event.notna().sum()),
                missing=int(z.event.isna().sum()),forecast_replay_through='2026-07-31',holdout_hash=sha(REPORT/'holdout.json'))
    (REPORT/'verified.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)
if __name__=='__main__':
    main()
