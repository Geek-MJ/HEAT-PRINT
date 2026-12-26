"""Second external cohort, all models use identical dates, targets and spatial grids."""
from regions import *
from local import local
from features import pixels,daily,enrich,engineer,label,REGIONS
from auxiliary import combine
from temporal import temporal
from independent import verify as verify_v2
from scoring import evaluate,predict,frozen_prediction,metrics
from datetime import datetime,timezone
from pyproj import Transformer
from sklearn.metrics import confusion_matrix,accuracy_score
import joblib

def verify():
    verify_v2()
    s=json.loads((R/'lock.json').read_text())
    assert sha(M/'selected.joblib')==s['model'] and sha(M2/'selected.joblib')==s['v2']
    assert sha(V3/'protocol.json')==s['protocol'] and sha(R/'manifest.json')==s['manifest']
    assert sha(R/'development.json')==s['development'] and sha(R2/'selection.json')==s['v2_lock']
    assert sha(M2/'selected_noaa.joblib')==s['noaa_sha']
    assert s['regions']==TEST and all(sha(V3/p)==v for p,v in s['code'].items())
    return s

def read_days(n,manifest):
    box,epsg=CONFIG['downloads'][n][1:3]
    REGIONS[n]={'bbox':box,'epsg':epsg}
    paths=[acquire.path(j) for j in acquire.windows() if j[0]==n]
    assert len(paths)==75 and all(sha(p)==manifest[str(p.relative_to(ROOT))] for p in paths)
    noaa=[p for p in paths if 'NOAA' in p.name]
    aux=[p for p in paths if 'SNPP' in p.name]
    assert len(noaa)==50 and len(aux)==25
    # V2 pixel reader restricts non-test regions to historical fit dates.
    # Register these names as external only within this isolated scoring process.
    import features
    if n not in features.TEST:
        features.TEST.append(n)
    f=pixels(n,noaa)
    assert f.date.between('2026-06-01','2026-09-30').all()
    d=daily(f)
    cols=['acq_date','acq_time','satellite','latitude','longitude','frp','scan','track','daynight']
    x=pd.concat([pd.read_csv(p,dtype={'acq_time':'string'},usecols=cols) for p in aux],ignore_index=True)
    for c in ['frp','scan','track','longitude','latitude']:
        x[c]=pd.to_numeric(x[c],errors='coerce')
    utc=pd.to_datetime(x.acq_date+' '+x.acq_time.str.zfill(4),format='%Y-%m-%d %H%M',utc=True,errors='coerce')
    x['date']=utc.dt.tz_localize(None).dt.normalize()
    x['hour']=utc.dt.hour+utc.dt.minute/60
    x=x.loc[x.date.notna()&x.frp.ge(0)&x.longitude.between(box[0],box[2])&
            x.latitude.between(box[1],box[3])].drop_duplicates(['satellite','acq_date','acq_time','latitude','longitude']).copy()
    assert x.satellite.isin(['N','SNPP','S-NPP']).all() and x.date.between('2026-06-01','2026-09-30').all()
    proj=Transformer.from_crs(4326,epsg,always_xy=True)
    east,north=proj.transform(x.longitude.to_numpy(),x.latitude.to_numpy())
    x['grid_x']=(east//1000).astype(int)
    x['grid_y']=(north//1000).astype(int)
    x['night']=x.daynight.eq('N').astype(int)
    x['area']=x.scan*x.track
    sn=x.sort_values(['date','hour']).groupby(['grid_x','grid_y','date'],as_index=False).agg(
      mw=('frp','median'),last=('frp','last'),peak=('frp','max'),night=('night','mean'),
      area=('area','median'),hour=('hour','last'),count=('frp','size'))
    print(n,len(f),'NOAA pixels',len(x),'S-NPP pixels',len(d),'cell-days',flush=True)
    return d,sn

def inputs(n,d,aux):
    x=enrich(engineer(d))
    x['region']=n
    x=local(combine(temporal(x),aux))
    assert not {'target_next_day_frp','event','target_date'}&set(x)
    return x.loc[x.date.between('2026-06-30','2026-09-29')&x.prior_count.ge(5)].reset_index(drop=True)

def forecast(s):
    setup()
    noaa=joblib.load(M2/'selected_noaa.joblib')
    b2=joblib.load(M2/'selected.joblib')
    b3=joblib.load(M/'selected.joblib')
    manifest={r['path']:r['sha256'] for r in json.loads((R/'manifest.json').read_text())['files']}
    frames=[]
    labels=[]
    prefixes={}
    for n in TEST:
        d,sn=read_days(n,manifest)
        if not len(d):
            prefixes[n]=0
            continue
        x=inputs(n,d,sn)
        if not len(x):
            prefixes[n]=0
            continue
        out=x[['cell_id','date','region','prior_count','frp_median','rolling_median_7','aux_present']].copy()
        out['target_date']=x.date+pd.Timedelta(days=1)
        out['v1']=frozen_prediction(x)
        out['v2']=predict(b2,x)
        out['noaa']=predict(noaa,x.drop(columns=[c for c in x if c.startswith('aux_')]))
        out['v3']=predict(b3,x)
        out['ratio']=x.frp_median/x.prior_median_7.clip(lower=.01)
        cutoff=pd.Timestamp('2026-08-03')
        a=inputs(n,d.loc[d.date<=cutoff].reset_index(drop=True),sn.loc[sn.date<=cutoff])
        before=out[out.date.le(cutoff)]
        assert len(a)==len(before)
        if len(a):
            np.testing.assert_allclose(before.v3,predict(b3,a),atol=1e-6,rtol=1e-6)
            np.testing.assert_allclose(before.noaa,predict(noaa,a),atol=1e-6,rtol=1e-6)
            np.testing.assert_allclose(before.v2,predict(b2,a),atol=1e-6,rtol=1e-6)
        prefixes[n]=len(a)
        frames.append(out)
        labels.append(d[['cell_id','date','frp_median']].assign(region=n).rename(
            columns={'date':'target_date','frp_median':'target_next_day_frp'}))
    q=pd.concat(frames,ignore_index=True)
    keys=['region','cell_id','target_date']
    assert not q.duplicated(keys).any() and set(q.region)<=set(TEST)
    assert q[['v1','v2','v3','noaa']].apply(lambda x:x.between(0,1)).all().all()
    assert q.target_date.between('2026-07-01','2026-09-30').all()
    q.to_parquet(P/'test_predictions.parquet',index=False)
    print('Saved full predictions before scoring',len(q),flush=True)
    d=pd.read_parquet(P/'test_predictions.parquet').merge(pd.concat(labels,ignore_index=True),on=keys,how='left',validate='one_to_one')
    d['event']=pd.Series(pd.NA,index=d.index,dtype='Int8')
    v=d.target_next_day_frp.notna()
    d.loc[v,'event']=label(d.loc[v])
    assert (d.event.isna()==~v).all()
    d.to_parquet(P/'test_scores.parquet',index=False)
    return d,prefixes

def group(df,s):
    d=df.loc[df.event.notna()]
    info=dict(origins=len(df),paired=len(d),unpaired=len(df)-len(d),cells=len(d[['region','cell_id']].drop_duplicates()),
              days=d.target_date.nunique())
    if not len(d):
        return info
    y=d.event.to_numpy(dtype=int)
    assert np.array_equal(label(d),y)
    info.update(events=int(sum(y)),always_normal=float(1-y.mean()))
    for n in ['v1','v2','v3','noaa']:
        p=d[n].to_numpy(dtype=float)
        info[n]=evaluate(y,p,s['thresholds'][n])
        for mode in ['accuracy','review']:
            result=info[n][mode]
            pred=p>=result['cutoff']
            tn,fp,fn,tp=confusion_matrix(y,pred,labels=[0,1]).ravel()
            assert [tp,fp,tn,fn]==[result[k] for k in ['tp','fp','tn','fn']]
            assert np.isclose(result['accuracy'],accuracy_score(y,pred))
    info['prior_ratio']={k:v for k,v in metrics(y,d.ratio.to_numpy()).items() if k!='brier'}
    return info

def ci(df,s):
    d=df[df.event.notna()].reset_index(drop=True)
    y=d.event.to_numpy(dtype=int)
    z=[d[n].to_numpy()>=s['thresholds'][n]['accuracy'] for n in ['v1','v2','v3']]
    a=pd.DataFrame({'n':np.ones(len(d)),'v1':z[0]==y,'v2':z[1]==y,'v3':z[2]==y,
                    'null':y==0,'tp':z[2]&(y==1),'events':y,'alert':z[2]})
    dates=pd.date_range('2026-07-01','2026-09-30')
    blocks=a.groupby(d.target_date).sum().reindex(dates,fill_value=0).to_numpy(float)
    start=np.random.default_rng(2026).integers(0,len(dates),size=(3000,14))
    idx=((start[:,:,None]+np.arange(7))%len(dates)).reshape(len(start),-1)[:,:len(dates)]
    n,v1,v2,v3,b,tp,ev,alerts=blocks[idx].sum(axis=1).T
    def pct(a,b):
        ok=b>0
        return np.quantile(a[ok]/b[ok],[.025,.975]).tolist() if ok.any() else None
    return dict(method='Paired 7-calendar-day circular blocks across all six sites, 3000 draws. Does not resample new geographies.',
                accuracy=pct(v3,n),gain_vs_v1=pct(v3-v1,n),gain_vs_v2=pct(v3-v2,n),gain_vs_normal=pct(v3-b,n),
                recall=pct(tp,ev),precision=pct(tp,alerts))
def main():
    if (R/'holdout.json').exists():
        raise SystemExit('Test complete. No second selection.')
    s=verify()
    d,prefixes=forecast(s)
    pooled=group(d,s)
    regions={n:group(d[d.region.eq(n)],s) for n in TEST}
    assert sum(r['paired'] for r in regions.values())==pooled['paired']
    result=dict(utc=datetime.now(timezone.utc).isoformat(),lock_hash=sha(R/'lock.json'),model=s['selection'],
        predictions_hash=sha(P/'test_predictions.parquet'),scores_hash=sha(P/'test_scores.parquet'),
        checked_prefixes=prefixes,pooled=pooled,by_region=regions,intervals95=ci(d,s),
        target_met=bool(pooled['v3']['accuracy']['accuracy']>=.95))
    with (R/'holdout.json').open('x') as out:
        json.dump(result,out,indent=2,allow_nan=False)
    print(json.dumps(pooled,indent=2))
    print(result['intervals95'])
if __name__=='__main__':
    main()
