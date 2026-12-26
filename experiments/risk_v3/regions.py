from pathlib import Path
import sys, json
V3=Path(__file__).resolve().parent
sys.path.insert(0,str(V3.parent/'risk_v2'))
import acquire
from features import ROOT,RAW,PREVIOUS,REGIONS as PREV_REGIONS,sha,MODEL as M2,REPORT as R2,CACHE as C2
from aux_download import check as aux_check
from expand import EXTRA
import pandas as pd
import numpy as np
CONFIG=json.loads((V3/'protocol.json').read_text())
TEST=list(CONFIG['downloads'])
R=ROOT/'reports/risk_v3'
P=ROOT/'data/processed/risk_v3'
M=ROOT/'models/risk_v3'
DATA=ROOT/'data/raw/risk_v3'
for f in [R,P,M,DATA]:
    f.mkdir(parents=True,exist_ok=True)

def geography():
    src=ROOT/'data/processed/annual_flare_estimates.parquet'
    raw=pd.read_parquet(src)
    d=raw[raw.Year.eq(2023)&raw.lat.between(-60,68)&raw.BCM.gt(0)].drop_duplicates(['lat','lon']).copy()
    d['x']=3*(d.lon//3)
    d['y']=3*(d.lat//3)
    boxes=[r['bbox'] for r in [*PREV_REGIONS.values(),*PREVIOUS['fresh_holdout'].values()]]+[v[1] for v in EXTRA.values()]+[[-104,47,-102,49],[46,29,48.5,31.5],[5,4,7,6]]
    ranking={}
    for name,(a,b,c,h) in zip(TEST,CONFIG['windows'],strict=True):
        s=d.loc[d.x.ge(a)&d.x.lt(c)&d.y.ge(b)&d.y.lt(h)]
        score=s.groupby(['x','y']).BCM.agg(['size','sum']).reset_index().sort_values('sum',ascending=False)
        for row in score.itertuples():
            if row.size<10 or any(row.x<r+.25 and row.x+3>l-.25 and row.y<t+.25 and row.y+3>v-.25 for l,v,r,t in boxes):
                continue
            box=[int(row.x),int(row.y),int(row.x+3),int(row.y+3)]
            assert box==CONFIG['downloads'][name][1],(name,box)
            ranking[name]=dict(box=box,catalog_sites=int(row.size),catalog_bcm=float(row.sum))
            break
    assert len(ranking)==6
    return dict(catalog_hash=sha(src),regions=ranking)

def setup():
    original=acquire.validate
    def validate(raw,job):
        return (aux_check if job[2]=='VIIRS_SNPP_SP' else original)(raw,job)
    acquire.CFG=CONFIG
    acquire.HERE=V3
    acquire.SENSORS=('VIIRS_NOAA20_SP','VIIRS_NOAA21_SP','VIIRS_SNPP_SP')
    acquire.REPORT=R
    acquire.OUT=DATA
    acquire.validate=validate

if __name__=='__main__':
    if (R/'lock.json').exists():
        raise SystemExit('Locked')
    (R/'geographic_selection.json').write_text(json.dumps(geography(),indent=2)+'\n')
    print('Verified catalog selection and spatial separation')
    setup()
    acquire.main()
