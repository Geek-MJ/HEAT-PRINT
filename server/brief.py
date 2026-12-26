"""The plain-language brief of one case. The page, the PDF and the Markdown report all read this, so they cannot disagree.

Every sentence is built from stored values. Nothing here changes a priority, a rank or a measurement.
"""
from datetime import datetime, timezone
import re

FIRMS, FLARES, MODEL = 'NASA FIRMS, VIIRS 375 m', 'World Bank flare catalogue, 2012–2025', 'HEATPRINT prediction model'


def mw(v):
    return 'not available' if v is None else f'{v:.2f} MW'


def dist(m):
    return 'not available' if m is None else f'{m:.0f} m' if m < 1000 else f'{m / 1000:.1f} km'


def day(d, year=True):
    d = datetime.fromisoformat(d.replace('Z', '+00:00'))
    return f'{d.day} {d:%b %Y}' if year else f'{d.day} {d:%b}'


def ratio(c):
    now, was = c['latest_observed_mw'], c['prior_7_observed_median_mw']
    return now / was if was else None


def passed(target):
    return datetime.now(timezone.utc).date().isoformat() > target


def headline(c):
    r, days, near = ratio(c), c['recent_distinct_observed_days'], dist((c['any_historical_catalog'] or {}).get('distance_m'))
    if c['priority'] == 'insufficient_history':
        return 'Too little history to compare'
    if c['strong_persistent_catalog_unmatched']:
        return f'{r:.1f} times its usual heat, and the nearest catalogued flare is {near} away' if c['observed_escalation'] and r else f'Heat on {days} of 30 days, and the nearest catalogued flare is {near} away'
    if c['observed_escalation'] and r:
        return f'{r:.1f} times its usual heat'
    if c['priority'] == 'watch':
        return f'Repeated heat, and the nearest catalogued flare is {near} away' if c['persistent_catalog_unmatched'] else f'The nearest catalogued flare is {near} away' if c['catalog_status'] == 'unmatched_recent_pixels' else 'High model rank, with no other indicator'
    return 'Close to its usual heat' if r is None or .7 <= r <= 1.5 else 'Below its usual heat' if r < .7 else f'{r:.1f} times its usual heat, without meeting the increase rule'


def because(c):
    """Which fixed rule gave the case its priority."""
    if c['strong_persistent_catalog_unmatched']:
        return 'Investigate first because heat was detected on at least 7 of the last 30 days, always more than 1 km from any catalogued flare. Catalogues are incomplete, so this is a reason to look, not a finding.'
    if c['priority'] == 'review_first':
        return f"Investigate first because the increase is supported by {'a second satellite pass' if c['today_approx_pass_count'] > 1 else 'an earlier elevated day'} and the model ranks it in the top 10% of its region. The cause is not known."
    if c['priority'] == 'insufficient_history':
        return f"{c['prior_observation_days'] or 'No'} earlier observed day{'s' if c['prior_observation_days'] != 1 else ''} on record. At least five are needed for a comparison or a model score."
    if c['priority'] == 'watch':
        return 'On watch because the increase has no second pass or earlier elevated day behind it, or its model rank is lower.' if c['observed_escalation'] else 'On watch because one indicator is present. One is not enough for the top priority.'
    return 'Routine because there is no large increase, no high model rank, and a catalogued flare within 375 m. This is not a safety assessment.'


def model(c):
    f, rank, n = c['forecast'], c['risk_rank_within_region_sensor'], c['risk_eligible_count']
    if rank is None:
        return {'rank': None, 'of': None, 'target_date': f['target_date'], 'passed': passed(f['target_date']), 'text': 'No model score. The model needs at least five earlier observed days.', 'outcome': None}
    o, when = c.get('outcome'), day(f['target_date'], False)
    ref = '' if not o or o['reference_mw'] is None else f" of {mw(o['reference_mw'])}"
    said = None if not o else {
        'elevated': f"Elevated on {when}: {mw(o['observed_mw'])}, at least twice its recent median{ref}.", 'not_elevated': f"Not elevated on {when}: {mw(o['observed_mw'])}, against a recent median{ref}.",
        'not_detected': f'Not detected on {when}, so this forecast cannot be scored. No detection does not mean no heat.', 'no_baseline': f"Detected on {when} at {mw(o['observed_mw'])}, with too little history to score."}[o['result']]
    return {'rank': rank, 'of': n, 'target_date': f['target_date'], 'passed': passed(f['target_date']), 'text': f"Ranked {rank} of {n} in this monitored area for elevated heat on {when}, if detected again.", 'outcome': said}


def _plain(t, c):
    """The stored sentence, or a plainer one with the same numbers. None drops a line that adds nothing."""
    if t.startswith('Ranked'):
        return f"The model ranked it {c['risk_rank_within_region_sensor']} of {c['risk_eligible_count']} in this monitored area for elevated heat the next day, if detected again."
    if t.startswith('Supporting observations'):
        n, before = c['today_approx_pass_count'], c['earlier_escalated_days_30d']
        said = [f'seen in about {n} satellite passes on the detection date'] * (n > 1) + [f"{before} earlier elevated day{'s' if before != 1 else ''} in the last 30"] * (before > 0)
        return (' and '.join(said)[0].upper() + ' and '.join(said)[1:] + '.') if said else None
    if t.startswith('Persistent activity'):
        return t.replace('Persistent activity: detected', 'Heat was detected').replace('distinct recent days', 'of the last 30 days')
    return t


