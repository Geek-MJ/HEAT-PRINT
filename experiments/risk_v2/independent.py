"""External retrospective backtest. Lock models, predict all origins, then score paired cells."""
import joblib
from datetime import datetime, timezone
from features import *
from auxiliary import more_features
from scoring import predict, frozen_prediction, metrics, evaluate

def verify():
    s=json.loads((REPORT/'selection.json').read_text())
    assert sha(MODEL/'selected.joblib')==s['model_hash']
    assert sha(HERE/'protocol.json')==s['protocol_hash']
    assert TEST==s['test_regions']
    assert all(sha(HERE/n)==h for n,h in s['scripts'].items())
    assert all(sha(REPORT/n)==h for n,h in s['data'].items())
    assert all(sha(ROOT/n)==h for n,h in json.loads((ROOT/'reports/ai-model-freeze.json').read_text())['artifacts'].items())
    validate_boxes()
    return s

def forecast(s):
    recipe=joblib.load(MODEL/'selected.joblib')
    assert recipe['thresholds']==s['thresholds']
    results=[]
    truths=[]
    for n in TEST:
        d=build(n)
        assert d.date.min()>=pd.Timestamp('2026-06-01') and d.date.max()<=pd.Timestamp('2026-09-30')
        # Strip both target columns before any classifier sees the frame.
        history=d.drop(columns=['target_date','target_next_day_frp'])
        rich=more_features(history)
        assert len(rich)==len(d) and (d[['cell_id','date']]==rich[['cell_id','date']]).all().all()
        sel=rich.date.between('2026-06-30','2026-09-29')&rich.prior_count.ge(5)
        z=rich.loc[sel].reset_index(drop=True)
        assert 'target_next_day_frp' not in z
        out=z[['region','cell_id','date','prior_count','frp_median','rolling_median_7','aux_present']].copy()
        out['target_date']=z.date+pd.Timedelta(days=1)
        if len(z):
            out['probability']=predict(recipe,z)
            out['v1_probability']=frozen_prediction(z)
        else:
            out['probability']=pd.Series(dtype='float64')
            out['v1_probability']=pd.Series(dtype='float64')
        out['prior_ratio']=z.frp_median/z.prior_median_7.clip(lower=.01)
        out['accuracy_call']=out.probability.ge(s['thresholds']['accuracy'])
        out['review_call']=out.probability.ge(s['thresholds']['review'])
        results.append(out)
        truths.append(d[['region','cell_id','date','frp_median']].rename(columns={'date':'target_date','frp_median':'target_next_day_frp'}))
    q=pd.concat(results,ignore_index=True)
    keys=['region','cell_id','target_date']
    assert not q.duplicated(keys).any() and len(q)>0
    assert q[['probability','v1_probability']].apply(lambda x:x.between(0,1)).all().all()
    assert q.target_date.between('2026-07-01','2026-09-30').all()
    file=CACHE/'holdout_predictions.parquet'
    q.to_parquet(file,index=False)
    print('Saved sealed origin predictions for',len(q),'eligible origins',flush=True)
    truth=pd.concat(truths,ignore_index=True)
    z=pd.read_parquet(file).merge(truth,how='left',on=keys,validate='one_to_one')
    z['event']=pd.Series(pd.NA,index=z.index,dtype='Int8')
    paired=z.target_next_day_frp.notna()
    z.loc[paired,'event']=label(z.loc[paired])
    assert z.event.isna().equals(~paired)
    assert (z.target_date-z.date).dt.days.eq(1).all()
    z.to_parquet(CACHE/'holdout_scored.parquet',index=False)
    return z

