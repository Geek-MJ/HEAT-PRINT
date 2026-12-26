"""Rebuild the six-region NOAA-only evaluation from raw files, then compare four rankings on identical rows.

    .venv/bin/python experiments/ranking_comparison/run.py

Reads raw NASA files, frozen models and locked reports. Writes only reports/ranking_comparison/. Nothing is trained.
"""
from datetime import datetime, timezone
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'risk_v3'))
from regions import ROOT, TEST, R, P, M2, setup, json, np, pd, sha  # noqa: E402
import test_external as ext  # noqa: E402
from features import pixels, label  # noqa: E402
from scoring import predict  # noqa: E402
import acquire, joblib  # noqa: E402
from sklearn.metrics import average_precision_score, roc_auc_score  # noqa: E402
from sklearn.neighbors import BallTree  # noqa: E402

OUT = ROOT / 'reports/ranking_comparison'
TIER = {'review_first': 0, 'watch': 1, 'routine_observed': 2}
EARTH_M = 6371008.8


def passes(g):
    """Same approximation as production: a gap of 45 minutes or more starts a new pass of the same satellite."""
    n = 0
    for _, q in g.groupby('satellite'):
        n += 1 + int(q.utc.sort_values().diff().dt.total_seconds().ge(45 * 60).sum())
    return n


def replay_rule(x, f, tree):
    """The production priority rule (ml/32_ranked_investigation.py) for every origin, from data up to that day."""
    f = f.copy()
    f['utc'] = f.date + pd.to_timedelta((f.hour * 60).round(), unit='min')
    f['dist'] = tree.query(np.radians(f[['latitude', 'longitude']].to_numpy()), k=1)[0][:, 0] * EARTH_M
    day = f.groupby(['cell_id', 'date']).agg(dist=('dist', 'min')).reset_index()
    day['passes'] = f.groupby(['cell_id', 'date'])[['satellite', 'utc']].apply(passes).to_numpy()
    full = x['all']
    full = full.assign(up=(full.frp_median >= 2 * full.prior_median_7) & (full.frp_median - full.prior_median_7 >= 1) & full.prior_count.ge(5)).merge(day, on=['cell_id', 'date'], validate='one_to_one')
    groups, rows = dict(tuple(full.groupby('cell_id'))), []
    for r in x['origins'].itertuples():
        h = groups[r.cell_id]; w = h[h.date.between(r.date - pd.Timedelta(days=29), r.date)]
        now, before = w[w.date.eq(r.date)].iloc[0], w[w.date.lt(r.date)]
        days, near = len(w), w.dist.min()
        unmatched = near > 375
        rows.append({'escalation': bool(now.up), 'corroborated': bool(now.passes >= 2 or before.up.any()), 'unmatched': unmatched, 'persistent': unmatched and days >= 3, 'strong': unmatched and days >= 7 and near > 1000})
    q = pd.concat([x['origins'].reset_index(drop=True), pd.DataFrame(rows)], axis=1)
    # Model rank inside this region on this day, as production does.
    q = q.sort_values(['date', 'ml', 'cell_id'], ascending=[True, False, True])
    n = q.groupby('date').ml.transform('size'); q['watch'] = n.ge(10) & (q.groupby('date').cumcount() + 1).le(np.ceil(n * .1))
    first = q.strong | (q.escalation & q.corroborated & q.watch)
    q['priority'] = np.where(first, 'review_first', np.where(q.escalation | q.watch | q.unmatched, 'watch', 'routine_observed'))
    q['via'] = np.where(q.strong, 'persistent_uncatalogued', np.where(first, 'confirmed_rise', ''))
    return q


