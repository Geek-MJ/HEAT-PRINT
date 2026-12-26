"""Evaluate the frozen model against simple baselines and the live queue order, on six regions it never saw.

    .venv/bin/python scripts/evaluate.py

Rebuilds every feature from the raw NASA files, checks for leakage, scores, and writes reports/evaluation/evaluation.json and two charts.
Nothing is trained except one baseline, a logistic regression, which is fitted on training data only. The frozen model is only read.
Needs the research environment (ml/requirements.lock), the raw files and the model files. Takes about two minutes.
"""
from datetime import datetime, timezone
from pathlib import Path
import json, sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/ranking_comparison'))
import run  # noqa: E402  (also makes the experiment modules importable)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from features import LEARN, DEV, eligible, label, sha  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import average_precision_score, roc_auc_score  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

OUT, DRAWS, SEED = ROOT / 'reports/evaluation', 2000, 2026
FIT_END = '2025-08-31'  # The same last training day as the frozen model.
RANKINGS = {
    'model': 'Frozen model', 'logistic': 'Logistic regression, five features', 'ratio': 'Ratio to own median',
    'days30': 'Days detected in 30', 'power': 'Current thermal power', 'queue': 'Priority order in the app (rules, records and model rank)'}
SIMPLE = ['log_power', 'log_ratio', 'days30', 'log_pixels', 'log_reference']
BINS = [0, .02, .05, .1, .2, .3, .5, 1.0001]


def days30(d):
    """Observed days in the 30 days that end on the origin day. Later days are never counted."""
    out = np.zeros(len(d), int)
    for _, ix in d.groupby('cell_id', sort=False).indices.items():
        t = d.date.to_numpy()[ix]
        out[ix] = np.arange(1, len(ix) + 1) - np.searchsorted(t, t - np.timedelta64(29, 'D'))
    return out


def simple(d):
    return pd.DataFrame({'log_power': np.log1p(d.frp_median), 'log_ratio': np.log(d.frp_median.clip(lower=.01) / d.prior_median_7.clip(lower=.01)), 'days30': d.days30,
                         'log_pixels': np.log(d.detections), 'log_reference': np.log1p(d.rolling_median_7)})[SIMPLE]


def fit_logistic():
    """The simple learned baseline. Fitted on the regions and dates the frozen model was fitted on, and nothing later."""
    parts = []
    for r in LEARN:
        d = pd.read_parquet(run.ROOT / f'data/processed/risk_v2/{r}.parquet', columns=['cell_id', 'date', 'frp_median', 'prior_median_7', 'rolling_median_7', 'detections', 'prior_count', 'target_date', 'target_next_day_frp']).sort_values(['cell_id', 'date']).reset_index(drop=True)
        parts.append(eligible(d.assign(region=r, days30=days30(d)), '2018-01-01', FIT_END))
    t = pd.concat(parts, ignore_index=True)
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)).fit(simple(t), label(t)), t


def with_counts(q):
    """Add the 30-day count and the pixel count, taken again from the raw files."""
    manifest, parts = {r['path']: r['sha256'] for r in json.loads((run.R / 'manifest.json').read_text())['files']}, []
    for r in run.TEST:
        d = run.ext.read_days(r, manifest)[0].sort_values(['cell_id', 'date']).reset_index(drop=True)
        parts.append(d.assign(region=r, days30=days30(d))[['region', 'cell_id', 'date', 'days30', 'detections']])
    return q.merge(pd.concat(parts), on=['region', 'cell_id', 'date'], how='left', validate='one_to_one')


def sites(d):
    """Touching 1 km cells often see the same flare, so they are resampled together as one site."""
    name = {}
    for r, g in d.groupby('region'):
        left = {tuple(map(int, c.split('_'))) for c in g.cell_id.unique()}
        while left:
            stack = [left.pop()]; group = f'{r}:{stack[0]}'
            while stack:
                x, y = stack.pop(); name[r, f'{x}_{y}'] = group
                for n in [(x + a, y + b) for a in (-1, 0, 1) for b in (-1, 0, 1)]:
                    if n in left:
                        left.remove(n); stack.append(n)
    return np.array([name[k] for k in zip(d.region, d.cell_id)])


