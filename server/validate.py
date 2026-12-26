"""Checks an investigation export before it may be served. Standard library only, so the refresh job and the API share it.

These are contract and provenance checks. They say nothing about scientific accuracy.
"""
from __future__ import annotations
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
import csv, json, math

PRIORITIES = ('review_first', 'watch', 'routine_observed', 'insufficient_history')
REQUIRED = ('case_id', 'queue_rank', 'region', 'cell_id', 'source_family', 'risk_model_version', 'latitude', 'longitude', 'observation_date', 'generated_utc', 'priority', 'reason', 'next_step',
            'latest_observed_mw', 'prior_observation_days', 'recent_distinct_observed_days', 'today_pixel_count', 'today_approx_pass_count', 'latest_catalog', 'any_historical_catalog', 'nearest_field',
            'forecast', 'supports', 'cautions', 'timeline', 'latest_pixels', 'satellite_context', 'limits')
ROUTES = {'permian_catboost_v1', 'regional_v2_noaa', 'regional_v2_aux', 'global_v1', 'unavailable'}


def boxes(root: Path):
    cfg = json.loads((root / 'scripts/global_regions.json').read_text())
    return {'permian': [-104, 31, -102, 33], **{k: v['bbox'] for g in ('train', 'fresh_holdout') for k, v in cfg[g].items()}}


def check_export(export: Path, root: Path, *, expected_origin: str | None = None, retrieved_utc: str | None = None) -> dict:
    """Returns {name: bool}. Unreadable files raise OSError or ValueError."""
    summary, leads = (json.loads((export / n).read_text()) for n in ('summary.json', 'leads.json'))
    raw = {p.stem: json.loads(p.read_text()) for p in sorted((export / 'cases').glob('*.json'))}
    cases, box, origin = list(raw.values()), boxes(root), summary['origin_date']
    ids = [r['case_id'] for r in leads]
    out = {'schema complete': bool(cases) and all(all(k in c for k in REQUIRED) and c['any_historical_catalog'] and c['latest_catalog'] for c in cases)}
    if not out['schema complete']:
        return out

    def inside(c):
        b = box.get(c['region'])
        # Cell centers sit up to half a cell outside the box that was requested.
        return bool(b) and b[0] - .02 <= c['longitude'] <= b[2] + .02 and b[1] - .02 <= c['latitude'] <= b[3] + .02

    def interval(c):
        f = c['forecast']
        if f['value_mw'] is None:
            return True
        return 0 <= f['interval_low_mw'] <= f['value_mw'] <= f['interval_high_mw'] and date.fromisoformat(f['target_date']) - date.fromisoformat(c['observation_date']) == timedelta(days=1)

    counts = {p: sum(r['priority'] == p for r in leads) for p in PRIORITIES}
    out |= {
        'unique case ids': len(set(ids)) == len(ids),
        'queue and case files agree': set(ids) == set(raw) and all(raw[r['case_id']]['priority'] == r['priority'] and raw[r['case_id']]['queue_rank'] == r['queue_rank'] for r in leads if r['case_id'] in raw),
        'counts match summary': len(ids) == summary['cases'] and {k: v for k, v in counts.items() if v} == {k: v for k, v in summary['by_priority'].items() if v},
        'every observed cell exported': sum(v.get('observed_cells', 0) for v in summary['regional_coverage'].values()) == len(ids),
        'every monitored region reported': set(summary['regional_coverage']) == set(box),
        'queue ranks contiguous': sorted(r['queue_rank'] for r in leads) == list(range(1, len(leads) + 1)),
        'one observation date': {c['observation_date'] for c in cases} == {origin},
        'pixels belong to the observation date': all(c['latest_pixels'] and all(q['observed_utc'][:10] == origin for q in c['latest_pixels']) for c in cases),
        'latest median matches pixels': all(math.isclose(median(q['frp_mw'] for q in c['latest_pixels']), c['latest_observed_mw'], rel_tol=1e-6, abs_tol=1e-6) for c in cases),
        'history has no future dates': all(all(t['date'] <= origin for t in c['timeline']) for c in cases),
        'coordinates inside monitored regions': all(inside(c) for c in cases),
        'known model routes only': all(c['risk_model_version'] in ROUTES for c in cases),
        'probabilities bounded': all(c['risk_probability_conditional'] is None or 0 <= c['risk_probability_conditional'] <= 1 for c in cases),
        'no forecast without history': all(c['prior_observation_days'] >= 5 or (c['forecast']['value_mw'] is None and c['risk_probability_conditional'] is None) for c in cases),
        'forecast intervals and target date valid': all(interval(c) for c in cases),
        'limits stated on every case': all(len(c['limits']) >= 4 for c in cases),
    }
    if expected_origin:
        out['observation date is the last complete UTC day'] = origin == expected_origin
    if retrieved_utc:
        t = datetime.fromisoformat(retrieved_utc)
        out['no observation after retrieval'] = all(datetime.fromisoformat(q['observed_utc']) <= t for c in cases for q in c['latest_pixels'])
    return out


def coverage(raw_dir: Path, regions) -> dict:
    """What NASA FIRMS actually returned for each region, read from the stored source files."""
    out = {}
    for name in regions:
        files, days, sats = sorted((raw_dir / name).glob('VIIRS_*_NRT_*.csv')), {}, set()
        for p in files:
            with p.open(newline='') as f:
                for r in csv.DictReader(f):
                    days[r['acq_date']] = days.get(r['acq_date'], 0) + 1; sats.add(r['satellite'])
        if files:
            starts = [p.stem.split('_')[3] for p in files]
            out[name] = {'files': len(files), 'window_start': min(starts), 'readings': sum(days.values()), 'days_with_readings': len(days), 'last_reading': max(days) if days else None, 'satellites': sorted(sats)}
    return out
