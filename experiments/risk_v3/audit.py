"""Verify every count independently. Queue membership is decided before joining outcomes."""
from regions import *
from test_external import verify
from sklearn.metrics import roc_auc_score,average_precision_score,accuracy_score,confusion_matrix
from scoring import evaluate
import math

def queue(x,col):
    # Forecast-day capacity is shared across locations. Missing outcomes stay unknown.
    p=x[['region','cell_id','date',col]].copy()
    p=p.sort_values(['date',col,'region','cell_id'],ascending=[True,False,True,True])
    by=p.groupby('date')
    index=p.index[by.cumcount().lt(np.ceil(by[col].transform('size')*.10))]
    nominated=x.loc[index].copy()
    observed=nominated.dropna(subset=['event'])
    return {'nominated':len(nominated),'observed':len(observed),'unobserved':len(nominated)-len(observed),
            'verified_hits':int(observed.event.sum()),
            'precision_among_observed':float(observed.event.mean()) if len(observed) else None,
            'recall_among_observed':int(observed.event.sum())/max(1,int(x.event.sum()))}

def check(x,scores,cuts,models):
    assert not x.duplicated(['region','cell_id','date']).any()
    assert x.event.isna().equals(x.target_next_day_frp.isna())
    assert x.prior_count.ge(5).all() and (x.target_date-x.date).dt.days.eq(1).all()
    q=x.loc[x.event.notna()]
    y=q.event.to_numpy(dtype=int)
    r=q.rolling_median_7.to_numpy()
    future=q.target_next_day_frp.to_numpy()
    assert np.array_equal(y,(future>=2*r)&((future-r)>=1))
    result=dict(origins=len(x),paired=len(q),events=int(y.sum()),budget_for_95=len(y)//20,
                always_normal=float((y==0).mean()),models={})
    for n in models:
        p=q[n].to_numpy(dtype=float)
        row=evaluate(y,p,cuts[n])
        for k in ['accuracy','review']:
            pred=(p>=cuts[n][k]).astype(int)
            assert np.isclose(row[k]['accuracy'],accuracy_score(y,pred))
            if scores is not None:
                saved=scores[n][k]
                assert np.isclose(saved['accuracy'],row[k]['accuracy'],atol=1e-8)
                for c in ['tp','fp','tn','fn']:
                    assert row[k][c]==saved[c]
        if scores is not None:
            assert np.isclose(roc_auc_score(y,p),scores[n]['auroc'])
            assert np.isclose(average_precision_score(y,p),scores[n]['ap'])
            assert row['top_hits']==scores[n]['top_hits']
        # Any cutoff marks at most the highest k, or at least all of them. The
        # first case misses >= positives-hits. The second makes >= k-hits false calls.
        k=row['top_k']
        e=min(int(y.sum())-row['top_hits'],k-row['top_hits'])
        row['min_errors_from_fixed_decile']=e
        row['threshold_only_accuracy_ceiling']=1-e/len(q)
        row['daily_queue']=queue(x,n)
        result['models'][n]=row
        print(n,'accuracy',round(row['accuracy']['accuracy'],6),'recall',round(row['accuracy']['recall'],6),
              'daily queue',row['daily_queue'],'upper bound',round(1-e/len(q),5))
    return result

def main():
    s=verify()
    a2=json.loads((R2/'holdout.json').read_text())
    a3=json.loads((R/'holdout.json').read_text())
    assert sha(C2/'holdout_scored.parquet')==a2['scored_hash']
    assert sha(P/'test_scores.parquet')==a3['scores_hash']
    assert sha(P/'test_predictions.parquet')==a3['predictions_hash']
    assert a3['lock_hash']==sha(R/'lock.json')
    x2=pd.read_parquet(C2/'holdout_scored.parquet').rename(columns={'probability':'v2','v1_probability':'v1'})
    x3=pd.read_parquet(P/'test_scores.parquet')
    sealed=pd.read_parquet(P/'test_predictions.parquet')
    pd.testing.assert_frame_equal(x3[sealed.columns],sealed,check_dtype=False)
    assert 'event' not in sealed and 'target_next_day_frp' not in sealed
    assert set(x2.region).isdisjoint(x3.region)
    assert set(x3.region)<=set(TEST)
    print('Four external regions')
    four=check(x2,a2['pooled'],s['thresholds'],['v1','v2'])
    print('Six new external regions')
    six=check(x3,a3['pooled'],s['thresholds'],['v1','v2','v3','noaa'])
    for region,r in a3['by_region'].items():
        z=x3.loc[x3.region.eq(region)&x3.event.notna()]
        assert len(z)==r['paired']
        if not len(z):
            continue
        for n in ['v1','v2','v3','noaa']:
            y=z.event.to_numpy(dtype=int)
            pred=z[n].ge(s['thresholds'][n]['accuracy']).to_numpy(dtype=int)
            assert np.isclose(accuracy_score(y,pred),r[n]['accuracy']['accuracy'])
            tn,fp,fn,tp=confusion_matrix(y,pred,labels=[0,1]).ravel()
            assert [tp,fp,tn,fn]==[r[n]['accuracy'][k] for k in ['tp','fp','tn','fn']]
    print('All ten regions, common versions only')
    common=check(pd.concat([x2,x3],ignore_index=True),None,s['thresholds'],['v1','v2'])
    result=dict(status='pass',v2_report_hash=sha(R2/'holdout.json'),v3_report_hash=sha(R/'holdout.json'),
                first=four,second=six,combined_v1_v2_only=common)
    (R/'verified.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print('PASS')
if __name__=='__main__':
    main()
