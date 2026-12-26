"""Reproducible checks against V1, paired labels and truncated raw histories."""
import argparse
from auxiliary import aux_daily,combine
from temporal import temporal
from features import *
from train import split
from scoring import original_bundle

def check_prefix(name,cutoff,include_aux=False):
    f=pixels(name,files(name))
    partial=f.loc[f.date.le(cutoff)].copy()
    assert len(partial) and len(partial)<len(f)
    base=load([name])
    original=temporal(base)
    subset=targets(enrich(engineer(daily(partial))))
    subset['region']=name
    subset=temporal(subset)
    if include_aux:
        aux=aux_daily(name)
        original=combine(original,aux)
        subset=combine(subset,aux.loc[aux.date.le(cutoff)])
    original=original.loc[original.date.le(cutoff)].reset_index(drop=True)
    cols=sorted(set(original)-EXCLUDE)
    keys=['cell_id','date']
    pd.testing.assert_frame_equal(original[keys],subset[keys],check_dtype=False)
    np.testing.assert_allclose(original[cols].to_numpy(float),subset[cols].to_numpy(float),rtol=1e-6,atol=1e-6,equal_nan=True)
    assert subset.loc[subset.date.eq(cutoff),'target_next_day_frp'].isna().all()
    return dict(region=name,cutoff=cutoff,observed_days=len(original),n_features=len(cols),aux=include_aux)

def label_test(name):
    d=load([name])
    expected=d[['cell_id','date','frp_median']].copy()
    expected['date']-=pd.Timedelta(days=1)
    expected=expected.rename(columns={'frp_median':'check_tomorrow'})
    audit=d.merge(expected,on=['cell_id','date'],how='left',validate='one_to_one')
    assert np.allclose(audit.target_next_day_frp,audit.check_tomorrow,equal_nan=True)
    assert (d.target_date-d.date).dt.days.eq(1).all()
    assert np.array_equal(d.groupby('cell_id').cumcount(),d.prior_count)
    assert d.sensor_family.eq(0).all()
    q=eligible(d,'2018-01-01','2026-03-31')
    assert np.array_equal(label(q),((q.target_next_day_frp>=2*q.rolling_median_7)&
                                   (q.target_next_day_frp-q.rolling_median_7>=1)).astype(int))
    return dict(records=len(d),pairs=len(q),events=int(label(q).sum()))

def main(aux):
    if (REPORT/'selection.json').exists():
        raise SystemExit('Development audit already locked')
    validate_boxes()
    check={}
    artifacts=json.loads((ROOT/'reports/ai-model-freeze.json').read_text())['artifacts']
    for path,expected in artifacts.items():
        assert sha(ROOT/path)==expected,path
    check['frozen_hashes']=len(artifacts)
    check['separated_regions']=TEST
    old=pd.read_parquet(ROOT/'data/processed/noaa_full_daily_features.parquet',filters=[('date','<',pd.Timestamp('2026-04-01'))])
    old=old.sort_values(['cell_id','date']).reset_index(drop=True)
    new=load(['permian'])
    assert (old[['cell_id','date']]==new[['cell_id','date']]).all().all()
    cols=original_bundle()['features']
    np.testing.assert_allclose(old[cols].to_numpy(float),new[cols].to_numpy(float),rtol=1e-6,atol=1e-6,equal_nan=True)
    check['v1_parity']={'n':len(old),'features':len(cols)}
    check['targets']={n:label_test(n) for n in LEARN+DEV}
    check['prefix']=[]
    for name,cutoff in [('kirkuk','2026-02-08'),('suez','2026-03-10'),('uae','2025-08-15')]:
        a=check_prefix(name,cutoff,aux)
        print('Truncation test passed',a)
        check['prefix'].append(a)
    for k,data in zip(['fit','cal','dev'],split()):
        check[k]=dict(pairs=len(data),events=int(label(data).sum()),first=str(data.target_date.min().date()),
                      last=str(data.target_date.max().date()),regions=sorted(data.region.unique()))
    check['status']='pass'
    (REPORT/('checks_aux.json' if aux else 'checks.json')).write_text(json.dumps(check,indent=2)+'\n')
    print(check['v1_parity'],check['status'])

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--aux',action='store_true')
    main(parser.parse_args().aux)