def _lines(texts, c):
    return [{'text': p, 'source': _source(t, c)} for t in texts if (p := _plain(t, c))]


def _source(t, c):
    seen = f"{FIRMS}, {day(c['observation_date'])}"
    if t.startswith('Ranked'):
        return f"{MODEL}, for {day(c['forecast']['target_date'])}"
    if re.search(r'catalogued flare|persistence|[Ff]lare catalogued', t):
        return f"{FLARES}, with {FIRMS} pixels from the last 30 days"
    return f'{FIRMS}, earlier days' if t.startswith('An earlier') else seen


def ledger(c):
    """Evidence for, evidence against and what is not known, each with its source and date."""
    L, chk = c['context'].get('layers') or {}, c['context'].get('swir_check')
    up, down = _lines(c['supports'], c), _lines(c['cautions'], c)
    img = L.get('s2_natural')
    if img:
        when = f"Copernicus Sentinel-2, {day(img['acquired_utc'])}" if img.get('acquired_utc') else f"Copernicus Sentinel-2, between {day(img['window'][0])} and {day(img['window'][1])}"
        near = (chk or {}).get('clusters_near_cell') or []
        if near and near[0]['distance_to_nearest_latest_pixel_m'] is not None:
            up.append({'text': f"The satellite image shows a bright shortwave-infrared area {near[0]['distance_to_nearest_latest_pixel_m']} m from a thermal pixel. This is not a temperature reading and is not used in the ranking.", 'source': when})
        elif chk and not near:
            down.append({'text': 'The satellite image shows no bright shortwave-infrared area near this location. This does not show that heat was absent.', 'source': when})
    gap, cat = 30 - c['recent_distinct_observed_days'], c['any_historical_catalog']
    unknown = [{'text': 'What produces the heat. No source has been identified.', 'source': 'No dataset used here identifies a source'},
               {'text': 'Whether gas is being burned, and how much. Radiative power in MW does not measure gas or emissions.', 'source': FIRMS}]
    if gap > 0:
        unknown.append({'text': f'What happened on the {gap} of the last 30 days without a detection. Cloud, timing or low heat can each prevent one.', 'source': FIRMS})
    if not img:
        unknown.append({'text': 'What the location looked like. No dated satellite image is stored.', 'source': 'Copernicus Sentinel-2'})
    elif img.get('days_before_observation'):
        unknown.append({'text': f"What the location looked like on the detection date. The image is {img['days_before_observation']} day{'s' if img['days_before_observation'] != 1 else ''} older.", 'source': 'Copernicus Sentinel-2'})
    if cat:
        unknown.append({'text': f"Whether an uncatalogued flare is present. The nearest catalogued one is {dist(cat['distance_m'])} away, from {cat['year']}, and the catalogue is not complete.", 'source': FLARES})
    return {'supports': up, 'cautions': down, 'unknown': unknown}


def short(c):
    """At most three reasons each way, for the overview. The evidence tab and the report carry the full sentences."""
    L, chk, up, down = c['context'].get('layers') or {}, c['context'].get('swir_check'), [], []
    near, cat, img = (chk or {}).get('clusters_near_cell') or [], c['any_historical_catalog'], L.get('s2_natural')
    passes, before = c['today_approx_pass_count'], c['earlier_escalated_days_30d']
    if passes > 1:
        up.append(f'Seen in about {passes} satellite passes that day')
    if c['strong_persistent_catalog_unmatched']:
        up.append('No catalogued flare within 1 km of any recent thermal pixel')
    elif c['catalog_status'] == 'unmatched_recent_pixels':
        up.append('No catalogued flare within 375 m of any recent thermal pixel')
    if near and near[0]['distance_to_nearest_latest_pixel_m'] is not None:
        up.append(f"Bright shortwave-infrared area {near[0]['distance_to_nearest_latest_pixel_m']} m from a thermal pixel")
    if before:
        up.append(f"{before} earlier elevated day{'s' if before != 1 else ''} in the last 30")
    if c['priority'] == 'insufficient_history':
        n = c['prior_observation_days']
        down.append('No earlier observed days' if not n else f"Only {n} earlier observed day{'s' if n != 1 else ''}")
    if c['today_pixel_count'] == 1:
        down.append('One thermal pixel in one pass, so not corroborated that day')
    if cat and cat['distance_m'] <= 1000:
        down.append(f"A known flare is catalogued {dist(cat['distance_m'])} away ({cat['year']})")
    if c['historical_max_mw'] is not None and c['latest_observed_mw'] <= c['historical_max_mw']:
        down.append(f"An earlier day was as high or higher, at {mw(c['historical_max_mw'])}")
    if img and img.get('days_before_observation'):
        down.append(f"The image is {img['days_before_observation']} day{'s' if img['days_before_observation'] != 1 else ''} older than the detection")
    elif not img:
        down.append('No dated satellite image is stored')
    return {'supports': up[:3], 'cautions': down[:3]}


def brief(c):
    return {'headline': headline(c), 'short': short(c), 'because': because(c), 'model': model(c), **ledger(c)}
