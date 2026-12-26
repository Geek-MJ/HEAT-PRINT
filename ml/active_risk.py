"""Region-specific risk forecasts. The benchmark artifacts stay immutable."""
from pathlib import Path
from functools import lru_cache
import sys,json,joblib
import pandas as pd
import numpy as np
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'experiments/risk_v2'))
from features import daily,engineer,enrich,sha
from scoring import predict
from auxiliary import combine
from temporal import temporal

def read_snapshot(region,paths,origin):
    box=region["bbox"]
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
    f=f.loc[f.date.le(origin)].copy()
    if not f.satellite.isin(['N20','N21','N','SNPP','S-NPP']).all():
        raise ValueError('Unrecognized satellite')
    if f.empty:
        raise ValueError('No valid pixels before origin')
    proj=Transformer.from_crs(4326,region['epsg'],always_xy=True)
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


@lru_cache(maxsize=2)
def load_bundle(aux):
    v=ROOT/'reports/risk_v2/selection.json' if aux else ROOT/'reports/risk_v3/lock.json'
    key='model_hash' if aux else 'noaa_sha'
    file=ROOT/'models/risk_v2'/('selected.joblib' if aux else 'selected_noaa.joblib')
    if sha(file)!=json.loads(v.read_text())[key]:
        raise RuntimeError('Risk model checksum mismatch. Keep previous export.')
    return joblib.load(file)

def upgrade(live,regions,origin):
    out=live.copy()
    out['risk_version']='global_v1'
    out.loc[out.risk_probability.isna(),'risk_version']='unavailable'
    if set(pd.to_datetime(out.observation_date))!={origin}:
        raise ValueError('Stale forecast origins in regional snapshot')
    if out.duplicated(['region','cell_id']).any():
        raise ValueError('Duplicate forecast cell')
    for n,g in out.groupby('region'):
        if n=='permian':
            continue
        sel=g[g.source_family.eq('NOAA20/21 VIIRS')&g.prior_count.ge(5)]
        if not len(sel):
            continue
        paths=sorted((ROOT/'data/raw/global_regions/live'/n).glob('VIIRS_*_NRT_*.csv'))
        if not paths:
            raise RuntimeError('Snapshot missing for '+n)
        f=read_snapshot(regions[n],paths,origin)
        family=f.satellite.isin(['N20','N21'])
        main=f.loc[family].copy()
        other=f.loc[~family].copy()
        d=enrich(engineer(daily(main)))
        d['region']=n
        available=bool(other.date.ge(origin-pd.Timedelta(days=6)).any())
        if available:
            sn=other.groupby(['grid_x','grid_y','date'],as_index=False).agg(
                mw=('frp','median'),last=('frp','last'),peak=('frp','max'),night=('night','mean'),
                area=('pixel_area','mean'),hour=('hour','last'),count=('frp','size'))
            d=combine(temporal(d),sn)
        model=load_bundle(available)
        now=d[d.date.eq(origin)&d.prior_count.ge(5)].set_index('cell_id')
        if set(sel.cell_id)!=set(now.index):
            raise ValueError('Mismatched active NOAA cell set in '+n)
        now=now.loc[sel.cell_id]
        np.testing.assert_allclose(now.frp_median,sel.frp_median,rtol=1e-6,atol=1e-6)
        np.testing.assert_array_equal(now.prior_count,sel.prior_count)
        p=predict(model,now)
        if not (np.isfinite(p)&(p>=0)&(p<=1)).all():
            raise ValueError('Invalid risk probability')
        out.loc[sel.index,'risk_probability']=p
        out.loc[sel.index,'risk_version']='regional_v2_aux' if available else 'regional_v2_noaa'
    return out

LABELS={
    'regional_v2_noaa':'Rolling historical median with NOAA-only XGBoost/CatBoost risk blend (V2, experimental NRT transfer)',
    'regional_v2_aux':'Rolling historical median with NOAA and S-NPP contextual XGBoost/CatBoost risk blend (V2, experimental NRT transfer)',
    'global_v1':'Rolling historical median with global XGBoost conditional risk (V1)',
    'unavailable':'Insufficient observation history'
}

def metadata(out,summary):
    """Retain V1 evidence and attach scores for both active regional paths."""
    from datetime import datetime,timezone
    b=json.loads((ROOT/'reports/ai-model-freeze.json').read_text())
    b['version']='heatprint-regional-risk-v2'
    for name in ['ml/32_ranked_investigation.py','ml/active_risk.py',
                 'models/risk_v2/selected.joblib','models/risk_v2/selected_noaa.joblib']:
        b['artifacts'][name]=sha(ROOT/name)
    b['decision']='Use the verified V2 regional ranking on eligible non-Permian NOAA rows. Select the NOAA-only V2 predictor if the region has no S-NPP readings in the last seven UTC days. Keep Permian CatBoost, existing intensity forecasts and S-NPP-only V1 outputs. Historic replay remains V1.'
    b['reports']+=['reports/risk_v2/holdout.json','reports/risk_v3/holdout.json','reports/risk_v3/verified.json']
    b['active_risk_models']=summary['risk_models']
    b['computed_at_utc']=datetime.now(timezone.utc).isoformat()
    (out/'model_version.json').write_text(json.dumps(b,indent=2)+'\n')
    benchmark=json.loads((ROOT/'reports/frozen-ai-track-record.json').read_text())
    verified=json.loads((ROOT/'reports/risk_v3/verified.json').read_text())
    assert verified['status']=='pass'
    benchmark['regional_v2']={'combined_sensors_10_regions':verified['combined_v1_v2_only'],
        'noaa_only_6_regions':verified['second']['models']['noaa'],
        'scope':'Retrospective paired observations. Independent archive scores are not near-real-time performance guarantees. V1 historical replay is unchanged.'}
    (out/'benchmark.json').write_text(json.dumps(benchmark,indent=2,allow_nan=False)+'\n')