def pick(y, s, k):
    return y[np.argsort(-s, kind='stable')[:k]]


ci = lambda v: [round(float(a), 4) for a in np.quantile(v, [.025, .975])]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    q = run.rebuild(); same = run.against_lock(q)
    q = with_counts(q)
    lr, train = fit_logistic()
    q['model'], q['ratio'], q['power'], q['queue'] = q.ml, q.anomaly, q.frp_median, q.heatprint
    q['logistic'] = lr.predict_proba(simple(q))[:, 1]
    d = q[q.event.notna()].sort_values(['region', 'cell_id', 'date']).reset_index(drop=True)
    y, k = d.event.to_numpy(int), int(np.ceil(.1 * len(d)))
    S = {m: d[m].to_numpy(float) for m in RANKINGS}
    base = float(y.mean())

    # --- leakage audit
    lock, verified = json.loads((run.R / 'lock.json').read_text()), json.loads((run.R / 'holdout.json').read_text())
    boxes = json.loads((ROOT / 'experiments/risk_v3/protocol.json').read_text())['downloads']
    old = {**{n: json.loads((ROOT / f'reports/risk_v2/{n}-inputs.json').read_text())['region'] for n in LEARN + DEV}}
    audit = {
        'features use no later data': {'passed': same is not None, 'how': 'Predictions for all rows up to 3 August 2026 are identical when all later data is removed first. The check stops the run if any differ.'},
        'the 30-day count uses no later data': {'passed': bool((days30(pd.DataFrame({'cell_id': ['a'] * 3, 'date': pd.to_datetime(['2026-01-01', '2026-01-30', '2026-02-05'])})) == [1, 2, 2]).all()), 'how': 'Counted over the 30 days that end on the origin day.'},
        'training is earlier than testing': {'passed': bool(train.target_date.max() < d.date.min()), 'how': f'Last training target {train.target_date.max().date()}, calibration to 30 November 2025, model choice on January to March 2026, first test origin {d.date.min().date()}.'},
        'no test region was used before': {'passed': not set(run.TEST) & set(old) and set(boxes) >= set(run.TEST), 'how': f'Trained on {len(LEARN)} regions, chosen on {len(DEV)} others, tested on {len(run.TEST)} more.'},
        'the model was fixed before the test was opened': {'passed': lock['utc'] < verified['utc'] and sha(run.M2 / 'selected_noaa.joblib') == lock['noaa_sha'], 'how': f"Locked {lock['utc'][:16]}, scored {verified['utc'][:16]} UTC. The file checksum still matches the lock."},
        'the flare catalogue is older than the test': {'passed': same is not None, 'how': 'It ends in 2025, which the run checks. It is used by the queue order, not by the model.'},
    }
    assert all(a['passed'] for a in audit.values()), audit

    # --- rankings, with whole sites resampled
    site = sites(d); names, at = np.unique(site, return_inverse=True); rows = [np.flatnonzero(at == i) for i in range(len(names))]
    rng, draws, bases, routes = np.random.default_rng(SEED), {m: [] for m in RANKINGS}, [], {}
    first, via = d.priority.eq('review_first').to_numpy(), d.via.to_numpy()
    groups = {'corroborated_rise': via == 'confirmed_rise', 'persistent_uncatalogued': via == 'persistent_uncatalogued', 'watch': d.priority.eq('watch').to_numpy(), 'routine': d.priority.eq('routine_observed').to_numpy()}
    routes = {g: [] for g in groups}
    edges = np.digitize(S['model'], BINS) - 1; cal = {b: [] for b in range(len(BINS) - 1)}
    for _ in range(DRAWS):
        ix = np.concatenate([rows[i] for i in rng.integers(0, len(rows), len(rows))]); kk = int(np.ceil(.1 * len(ix)))
        bases.append(y[ix].mean())
        for m in RANKINGS:
            draws[m].append(pick(y[ix], S[m][ix], kk).mean())
        for g, on in groups.items():
            z = y[ix][on[ix]]
            if len(z):
                routes[g].append(z.mean())
        for b in cal:
            z = y[ix][edges[ix] == b]
            if len(z):
                cal[b].append(z.mean())
    A = {m: np.array(v) for m, v in draws.items()}
    ranking = {m: {'label': RANKINGS[m], 'elevated_in_top_tenth': int(pick(y, S[m], k).sum()), 'selected': k, 'rate': round(float(pick(y, S[m], k).mean()), 4), 'ci95': ci(A[m]), 'lift_over_base': round(float(pick(y, S[m], k).mean()) / base, 2),
                   'auroc': round(float(roc_auc_score(y, S[m])), 4), 'average_precision': round(float(average_precision_score(y, S[m])), 4), **({} if m == 'model' else {'model_minus_this_ci95': ci(A['model'] - A[m])})} for m in RANKINGS}

    # --- calibration of the stated probabilities
    bins = [{'from': BINS[b], 'to': min(BINS[b + 1], 1), 'n': int((edges == b).sum()), 'mean_predicted': round(float(S['model'][edges == b].mean()), 4), 'observed_rate': round(float(y[edges == b].mean()), 4), 'ci95': ci(cal[b])} for b in cal if (edges == b).any()]
    ece = sum(b['n'] * abs(b['mean_predicted'] - b['observed_rate']) for b in bins) / len(y)
    region = {r: {'pairs': len(g), 'elevated': int(g.event.sum()), 'base_rate': round(float(g.event.mean()), 4), 'mean_predicted': round(float(g.model.mean()), 4), 'selected': (n := int(np.ceil(.1 * len(g)))), 'auroc': round(float(roc_auc_score(g.event, g.model)), 4),
                  'elevated_in_top_tenth': {m: int(pick(g.event.to_numpy(int), g[m].to_numpy(float), n).sum()) for m in RANKINGS}} for r, g in d.groupby('region')}
    off = {r: round(v['mean_predicted'] / v['base_rate'], 2) for r, v in region.items()}
    outside = [f"{b['from']:g} to {b['to']:g}" for b in bins if not b['ci95'][0] <= b['mean_predicted'] <= b['ci95'][1]]
    supported = not outside and all(.75 <= v <= 1.33 for v in off.values())
    calibration = {'bins': bins, 'expected_calibration_error': round(ece, 4), 'mean_predicted': round(float(S['model'].mean()), 4), 'observed_rate': round(base, 4), 'brier': round(float(np.mean((S['model'] - y) ** 2)), 4), 'brier_of_always_base_rate': round(base * (1 - base), 4),
                   'predicted_over_observed_by_region': off, 'bins_outside_interval': outside, 'percentages_supported': supported,
                   'rule': 'A percentage is shown in the app only if every bin mean lies inside its 95% interval and every region is within 0.75 to 1.33 of its observed rate. Otherwise the app shows a rank.'}

    priority = {g: {'pairs': int(on.sum()), 'elevated': int(y[on].sum()), 'rate': round(float(y[on].mean()), 4), 'ci95': ci(routes[g])} for g, on in groups.items()}
    done = {'created_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'command': '.venv/bin/python scripts/evaluate.py', 'model': {'file': 'models/risk_v2/selected_noaa.joblib', 'sha256': sha(run.M2 / 'selected_noaa.joblib'), 'used_for': 'Every scored location outside the Permian in the current dataset'},
            'label': 'Elevated the next day: median power at least twice the median of the seven most recent observed days, and at least 1 MW higher.',
            'data': 'NASA FIRMS VIIRS 375 m, NOAA-20 and NOAA-21, standard processing. The app applies the model to near-real-time files, which this test does not cover.',
            'cohort': {'regions': run.TEST, 'cells': int(d.groupby(['region', 'cell_id']).ngroups), 'sites': len(names), 'pairs': len(d), 'elevated': int(y.sum()), 'base_rate': round(base, 4), 'base_rate_ci95': ci(bases), 'not_seen_again': len(q) - len(d), 'target_days': [str(d.target_date.min().date()), str(d.target_date.max().date())]},
            'test_history': 'The model was chosen without these regions. They have been scored before, so this run reproduces a known result and is not a new blind test.',
            'uncertainty': f'{DRAWS:,} bootstrap draws of whole sites (groups of touching cells), seed {SEED}. The top 10% is chosen again in every draw.',
            'ranking': ranking, 'calibration': calibration, 'by_region': region,
            'priority_groups': {'about': 'What followed each group of the live queue. This is a different question from ranking next-day rises: steady heat with no catalogued flare is meant to be found even though it is rarely followed by a rise.', **priority},
            'logistic_baseline': {'features': SIMPLE, 'training_rows': len(train), 'training_elevated': int(label(train).sum()), 'training_regions': LEARN, 'last_training_day': str(train.target_date.max().date())}, 'leakage_audit': audit, 'reproduction': same}
    (OUT / 'evaluation.json').write_text(json.dumps(done, indent=1) + '\n')
    charts(done)
    print(f"\nbase rate {base:.3f}, {len(d):,} pairs, {len(names)} sites, top {k}")
    for m, r in ranking.items():
        print(f"  {r['label']:52s}{r['elevated_in_top_tenth']:4d}  {r['rate']:.3f} {r['ci95']}  AUROC {r['auroc']:.3f}  model minus this {r.get('model_minus_this_ci95', '')}")
    print('  groups', {g: (v['pairs'], v['rate'], v['ci95']) for g, v in priority.items()})
    print('  calibration', json.dumps({x: calibration[x] for x in calibration if x not in ('bins', 'rule')}))
    for b in bins:
        print('   ', b)
    for r, v in region.items():
        print('   ', r, v)