def rebuild():
    ext.verify()
    setup()
    model = joblib.load(M2 / 'selected_noaa.joblib')
    manifest = {r['path']: r['sha256'] for r in json.loads((R / 'manifest.json').read_text())['files']}
    cat = pd.read_parquet(ROOT / 'data/processed/annual_flare_estimates.parquet')
    lat, lon = pd.to_numeric(cat.lat, errors='coerce'), pd.to_numeric(cat.lon, errors='coerce')
    ok = lat.between(-90, 90) & lon.between(-180, 180)
    assert pd.to_numeric(cat.Year, errors='coerce').max() <= 2025
    tree = BallTree(np.radians(np.c_[lat[ok], lon[ok]]), metric='haversine')
    out, cut = [], pd.Timestamp('2026-08-03')
    for name in TEST:
        d, sn = ext.read_days(name, manifest)
        x = ext.inputs(name, d, sn)
        cols = [c for c in x if not c.startswith('aux_')]
        x['ml'] = predict(model, x[cols])
        early = ext.inputs(name, d[d.date <= cut].reset_index(drop=True), sn[sn.date <= cut])
        np.testing.assert_allclose(x.ml[x.date.le(cut)], predict(model, early[[c for c in early if not c.startswith('aux_')]]), atol=1e-6)
        feats = ext.enrich(ext.engineer(d))
        f = pixels(name, [acquire.path(j) for j in acquire.windows() if j[0] == name and 'NOAA' in acquire.path(j).name])
        q = replay_rule({'all': feats, 'origins': x[['region', 'cell_id', 'date', 'prior_count', 'frp_median', 'rolling_median_7', 'prior_median_7', 'ml']]}, f, tree)
        q['target_date'] = q.date + pd.Timedelta(days=1)
        nxt = d[['cell_id', 'date', 'frp_median']].rename(columns={'date': 'target_date', 'frp_median': 'target_next_day_frp'})
        out.append(q.merge(nxt, on=['cell_id', 'target_date'], how='left', validate='one_to_one'))
        print(name, len(q), 'origins', flush=True)
    q = pd.concat(out, ignore_index=True)
    q['event'] = np.nan
    seen = q.target_next_day_frp.notna()
    q.loc[seen, 'event'] = label(q[seen]).astype(float)
    q['intensity'], q['anomaly'], q['rise'] = q.frp_median, q.frp_median / q.prior_median_7.clip(lower=.01), q.frp_median - q.prior_median_7
    # One number that sorts exactly like the production queue.
    q['heatprint'] = -(q.priority.map(TIER) * 4 + (~q.persistent) * 2) + q.ml
    return q


def against_lock(q):
    """The rebuilt rows must equal the stored evaluation, and the headline counts must equal the locked report."""
    s = pd.read_parquet(P / 'test_scores.parquet')
    j = s.merge(q, on=['region', 'cell_id', 'date'], suffixes=('_old', ''), validate='one_to_one')
    assert len(j) == len(s) == len(q)
    np.testing.assert_allclose(j.ml, j.noaa, atol=1e-6); np.testing.assert_allclose(j.anomaly, j.ratio, rtol=1e-9)
    assert (j.event.isna() == j.event_old.isna()).all() and (j.event.dropna().astype(int) == j.event_old.dropna().astype(int)).all()
    return {'rows_equal_to_stored_evaluation': len(j), 'largest_probability_difference': float(np.abs(j.ml - j.noaa).max())}


def top(y, s, k):
    return y[np.argsort(-s, kind='stable')[:k]]


def score(d, m):
    y, s = d.event.to_numpy(int), d[m].to_numpy(float); k = int(np.ceil(.1 * len(y))); hit = int(top(y, s, k).sum())
    return {'auroc': float(roc_auc_score(y, s)), 'average_precision': float(average_precision_score(y, s)), 'reviewed': k, 'elevated_found': hit, 'precision': hit / k, 'recall': hit / int(y.sum())}


def daily(q, m, budget):
    """The list is fixed per day over all places, before outcomes are joined. Places not seen again stay unknown."""
    p = q.sort_values(['date', m, 'region', 'cell_id'], ascending=[True, False, True, True]); n = p.groupby('date')[m].transform('size')
    pick = p[p.groupby('date').cumcount() < (np.ceil(n * .1) if budget == 'tenth' else budget)]; seen = pick[pick.event.notna()]
    return {'listed': len(pick), 'seen_again': len(seen), 'unknown': len(pick) - len(seen), 'elevated_found': int(seen.event.sum()), 'precision_among_seen_again': float(seen.event.mean())}


