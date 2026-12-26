"""Causal NOAA features. Today's information is available at end of UTC day.
The output includes unpaired days. Label filtering is kept outside inference.
"""
from pathlib import Path
import hashlib, json
import numpy as np
import pandas as pd
from pyproj import Transformer
from acquire import ROOT, HERE, REPORT, CFG, windows, path

RAW=ROOT/'data/raw'
CACHE=ROOT/'data/processed/risk_v2'
MODEL=ROOT/'models/risk_v2'
for folder in [REPORT,CACHE,MODEL]:
    folder.mkdir(exist_ok=True,parents=True)
PREVIOUS=json.loads((ROOT/'scripts/global_regions.json').read_text())
OLD={'permian':{'bbox':[-104,31,-102,33],'epsg':32613},**PREVIOUS['train']}
REGIONS={**OLD,**{n:dict(bbox=r[1],epsg=r[2]) for n,r in CFG['downloads'].items()}}
TEST=[n for n,r in CFG['downloads'].items() if r[0]=='test']
DEV=[n for n,r in CFG['downloads'].items() if r[0]=='dev']
LEARN=[r for r in REGIONS if r not in TEST and r not in DEV]
EXCLUDE={'grid_x','grid_y','cell_id','date','target_date','target_next_day_frp','region'}
def sha(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()

def validate_boxes():
    old=[r['bbox'] for r in [*REGIONS.values(),*PREVIOUS['fresh_holdout'].values()]]
    old.extend([[-104,47,-102,49],[46,29,48.5,31.5],[5,4,7,6]])
    for n in TEST:
        a,b,c,d=REGIONS[n]['bbox']
        assert sum(a<x2 and c>x1 and b<y2 and d>y1 for x1,y1,x2,y2 in old)==1,n
    assert len(TEST)==4
    assert not (set(LEARN)&set(DEV+TEST) or set(DEV)&set(TEST))

def files(name):
    if name in TEST and not (REPORT/'selection.json').is_file():
        raise RuntimeError('No test data access before selection lock')
    folders=[]
    if name=='permian':
        folders=[RAW/'firms',RAW/'firms_extension']
    elif name in OLD:
        folders=[RAW/'global_regions/train'/name]
    base=[f for folder in folders for f in folder.glob('VIIRS_NOAA*_SP_*.csv')
          if f.name.split('_')[3]<'2026-04-01']
    add=[path(j) for j in windows() if j[0]==name]
    if add:
        manifest=json.loads((REPORT/'manifest.json').read_text())
        assert manifest['protocol_sha256']==sha(HERE/'protocol.json')
        verified={r['path']:r['sha256'] for r in manifest['files'] if 'sha256' in r}
        for f in add:
            if not f.exists() or verified.get(str(f.relative_to(ROOT)))!=sha(f):
                raise ValueError(f'Unverified input {f.name} for {name}')
    assert base or add
    return sorted(set(base+add))

def pixels(name,paths):
    box=REGIONS[name]['bbox']
    cols=['latitude','longitude','frp','satellite','acq_date','acq_time','scan','track',
          'daynight','bright_ti4','bright_ti5','confidence']
    f=pd.concat([pd.read_csv(p,dtype={'acq_time':'string'},usecols=cols) for p in paths],ignore_index=True)
    for c in ['frp','latitude','longitude','scan','track','bright_ti4','bright_ti5']:
        f[c]=pd.to_numeric(f[c],errors='coerce')
    utc=pd.to_datetime(f.acq_date+' '+f.acq_time.str.zfill(4),format='%Y-%m-%d %H%M',utc=True,errors='coerce')
    f['date']=utc.dt.tz_localize(None).dt.normalize()
    f['hour']=utc.dt.hour+utc.dt.minute/60
    f=f.loc[f.date.notna()&f.frp.ge(0)&f.longitude.between(box[0],box[2])&
            f.latitude.between(box[1],box[3])].drop_duplicates(['satellite','acq_date','acq_time','latitude','longitude']).copy()
    if name not in TEST:
        f=f.loc[f.date<'2026-04-01'].copy()
    assert f.satellite.isin(['N20','N21']).all()
    proj=Transformer.from_crs(4326,REGIONS[name]['epsg'],always_xy=True)
    x,y=proj.transform(f.longitude.to_numpy(),f.latitude.to_numpy())
    f['grid_x']=(x//1000).astype(int)
    f['grid_y']=(y//1000).astype(int)
    f['cell_id']=f.grid_x.astype(str)+'_'+f.grid_y.astype(str)
    f['night']=f.daynight.eq('N').astype(int)
    f['high_conf']=f.confidence.eq('h').astype(int)
    f['low_conf']=f.confidence.eq('l').astype(int)
    f['n20']=f.satellite.eq('N20').astype(int)
    f['n21']=f.satellite.eq('N21').astype(int)
    f['edge']=np.minimum.reduce([x%1000,y%1000,1000-x%1000,1000-y%1000])
    f['pixel_area']=f.scan*f.track
    f['local_phase']=((f.hour+f.longitude/15)%12)-1.5
    f['local_phase']=(f.local_phase+6)%12-6
    f['night_frp']=f.frp.where(f.night.eq(1))
    f['day_frp']=f.frp.where(f.night.eq(0))
    return f.sort_values(['date','hour','satellite','latitude','longitude']).reset_index(drop=True)

def daily(f):
    d=f.groupby(['cell_id','date'],as_index=False,sort=True).agg(
        grid_x=('grid_x','first'),grid_y=('grid_y','first'),frp_median=('frp','median'),
        frp_max=('frp','max'),frp_mean=('frp','mean'),detections=('frp','size'),
        night_share=('night','mean'),high_conf_share=('high_conf','mean'),
        sensor_count=('satellite','nunique'),frp_std=('frp','std'),
        n20_share=('n20','mean'),n21_share=('n21','mean'),scan_median=('scan','median'),
        track_median=('track','median'),ti4_median=('bright_ti4','median'),
        ti5_median=('bright_ti5','median'),frp_first=('frp','first'),frp_last=('frp','last'),
        frp_min=('frp','min'),hour_last=('hour','last'),hour_first=('hour','first'),
        edge_min=('edge','min'),low_share=('low_conf','mean'),area=('pixel_area','mean'),
        phase=('local_phase','mean'),night_mw=('night_frp','median'),day_mw=('day_frp','median'),
        unique_powers=('frp','nunique'),peak_ti4=('bright_ti4','max'))
    d['sensor_family']=0
    return d.sort_values(['cell_id','date']).reset_index(drop=True)

def window(values,ids,n,how,minp=1):
    g=values.groupby(ids,sort=False)
    r=g.rolling(n,min_periods=minp) if n else g.expanding(min_periods=minp)
    return getattr(r,how)().reset_index(level=0,drop=True).reindex(values.index)

def engineer(d):
    d=d.copy().reset_index(drop=True)
    assert not d.duplicated(['cell_id','date']).any()
    assert d.equals(d.sort_values(['cell_id','date']).reset_index(drop=True))
    ids=d.cell_id
    g=d.groupby('cell_id',sort=False)
    fr=d.frp_median
    prev=g.frp_median.shift()
    a={'prior_count':g.cumcount(),'days_since_prev':(d.date-g.date.shift()).dt.days}
    for l in range(1,15):
        for c in ['frp_median','detections','frp_max']:
            a[f'{c}_lag{l}']=g[c].shift(l)
        a[f'days_ago{l}']=(d.date-g.date.shift(l)).dt.days
    for w in [3,7,14,30]:
        for op in ['min','max','mean','std','median']:
            a[f'rolling_{op}_{w}']=window(fr,ids,w,op)
        a[f'prior_median_{w}']=window(prev,ids,w,'median')
        a[f'rolling_count_{w}']=window(d.detections,ids,w,'mean')
    for op in ['mean','median']:
        a['expanding_'+op]=window(fr,ids,0,op)
    a['ewm_median_proxy']=g.frp_median.ewm(span=5,adjust=False).mean().reset_index(level=0,drop=True)
    a['log_change_1']=np.log1p(fr)-np.log1p(prev)
    a['log_change_7']=np.log1p(fr)-np.log1p(a['prior_median_7'])
    a['year_sin']=np.sin(2*np.pi*d.date.dt.dayofyear/365.25)
    a['year_cos']=np.cos(2*np.pi*d.date.dt.dayofyear/365.25)
    a['thermal_band_difference']=d.ti4_median-d.ti5_median
    d=pd.concat([d,pd.DataFrame(a)],axis=1)
    ix=['date','grid_x','grid_y']
    base=d.set_index(ix)[['frp_median','detections']]
    near=[]
    for dx in [-1,0,1]:
        for dy in [-1,0,1]:
            if dx or dy:
                idx=pd.MultiIndex.from_arrays([d.date,d.grid_x+dx,d.grid_y+dy],names=ix)
                near.append(base.reindex(idx).to_numpy())
    m=np.stack(near,axis=1)
    powers=pd.DataFrame(m[:,:,0])
    d['neighbor_observed_cells']=powers.count(axis=1)
    d['neighbor_detection_count']=np.nansum(m[:,:,1],axis=1)
    d['neighbor_median_frp']=powers.median(axis=1)
    d['neighbor_max_frp']=powers.max(axis=1)
    return d

def enrich(d):
    """Use only the current and earlier observations, even on days without labels."""
    ids=d.cell_id
    fr=d.frp_median
    ref=d.rolling_median_7
    gate=np.maximum(2*ref,ref+1)
    scale=gate.clip(lower=1)
    x={'trigger_mw':gate,'span_hours':d.hour_last-d.hour_first,'end_start':(d.frp_last-d.frp_first)/scale,
       'range_today':(d.frp_max-d.frp_min)/scale,'power_per_area':fr/d.area.clip(lower=.01),
       'hot_pixels_fraction':d.unique_powers/d.detections,'neighbor_contrast':(d.neighbor_median_frp-fr)/scale,
       'spatial_sum':d.neighbor_detection_count+d.detections,'log_threshold_gap':np.log1p(gate)-np.log1p(fr),
       'prior_rise':fr/d.prior_median_7.clip(lower=.01),'above_recent':(fr>=gate).astype(float),
       'pair_density':(d.days_ago7.clip(lower=7)/7)**-1,
       'obs_rate_3':3/d.days_ago3,'obs_rate_14':14/d.days_ago14,
       'normalized_trend':(d.rolling_median_3-d.rolling_median_14)/scale,
       'was_consecutive':d.days_since_prev.eq(1).astype(int)}
    def lag(s,k):
        return s.groupby(ids,sort=False).shift(k)
    for c in ['frp_median','frp_max','frp_last','frp_min','frp_first','frp_mean','night_mw','day_mw',
              'expanding_median','rolling_max_7','rolling_mean_7','rolling_std_7','rolling_std_30',
              'rolling_mean_30','rolling_median_30','neighbor_max_frp','ewm_median_proxy','neighbor_median_frp']:
        x['rel_'+c]=d[c]/scale
    for i in [1,2,3,4,5,6,7,10,14]:
        x['rel_lag'+str(i)]=d['frp_median_lag'+str(i)]/scale
    elevated=((fr>=2*d.prior_median_7)&((fr-d.prior_median_7)>=1)).astype(float)
    eligible=elevated.where((d.prior_count>=6)&d.days_since_prev.eq(1))
    x['last_elevated']=eligible
    x['elevated_today']=elevated
    x['log_delta']=np.log1p(fr)-np.log1p(d.prior_median_7)
    for w in [7,30,90]:
        x[f'event_rate_{w}']=window(eligible,ids,w,'mean')
        x[f'hot_frequency_{w}']=window(elevated,ids,w,'mean')
        x[f'varlog_{w}']=window(np.log1p(fr),ids,w,'std')
        x[f'night_frequency_{w}']=window(d.night_share,ids,w,'mean')
        x[f'neighbor_frequency_{w}']=window(d.neighbor_observed_cells.gt(0).astype(float),ids,w,'mean')
    for c in ['night_share','detections','neighbor_observed_cells','ti4_median','ti5_median','area',
              'scan_median','track_median','thermal_band_difference','hour_last','edge_min','high_conf_share']:
        x['diff_'+c]=d[c]-window(d[c],ids,14,'mean')
        x['prev_'+c]=lag(d[c],1)
    hist=np.column_stack([fr]+[d[f'frp_median_lag{i}'] for i in range(1,15)])
    for w in [3,7,15]:
        h=hist[:,:w]
        x[f'near_gate_{w}']=np.sum(h>=.8*gate.to_numpy()[:,None],axis=1)
        x[f'over_gate_{w}']=np.sum(h>=gate.to_numpy()[:,None],axis=1)
        x[f'mad_{w}']=np.nanmedian(np.abs(h-np.nanmedian(h,axis=1)[:,None]),axis=1)/scale
    # Typical ground-track repetition is 16 days. For tomorrow's footprint use only
    # archived measurements made 15, 31 or 47 calendar days BEFORE the origin.
    # This is a proxy, not a measured future overpass. Reference NASA CERES, Oct 2023.
    daily_cols=['frp_median','scan_median','track_median','night_share','n20_share','detections','area','phase']
    lookup=d.set_index(['cell_id','date'])[daily_cols]
    for k in [15,31,47]:
        offset=d.date-pd.Timedelta(days=k)
        ix=pd.MultiIndex.from_arrays([ids,offset],names=['cell_id','date'])
        matched=lookup.reindex(ix)
        for c in daily_cols:
            x[f'cycle_{k}_{c}']=matched[c].to_numpy()
        x[f'cycle_ratio_{k}']=matched.frp_median.to_numpy()/scale
    reg=d.groupby('date',sort=True)[['frp_median','area','night_share','scan_median','n20_share','phase']].median()
    reg['seen']=d.groupby('date').size()
    for c in reg:
        x['reg_'+c]=d.date.map(reg[c])
        x['reg_prev_cycle_'+c]=(d.date-pd.Timedelta(days=15)).map(reg[c])
    x['phase_change_proxy']=x['reg_prev_cycle_phase']-x['reg_phase']
    for z in [0,1]:
        sub=d.loc[d.night_share.eq(z)]
        for col in ['area','track_median','phase','scan_median']:
            daystat=sub.groupby('date')[col].median()
            x[f'geom_{z}_{col}']=(d.date-pd.Timedelta(days=15)).map(daystat)
    return pd.concat([d,pd.DataFrame(x,index=d.index)],axis=1).replace([np.inf,-np.inf],np.nan)

def targets(d):
    # Build labels only after input generation. Preserve all origins for coverage.
    out=d.copy()
    out['target_date']=d.date+pd.Timedelta(days=1)
    g=d.groupby('cell_id',sort=False)
    out['target_next_day_frp']=g.frp_median.shift(-1).where(g.date.shift(-1).eq(out.target_date))
    return out

def label(d):
    y=d.target_next_day_frp.to_numpy()
    r=d.rolling_median_7.to_numpy()
    assert np.isfinite(y).all() and np.isfinite(r).all()
    return ((y>=2*r)&(y-r>=1)).astype('int8')

def build(name):
    validate_boxes()
    paths=files(name)
    f=pixels(name,paths)
    d=daily(f)
    if not len(d):
        raise ValueError(f'No valid observations in {name}')
    z=targets(enrich(engineer(d)))
    z['region']=name
    # All periods and unlabelled observations kept until dataset slicing.
    file=CACHE/(name+'.parquet')
    z.to_parquet(file,index=False)
    audit=dict(region=name,role='test' if name in TEST else ('dev' if name in DEV else 'fit'),
               files=len(paths),pixels=len(f),days=len(d),cells=d.cell_id.nunique(),
               first=str(f.date.min().date()),last=str(f.date.max().date()),
               rows_with_zero_frp=int(f.frp.eq(0).sum()),parquet_sha=sha(file),
               features_sha=sha(HERE/'features.py'),source_sha={str(s.relative_to(ROOT)):sha(s) for s in paths})
    (REPORT/f'{name}-inputs.json').write_text(json.dumps(audit,indent=2)+'\n')
    print(name,len(f),'pixels',len(d),'cell days',d.cell_id.nunique(),'cells',flush=True)
    return z

def load(names):
    frames=[]
    for n in names:
        if n in TEST and not (REPORT/'selection.json').is_file():
            raise RuntimeError('No test data access before selection lock')
        audit=json.loads((REPORT/f'{n}-inputs.json').read_text())
        file=CACHE/(n+'.parquet')
        assert audit['parquet_sha']==sha(file) and audit['features_sha']==sha(HERE/'features.py')
        frames.append(pd.read_parquet(file))
    return pd.concat(frames,ignore_index=True)

def eligible(d,lo,hi):
    return d.loc[d.prior_count.ge(5)&d.target_next_day_frp.notna()&
                 d.target_date.between(lo,hi)].reset_index(drop=True)

if __name__=='__main__':
    for name in LEARN+DEV:
        build(name)