def one_group(q,s):
    d=q.loc[q.event.notna()].copy()
    out=dict(eligible_origins=len(q),scorable=len(d),missing_outcome=int(q.event.isna().sum()),
             cells=int(d.cell_id.nunique()) if d.region.nunique()==1 else len(d[['region','cell_id']].drop_duplicates()),
             target_days=d.target_date.nunique())
    if not len(d):
        return out
    y=d.event.to_numpy(dtype=int)
    assert np.array_equal(y,label(d))
    out['v2']=evaluate(y,d.probability.to_numpy(),s['thresholds'])
    out['v1']=evaluate(y,d.v1_probability.to_numpy(),s['v1_thresholds'])
    ratio=metrics(y,d.prior_ratio.to_numpy())
    out['prior_ratio']={k:v for k,v in ratio.items() if k not in ['brier']}
    out['same_day_snpp']=float(d.aux_present.mean())
    out['v2_gain_vs_v1']=out['v2']['accuracy']['accuracy']-out['v1']['accuracy']['accuracy']
    out['v2_gain_vs_normal']=out['v2']['accuracy']['accuracy']-out['v2']['always_normal']
    return out

def intervals(q,s):
    # Moving blocks of calendar dates, resampling identical rows for both models.
    d=q[q.event.notna()].reset_index(drop=True)
    dates=pd.date_range('2026-07-01','2026-09-30')
    y=d.event.to_numpy(dtype=int)
    z=d.accuracy_call.to_numpy()
    z1=d.v1_probability.ge(s['v1_thresholds']['accuracy']).to_numpy()
    a=pd.DataFrame({'n':np.ones(len(d)), 'hits':z==y, 'v1':z1==y,'base':y==0,
                    'tp':z&(y==1),'events':y,'alert':z})
    a=a.groupby(d.target_date).sum().reindex(dates,fill_value=0).to_numpy(float)
    rng=np.random.default_rng(77)
    starts=rng.integers(0,len(dates),size=(3000,14))
    ix=((starts[:,:,None]+np.arange(7))%len(dates)).reshape(len(starts),-1)[:,:len(dates)]
    n,h,v,b,tp,events,alerts=a[ix].sum(axis=1).T
    def ci(num,den):
        valid=den>0
        if not valid.any():
            return None
        return np.quantile(num[valid]/den[valid],[.025,.975]).tolist()
    return dict(method='Paired circular 7-day blocks of UTC target dates, 3000 draws, seed 77. Conditional on the four sampled geographies.',
                accuracy=ci(h,n),gain_vs_v1=ci(h-v,n),gain_vs_normal=ci(h-b,n),
                recall=ci(tp,events),precision=ci(tp,alerts))

def main():
    if (REPORT/'holdout.json').exists():
        raise SystemExit('Holdout already evaluated. Review the saved results.')
    s=verify()
    q=forecast(s)
    summary=one_group(q,s)
    by_region={n:one_group(q[q.region.eq(n)],s) for n in TEST}
    by_month={str(m):one_group(q[q.target_date.dt.month.eq(m)],s) for m in [7,8,9]}
    assert sum(r['scorable'] for r in by_region.values())==summary['scorable']
    conf=intervals(q,s)
    report=dict(created_utc=datetime.now(timezone.utc).isoformat(),recipe=s['model'],
        lock_hash=sha(REPORT/'selection.json'),predictions_hash=sha(CACHE/'holdout_predictions.parquet'),
        scored_hash=sha(CACHE/'holdout_scored.parquet'),pooled=summary,by_region=by_region,by_month=by_month,
        intervals95=conf,accuracy_goal=.95,met_on_full_eligible_set=bool(summary['v2']['accuracy']['accuracy']>=.95),
        interpretation='Retrospective, conditional on paired observations. Unmeasured outcomes not counted as negatives. V1 global weights are frozen, operating thresholds chosen on the same development data as V2. Neither model is a confirmed flaring or legal classifier.')
    with (REPORT/'holdout.json').open('x') as out:
        json.dump(report,out,indent=2,allow_nan=False)
    print(json.dumps({'pooled':summary,'ci':conf},indent=2))
    for n,r in by_region.items():
        print(n,r['scorable'],r.get('v2',{}).get('accuracy'))
if __name__=='__main__':
    main()
