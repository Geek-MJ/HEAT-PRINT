"""Supplemental training-only archive from tropical and high-latitude regions."""
import acquire
import features
from features import *
from train import sets,xgb,cat,run,split
from temporal import temporal
from scoring import original_bundle
import argparse

# Chosen from the 2023 historical flare catalog for additional latitude coverage.
EXTRA={'yamal': ['fit',[74,64,79,67],32643,'2025-03-01','2025-05-31'],
       'ecuador':['fit',[-78,-1.5,-75,1],32618,'2025-06-01','2025-08-31'],
       'congo':['fit',[10,-7,14,-4],32733,'2025-06-01','2025-08-31']}
def init():
    for name,(_,box,epsg,start,end) in EXTRA.items():
        assert end<='2025-08-31'
        a,b,c,d=box
        for other in REGIONS.values():
            l,v,r,u=other['bbox']
            assert not (a<r and c>l and b<u and d>v)
        REGIONS[name]=dict(bbox=box,epsg=epsg)
    validate_boxes()
    acquire.CFG={'downloads':EXTRA}
    acquire.OUT=RAW/'risk_v2_expansion'
    acquire.REPORT=REPORT/'expansion'
    acquire.REPORT.mkdir(exist_ok=True,parents=True)
    (acquire.REPORT/'regions.json').write_text(json.dumps(EXTRA,indent=2)+'\n')

def extra_data():
    manifest=json.loads((acquire.REPORT/'manifest.json').read_text())
    assert manifest['processed']==manifest['expected'] and not manifest['failures']
    verified={r['path']:r['sha256'] for r in manifest['files']}
    additional=[]
    for n in EXTRA:
        paths=[acquire.path(j) for j in acquire.windows() if j[0]==n]
        assert all(verified[str(f.relative_to(ROOT))]==sha(f) for f in paths)
        f=pixels(n,paths)
        assert f.date.max()<=pd.Timestamp('2025-08-31')
        d=targets(enrich(engineer(daily(f))))
        d['region']=n
        z=eligible(d,'2018-01-01','2025-08-31')
        print(n,len(f),'observations',len(z),'paired',int(label(z).sum()),'events')
        additional.append(z)
    return pd.concat(additional,ignore_index=True)

def configs(d):
    _,full,small=sets(d)
    yield 'expanded_xgb',xgb(4,400,.035),full,'flat'
    yield 'expanded_cat',cat(5,460,.04),small,'flat'
    yield 'expanded_regional',xgb(4,435,.036,seed=575),full,'regional'
    yield 'expanded_recent',cat(6,410,.04,seed=611),full,'recent'

if __name__=='__main__':
    if (REPORT/'selection.json').exists():
        raise SystemExit('Selection already locked')
    init()
    acquire.main()
    z=extra_data()
    a,b,c=split()
    assert set(z.region).isdisjoint(set(a.region)|set(b.region)|set(c.region)|set(TEST))
    t=pd.concat([a,z],ignore_index=True)
    assert t.target_date.max()<=b.date.min() and set(t.columns)==set(a.columns)
    report=dict(rows=len(t),additional_rows=len(z),regions=z.region.value_counts().to_dict(),
                additional_positives=int(label(z).sum()),train_end=str(t.target_date.max().date()),
                first_day=str(z.target_date.min().date()))
    (REPORT/'expansion/audit.json').write_text(json.dumps(report,indent=2)+'\n')
    run(configs,'expanded',(t,b,c))