def bootstrap(d, methods, draws=2000):
    dates = pd.date_range(d.target_date.min(), d.target_date.max()); by = [np.flatnonzero(d.target_date.eq(t)) for t in dates]
    y, S = d.event.to_numpy(int), {m: d[m].to_numpy(float) for m in methods}; rng, n = np.random.default_rng(2026), len(dates); out = {m: [] for m in methods}
    for _ in range(draws):
        start = rng.integers(0, n, size=-(-n // 7)); ix = np.concatenate([by[t] for t in ((start[:, None] + np.arange(7)) % n).ravel()[:n]]); k = int(np.ceil(.1 * len(ix)))
        for m in methods:
            out[m].append(top(y[ix], S[m][ix], k).mean())
    ci = lambda v: [float(a) for a in np.quantile(v, [.025, .975])]
    a = {m: np.array(v) for m, v in out.items()}
    return {'precision': {m: ci(v) for m, v in a.items()}, 'ml_minus': {m: ci(a['ml'] - a[m]) for m in methods if m != 'ml'}, 'heatprint_minus': {m: ci(a['heatprint'] - a[m]) for m in methods if m != 'heatprint'}}


def main():
    protocol = json.loads((HERE / 'protocol.json').read_text())
    q = rebuild(); same = against_lock(q)
    d = q[q.event.notna()].sort_values(['region', 'cell_id', 'date']).reset_index(drop=True)
    main_four, methods = list(protocol['methods']), [*protocol['methods'], *protocol['secondary_methods']]
    # Row order breaks exact ties, so it must not depend on the outcome. The stored evaluation order is used for the reproduction.
    lock = json.loads((R / 'verified.json').read_text())['second']['models']['noaa']; old = json.loads((R / 'holdout.json').read_text())['pooled']['prior_ratio']
    res = {m: score(d, m) for m in methods}
    checks = {'pairs are 9,563': len(d) == 9563 == lock['n'], 'elevated are 797': int(d.event.sum()) == 797 == lock['positive'], 'budget is 957 for every method': {r['reviewed'] for r in res.values()} == {957},
              'ML finds 296': res['ml']['elevated_found'] == 296 == lock['top_hits'], 'ratio finds 201': res['anomaly']['elevated_found'] == 201 == old['top_hits'], 'ML AUROC matches the locked report': abs(res['ml']['auroc'] - lock['auroc']) < 1e-6, 'ratio AUROC matches the locked report': abs(res['anomaly']['auroc'] - old['auroc']) < 1e-6}
    first = d[d.priority.eq('review_first')]
    out = {'created_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'protocol_sha256': sha(HERE / 'protocol.json'), 'script_sha256': sha(HERE / 'run.py'), 'model_sha256': sha(M2 / 'selected_noaa.joblib'),
           'cohort': {'regions': len(TEST), 'region_names': TEST, 'places': int(d.groupby(['region', 'cell_id']).ngroups), 'origins': len(q), 'pairs': len(d), 'not_seen_again': len(q) - len(d), 'elevated': int(d.event.sum()), 'share_elevated': float(d.event.mean()), 'target_days': [str(d.target_date.min().date()), str(d.target_date.max().date())]},
           'reproduction': {**same, 'checks': checks}, 'pooled': res, 'bootstrap95': bootstrap(d, methods),
           'daily_tenth': {m: daily(q, m, 'tenth') for m in methods}, 'daily_ten_places': {m: daily(q, m, 10) for m in methods},
           'by_region': {n: {'pairs': len(g), 'elevated': int(g.event.sum()), **{m: {k: score(g, m)[k] for k in ('reviewed', 'elevated_found', 'auroc')} for m in main_four}} for n, g in d.groupby('region')},
           'queue_tiers': {t: {'pairs': len(g), 'elevated': int(g.event.sum()), 'share_elevated': float(g.event.mean())} for t, g in d.groupby('priority')},
           'review_first_routes': {t: {'pairs': len(g), 'elevated': int(g.event.sum()), 'share_elevated': float(g.event.mean())} for t, g in first.groupby('via')},
           'limits': protocol['not_measured']}
    assert all(checks.values()), checks
    OUT.mkdir(exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps({k: out[k] for k in ('cohort', 'reproduction', 'pooled', 'bootstrap95', 'daily_tenth', 'daily_ten_places', 'by_region', 'queue_tiers', 'review_first_routes')}, indent=1))


if __name__ == '__main__':
    main()
