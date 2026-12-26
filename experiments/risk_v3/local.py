"""Causal spatial context, as-of event rates, and independent satellite agreement."""
from regions import *
from features import load,LEARN,DEV,REGIONS,eligible,window,label,EXCLUDE
from auxiliary import more_features
from scipy.special import expit
import warnings

def pooling(d, keys, values, n):
    # All observations are synchronized at end of the origin date, so every group
    # aggregate includes exactly the history up to and including that UTC day.
    a=values.copy()
    a['day']=d.date
    for i,k in enumerate(keys):
        a[f'k{i}']=k
    by=[f'k{i}' for i in range(len(keys))]
    b=a.groupby(by+['day'],sort=True)[list(values)].sum()
    c=b.groupby(level=by,sort=False).cumsum()
    if n:
        c=c-c.groupby(level=by,sort=False).shift(n).fillna(0)
    idx=pd.MultiIndex.from_frame(a[by+['day']])
    out=c.reindex(idx)
    out.index=d.index
    return out

def local(d):
    assert d.region.nunique()==1
    assert not {'target_date','target_next_day_frp'}&set(d)
    d=d.reset_index(drop=True)
    ids=d.cell_id
    fr=d.frp_median
    trigger=d.trigger_mw
    today=(fr>=2*d.prior_median_7)&((fr-d.prior_median_7)>=1)
    valid=d.days_since_prev.eq(1)&d.prior_count.ge(6)
    y=(today&valid).astype(float)
    hist=pd.DataFrame({'a':y,'b':valid.astype(float),'op':np.ones(len(d))})
    feat={}
    daily=pooling(d,[d.region],hist,30)
    prior=(daily.a+2)/(daily.b+20)
    feat['local_region_rate']=prior
    feat['local_density']=daily.b/(1+daily.op)
    def shift(s,k=1):
        return s.groupby(ids,sort=False).shift(k)
    rising=fr/trigger
    bins=np.digitize(rising,[.25,.4,.51,.65,.90,1.20,1.6])
    vols=np.digitize(d.varlog_30.fillna(.18),[.1,.2,.35,.55,.80])
    level=np.digitize(trigger,[1.5,2.25,4,8,16,30])
    prev_bins=shift(pd.Series(bins,index=d.index)).fillna(-1)
    fields={'bin':bins,'vol':vols,'level':level,'prev':prev_bins,
            'day':(d.night_share<.5).astype(int),'sens':d.sensor_count,
            'snpp':d.aux_present,'pixel':d.detections.clip(upper=4)}
    for key,k in fields.items():
        bucket=pd.Series(k,index=d.index)
        before=shift(bucket).fillna(-1)
        # Compare today's origin state with historical origin states whose next
        # measurement is now known. Build prefix sums by observed prior category.
        num=np.zeros(len(d))
        den=np.zeros(len(d))
        for val in sorted(bucket.unique()):
            select=bucket.eq(val)
            prior_match=before.eq(val)&valid
            total=prior_match.groupby(ids,sort=False).cumsum()
            hits=(prior_match&today).groupby(ids,sort=False).cumsum()
            den[select]=total.loc[select]
            num[select]=hits.loc[select]
        feat[f'local_{key}_post']=(num+6*prior)/(den+6)
        feat[f'local_{key}_n']=den
    for name,groups,n in [('field',[d.grid_x//10,d.grid_y//10],30),
                          ('area',[d.grid_x//50,d.grid_y//50],14),
                          ('cell',[ids],0),('recent_cell',[ids],12),
                          ('terrain',[d.grid_x//5,d.grid_y//5],7)]:
        estimates=pooling(d,groups,hist,n)
        feat['local_'+name+'_posterior']=(estimates.a+10*prior)/(estimates.b+10)
        feat['local_'+name+'_mass']=estimates.b
        feat['local_'+name+'_adjusted']=feat['local_'+name+'_posterior']-prior
        feat['local_'+name+'_observed']=estimates.b/(1+estimates.op)
    # Agreement, corroboration, and shifting footprint across independent sensors.
    freq=d.aux_present
    joint=np.log1p(fr)-np.log1p(d.aux_mw)
    day_min=pd.concat([fr,d.aux_mw],axis=1).min(axis=1)
    day_max=pd.concat([fr,d.aux_mw],axis=1).max(axis=1)
    day_avg=pd.concat([fr,d.aux_mw],axis=1).mean(axis=1)
    pair=(fr*d.detections+d.aux_mw*d.aux_count)/(d.detections+d.aux_count)
    feat['agreement_both_hot']=((fr>=trigger)&(d.aux_mw>=trigger)).astype(int)
    feat['agreement_any_hot']=((fr>=trigger)|(d.aux_mw>=trigger)).astype(int)
    feat['agreement_weighted']=pair/trigger
    feat['agreement_max']=day_max/trigger
    feat['agreement_min']=day_min/trigger
    feat['agreement_min_ratio']=day_min/day_max.clip(lower=.01)
    feat['agreement_time_order']=np.sign(d.hour_last-d.aux_hour)*joint
    feat['agreement_coefficient']=np.log1p(d.aux_mw)-np.log1p(d.aux_median)
    feat['agreement_footprint']=np.log1p(d.aux_mw/d.aux_area.clip(lower=.02))-np.log1p(fr/d.area.clip(lower=.02))
    for w in [5,15,40]:
        feat[f'agreement_mw{w}']=window(day_avg,ids,w,'median')/trigger
        feat[f'agreement_mad{w}']=window(joint.abs(),ids,w,'median')
        feat[f'agreement_last{w}']=window(d.aux_two_last,ids,w,'mean')/trigger
        feat[f'agreement_level{w}']=window(d.aux_mw,ids,w,'mean')/trigger
        feat[f'agreement_sd{w}']=window(day_avg,ids,w,'std')/trigger
        feat[f'agreement_rate{w}']=window(freq,ids,w,'mean')
    for n,z in [('body',day_avg),('recent',d.aux_two_last),('noaa',fr)]:
        v=np.log1p(z)
        avg=v.groupby(ids,sort=False).ewm(halflife=2,adjust=False).mean().reset_index(level=0,drop=True)
        for w in [10,30]:
            vol=window(v,ids,w,'std').clip(lower=.05)
            feat[f'local_{n}_margin{w}']=(avg-np.log1p(trigger))/vol
            feat[f'local_{n}_excess{w}']=(v-avg)/vol
    # Sensor repeat: only dates <= T, looking 15,31,... days into history.
    ix=d.set_index(['cell_id','date'])
    history=[]
    for offset in [15,31,47,63,79]:
        key=pd.MultiIndex.from_arrays([ids,d.date-pd.Timedelta(days=offset)],names=ix.index.names)
        history.append(ix.reindex(key)[['frp_median','detections','night_share','area','aux_mw']].to_numpy())
    history=np.stack(history,axis=1)
    for i,n in enumerate(['power','count','night','area','aux']):
        z=pd.DataFrame(history[:,:,i])
        feat['local_cycle_'+n]=z.mean(axis=1)
        if i in [0,4]:
            feat['local_cycle_'+n+'_rel']=z.median(axis=1)/trigger
            feat['local_cycle_'+n+'_above']=(z.ge(trigger,axis=0)).sum(axis=1)
            feat['local_cycle_'+n+'_obs']=z.count(axis=1)
    out=pd.concat([d,pd.DataFrame(feat)],axis=1).replace([np.inf,-np.inf],np.nan)
    assert out.columns.is_unique
    return out

def train_data():
    rows=[]
    for name in LEARN+DEV:
        d=load([name])
        raw=d.drop(columns=['target_date','target_next_day_frp'])
        rich=more_features(raw)
        x=local(rich)
        when={'suez':'2026-03-01','kirkuk':'2026-02-13','uae':'2025-09-11'}
        if name in when:
            valid=x.date.le(when[name])
            check=local(rich.loc[valid].reset_index(drop=True))
            cols=sorted(set(x)-EXCLUDE)
            np.testing.assert_allclose(x.loc[valid,cols].to_numpy(float),check[cols].to_numpy(float),equal_nan=True,atol=1e-6,rtol=1e-6)
            print('Causal checks passed',name,len(check))
        assert x[['cell_id','date']].equals(d[['cell_id','date']])
        x[['target_date','target_next_day_frp']]=d[['target_date','target_next_day_frp']]
        rows.append(eligible(x,'2018-01-01','2026-03-31'))
    q=pd.concat(rows,ignore_index=True)
    assert set(q.region).isdisjoint(TEST)
    q.to_parquet(P/'training_panel.parquet',index=False)
    print(q.shape)
    return q

if __name__=='__main__':
    if (R/'lock.json').exists():
        raise SystemExit('Locked')
    train_data()