def charts(e):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.size': 11, 'axes.spines.top': False, 'axes.spines.right': False, 'figure.facecolor': '#F7F1E5', 'axes.facecolor': '#F7F1E5', 'savefig.facecolor': '#F7F1E5', 'axes.edgecolor': '#14151B', 'text.color': '#14151B'})
    rows = sorted(e['ranking'].items(), key=lambda r: r[1]['rate']); base = e['cohort']['base_rate']
    f, ax = plt.subplots(figsize=(9.6, 4.3))
    ax.barh([r['label'] for _, r in rows], [r['rate'] * 100 for _, r in rows], color=['#6945C6' if m == 'model' else '#F4512C' if m == 'queue' else '#A9A294' for m, _ in rows], edgecolor='#14151B', height=.66)
    for i, (_, r) in enumerate(rows):
        lo, hi = (v * 100 for v in r['ci95']); ax.plot([lo, hi], [i, i], color='#14151B', lw=2); ax.text(hi + .8, i, f"{r['rate'] * 100:.1f}%", va='center', fontweight='bold')
    ax.axvline(base * 100, color='#14151B', ls='--', lw=1.3); ax.text(base * 100 + .3, -.78, f'Overall rate {base * 100:.1f}%', fontsize=9.5)
    ax.set_xlabel(f"Percent elevated the next day, among each method's top {e['ranking']['model']['selected']} of {e['cohort']['pairs']:,}\nLines: 95% intervals, whole sites resampled", loc='left'); ax.set_ylim(-1, len(rows) - .4); ax.set_xlim(0, 46)
    f.tight_layout(); f.savefig(OUT / 'top-tenth.png', dpi=160); plt.close(f)
    f, ax = plt.subplots(figsize=(5.6, 5.2)); b = e['calibration']['bins']
    ax.plot([0, .8], [0, .8], color='#14151B', ls='--', lw=1.2)
    for x in b:
        ax.plot([x['mean_predicted']] * 2, x['ci95'], color='#6945C6', lw=2)
    ax.plot([x['mean_predicted'] for x in b], [x['observed_rate'] for x in b], 'o', color='#6945C6', mec='#14151B', ms=8)
    for x in b:
        ax.annotate(f"n={x['n']:,}", (x['mean_predicted'], x['observed_rate']), xytext=(8, -4), textcoords='offset points', fontsize=8.5)
    ax.set_xlabel('Stated probability, bin mean'); ax.set_ylabel('Share that was elevated'); ax.set_title('Calibration on six unseen regions', loc='left', fontweight='bold')
    f.tight_layout(); f.savefig(OUT / 'calibration.png', dpi=160); plt.close(f)


if __name__ == '__main__':
    main()
