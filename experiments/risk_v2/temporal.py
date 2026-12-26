"""History distribution, recent transitions, and adjacent-cell measurements."""
from features import *
from scipy.special import ndtr
from train import split, run, xgb, cat, sets

def temporal(d):
    assert d.region.nunique()==1
    d=d.sort_values(['cell_id','date']).reset_index(drop=True)
    ids=d.cell_id
    fr=d.frp_median
    gate=d.trigger_mw
    t=gate.to_numpy()
    a={}
    # Comparisons of the current trigger with historical values, weighted by elapsed time.
    powers=np.column_stack([fr]+[fr.groupby(ids,sort=False).shift(i) for i in range(1,45)])
    times=np.column_stack([np.zeros(len(d))]+[(d.date-d.date.groupby(ids,sort=False).shift(i)).dt.days for i in range(1,45)])
    for name,w in [('obs5',np.broadcast_to(.80**np.arange(45),powers.shape)),('recent',np.exp(-times/12)),('long',np.exp(-times/55))]:
        w=np.where(np.isfinite(powers),w,0.0)
        w=w/w.sum(axis=1,keepdims=True)
        x=np.log1p(np.nan_to_num(powers))
        m=(w*x).sum(axis=1)
        s=((w*(x-m[:,None])**2).sum(axis=1)+.01)**.5
        a['hist_'+name+'_prob']=ndtr((m-np.log1p(t))/s)
        a['hist_'+name+'_rel']=np.expm1(m)/t
        a['hist_'+name+'_spread']=s
        a['hist_'+name+'_empirical']=(w*(powers>=t[:,None])).sum(axis=1)
        a['hist_'+name+'_soft']=(w*ndtr((x-np.log1p(t[:,None]))/.18)).sum(axis=1)
    for k in [4,12,30]:
        v=powers[:,:k]
        for q in [.1,.25,.75,.9]:
            a[f'hist_q{int(q*100)}_{k}']=np.nanquantile(v,q,axis=1)/t
    # Conditional on yesterday and today both observed. No unobserved values filled with heat.
    has_prev=(d.days_since_prev.eq(1)&d.prior_count.ge(6))
    rise=(fr/d.prior_median_7.clip(lower=.01))
    status=rise.ge(2)&(fr-d.prior_median_7>=1)
    evt=status.where(has_prev).astype(float)
    reg=pd.DataFrame({'event':evt,'date':d.date,'change':d.log_change_1.where(has_prev)})
    agg=reg.groupby('date').agg(positive=('event','sum'),pairs=('event','count'),change=('change','median'))
    agg['freq']=(agg.positive+1)/(agg.pairs+12)
    agg['freq14']=(agg.positive.rolling('14D').sum()+1)/(agg.pairs.rolling('14D').sum()+12)
    for col in ['change','pairs','freq','freq14']:
        a['context_'+col]=d.date.map(agg[col])
        a['previous_cycle_'+col]=(d.date-pd.Timedelta(days=15)).map(agg[col])
    lag=evt.groupby(ids,sort=False)
    a['transition_past_pair_rate']=(lag.cumsum().groupby(ids).ffill().fillna(0)+1)/(evt.notna().groupby(ids).cumsum()+12)
    for w in [3,14,30]:
        a[f'transition_days_{w}']=window(has_prev.astype(float),ids,w,'mean')
        a[f'transition_median_{w}']=window(d.log_change_1.where(has_prev),ids,w,'median')
        a[f'transition_vol_{w}']=window(d.log_change_1.where(has_prev),ids,w,'std')
        a[f'transition_ratio_{w}']=window(fr.where(has_prev),ids,w,'median')/gate
    # Synchronized change in nearby cells, with no future-location selection.
    loc=d.assign(obs_rel=d.frp_median/d.prior_median_7.clip(lower=.01),expanded=fr*d.detections)
    cols=['obs_rel','frp_max','expanded','rolling_median_7','detections','frp_last']
    frame=loc.set_index(['date','grid_x','grid_y'])[cols]
    near=[]
    for dx in [-1,0,1]:
        for dy in [-1,0,1]:
            if dx or dy:
                idx=pd.MultiIndex.from_arrays([d.date,d.grid_x+dx,d.grid_y+dy],names=frame.index.names)
                near.append(frame.reindex(idx).to_numpy())
    near=np.stack(near,axis=1)
    for i,c in enumerate(cols):
        neighbors=pd.DataFrame(near[:,:,i])
        own=loc[c]
        mx=neighbors.max(axis=1)
        total=neighbors.sum(axis=1)+own
        ref=window(total,ids,7,'median')
        a['adj_peak_'+c]=mx
        a['adj_relative_'+c]=mx/gate
        a['adj_share_'+c]=own/total.clip(lower=.01)
        a['adj_spike_'+c]=total/ref.clip(lower=.01)
        a['adj_temporal_'+c]=total/gate
    # Short-lived vs persistent high values as of the forecast origin.
    for c in ['frp_max','frp_median','frp_last','ti4_median','thermal_band_difference','night_share','area','detections']:
        h=d[c]
        a['state_ewm_'+c]=h.groupby(ids,sort=False).ewm(span=3,adjust=False).mean().reset_index(level=0,drop=True)
        a['state_relative_'+c]=a['state_ewm_'+c]/gate
        a['state_displacement_'+c]=(h-window(h,ids,30,'mean'))/window(h,ids,30,'std').clip(lower=.01)
    out=pd.concat([d,pd.DataFrame(a,index=d.index)],axis=1).replace([np.inf,-np.inf],np.nan)
    assert len(out)==len(d) and out.columns.is_unique
    return out

def enhanced_splits(fn=temporal):
    rows=[]
    for n in LEARN+DEV:
        d=fn(load([n]))
        rows.append(eligible(d,'2018-01-01','2026-03-31'))
    panel=pd.concat(rows,ignore_index=True)
    return tuple(eligible(panel,s,e) for s,e in [
        ('2018-01-01','2025-08-31'),('2025-09-01','2025-11-30'),('2026-01-01','2026-03-31')])

def configs(d):
    _,full,small=sets(d)
    temporal_cols=[c for c in full if c.startswith(('hist_','transition_','adj_','state_','context_','previous_cycle_'))]
    quick=sorted(set(small+temporal_cols))
    yield 'temporal_xgb',xgb(4,440,.035,seed=723),quick,'flat'
    yield 'temporal_cat',cat(5,580,.035,seed=723),quick,'flat'
    yield 'temporal_regional',cat(6,420,.042,seed=127,weight=2),full,'regional'
    yield 'temporal_recent',xgb(4,520,.03,seed=398),full,'recent'
    yield 'temporal_small',xgb(3,400,.035,seed=888),temporal_cols+['trigger_mw','area','days_since_prev','rel_frp_median','prior_count','neighbor_observed_cells'],'flat'

if __name__=='__main__':
    data=enhanced_splits()
    run(configs,'second',data)
