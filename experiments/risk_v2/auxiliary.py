"""Separate, same-day S-NPP contextual measurements. NOAA labels are unchanged."""
from features import *
from aux_download import auxiliary_jobs
from train import sets,run,cat,xgb
from temporal import temporal,enhanced_splits

def aux_files(name):
    if name in TEST and not (REPORT/'selection.json').is_file():
        raise RuntimeError('No test data access before selection lock')
    paths=[]
    if name=='permian':
        paths=[p for p in (RAW/'firms_snpp').glob('VIIRS_SNPP_SP_*.csv')
               if '2018-03-01'<=p.name.split('_')[3]<'2026-04-01']
    elif name in OLD:
        paths=list((RAW/'global_regions/train'/name).glob('VIIRS_SNPP_SP_*.csv'))
    add=[RAW/'risk_v2_aux'/name/f'{sensor}_{start}_{n}d.csv'
         for region,_,sensor,start,n in auxiliary_jobs() if region==name]
    if add:
        manifest=json.loads((REPORT/'aux/manifest.json').read_text())
        assert manifest['protocol_sha256']==sha(HERE/'protocol.json')
        verified={r['path']:r['sha256'] for r in manifest['files'] if 'sha256' in r}
        for f in add:
            if not f.exists() or verified.get(str(f.relative_to(ROOT)))!=sha(f):
                raise ValueError(f'Unverified auxiliary input {f.name} for {name}')
    assert paths or add
    return sorted(set(paths+add))

def aux_daily(name):
    paths=aux_files(name)
    box=REGIONS[name]['bbox']
    cols=['acq_date','acq_time','satellite','latitude','longitude','frp','scan','track','daynight']
    f=pd.concat([pd.read_csv(p,dtype={'acq_time':'string'},usecols=cols) for p in paths],ignore_index=True)
    for c in ['frp','scan','track','longitude','latitude']:
        f[c]=pd.to_numeric(f[c],errors='coerce')
    utc=pd.to_datetime(f.acq_date+' '+f.acq_time.str.zfill(4),format='%Y-%m-%d %H%M',utc=True,errors='coerce')
    f['date']=utc.dt.tz_localize(None).dt.normalize()
    f['hour']=utc.dt.hour+utc.dt.minute/60
    f=f.loc[f.date.notna()&f.frp.ge(0)&f.longitude.between(box[0],box[2])&
            f.latitude.between(box[1],box[3])].drop_duplicates(['satellite','acq_date','acq_time','latitude','longitude']).copy()
    if name not in TEST:
        f=f.loc[f.date<'2026-04-01'].copy()
    assert f.satellite.isin(['N','SNPP','S-NPP']).all()
    proj=Transformer.from_crs(4326,REGIONS[name]['epsg'],always_xy=True)
    x,y=proj.transform(f.longitude.to_numpy(),f.latitude.to_numpy())
    f['grid_x']=(x//1000).astype(int)
    f['grid_y']=(y//1000).astype(int)
    f['night']=f.daynight.eq('N').astype(int)
    f['area']=f.scan*f.track
    d=f.sort_values(['date','hour']).groupby(['grid_x','grid_y','date'],as_index=False).agg(
      mw=('frp','median'),last=('frp','last'),peak=('frp','max'),night=('night','mean'),
      area=('area','median'),hour=('hour','last'),count=('frp','size'))
    audit=dict(name=name,pixels=len(f),days=len(d),files=len(paths),sources={str(p.relative_to(ROOT)):sha(p) for p in paths})
    (REPORT/f'{name}-snpp.json').write_text(json.dumps(audit,indent=2)+'\n')
    return d

def combine(d,snpp):
    coords=['grid_x','grid_y','date']
    joined=d[coords].merge(snpp,how='left',on=coords,validate='one_to_one')
    x=joined.drop(columns=coords).add_prefix('aux_')
    x['aux_present']=x.aux_mw.notna().astype(float)
    x['aux_recent']=window(x.aux_present,d.cell_id,14,'mean')
    x['aux_median']=window(x.aux_mw,d.cell_id,14,'median')
    x['aux_peak14']=window(x.aux_mw,d.cell_id,14,'max')
    x['aux_logdiff']=np.log1p(x.aux_mw)-np.log1p(d.frp_median)
    x['aux_two_last']=x.aux_last.where(x.aux_hour.gt(d.hour_last),d.frp_last)
    x['aux_different_hour']=(x.aux_hour-d.hour_last).abs()
    x['aux_same_night']=x.aux_night-d.night_share
    x['aux_area_difference']=x.aux_area-d.area
    grid=snpp.set_index(coords).mw
    nb=[]
    for dx in [-1,0,1]:
        for dy in [-1,0,1]:
            if dx or dy:
                idx=pd.MultiIndex.from_arrays([d.grid_x+dx,d.grid_y+dy,d.date],names=coords)
                nb.append(grid.reindex(idx).to_numpy())
    around=pd.DataFrame(np.column_stack(nb))
    x['aux_adjacent_mw']=around.median(axis=1)
    x['aux_max_adjacent']=around.max(axis=1)
    x['aux_adjacent_cells']=around.count(axis=1)
    for c in ['mw','last','peak','median','peak14','two_last','adjacent_mw','max_adjacent']:
        x['aux_rel_'+c]=x['aux_'+c]/d.trigger_mw
    return pd.concat([d,x],axis=1)

def more_features(d):
    assert d.region.nunique()==1
    return combine(temporal(d),aux_daily(d.region.iloc[0]))

def configs(d):
    _,full,small=sets(d)
    extras=[c for c in full if c.startswith('aux_')]
    medium=sorted(set(small+extras+[c for c in full if c.startswith(('hist_','transition_','adj_'))]))
    no_temp=sorted(set(sets(load(['suez']))[1]+extras))
    yield 'aux_xgb',xgb(4,460,.033),no_temp,'flat'
    yield 'aux_compact',cat(5,500,.04),small+extras,'flat'
    yield 'aux_hist',xgb(4,360,.045,seed=91),medium,'regional'
    yield 'aux_cat',cat(6,480,.035,seed=773),full,'recent'
    yield 'aux_all',xgb(5,410,.035,seed=10),full,'flat'
    yield 'aux_weighted',cat(5,430,.04,seed=13,weight=3),medium,'flat'

if __name__=='__main__':
    data=enhanced_splits(more_features)
    for part,val in zip(['fit','cal','dev'],data):
        val.to_parquet(CACHE/(part+'_augmented.parquet'),index=False)
        print(part,len(val),'same-day S-NPP coverage',round(float(val.aux_present.mean()),4))
    run(configs,'auxiliary',data)
