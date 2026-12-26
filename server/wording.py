"""Reader-facing wording for sentences stored in the exported cases.

The exports are immutable and keep their original text. Each rule matches one complete known sentence and carries its
numbers across unchanged. Text that matches no rule is shown exactly as exported.
"""
import re

N = r'(\d+(?:\.\d+)?)'
RULES = [(re.compile(a), b) for a, b in [
    # Supporting evidence
    (rf'Corroboration: {N} approximate independent satellite passes today; {N} earlier elevated observed days within {N} days\.',
     r'Supporting observations: approximately \1 satellite pass(es) on the observation date and \2 earlier elevated day(s) within \3 days.'),
    (rf'Detected on {N} distinct recent days; no annual flare-catalog location within {N} m of any recorded recent pixel\.',
     r'Persistent activity: detected on \1 distinct recent days, with no catalogued flare within \2 m of any recent thermal pixel.'),
    (rf'Latest observed median {N} MW is {N}x the earlier seven-observation median \({N} MW\) and at least {N} MW higher\.',
     r'The latest observed median of \1 MW is \2 times the median of the seven earlier observed days (\3 MW) and at least \4 MW higher.'),
    (rf'No annual flare-catalog location within {N} m of the recorded recent pixels; incomplete catalog coverage remains possible\.',
     r'No catalogued flare within \1 m of the recent thermal pixels. The catalogue may be incomplete.'),
    (rf'Conditional elevated-activity model rank {N} of {N} eligible cells in this region and sensor family\.',
     r'Ranked \1 of \2 eligible cells in this region and sensor family for conditional elevated-activity risk.'),
    # Weakening evidence
    (rf'A {N}–{N} catalog flare estimate is within {N} m of at least one recent recorded pixel; source attribution is unverified\.',
     r'A flare catalogued between \1 and \2 lies within \3 m of at least one recent thermal pixel. Source attribution is unverified.'),
    (rf'An earlier observed day reached {N} MW, at least as high as today\.', r'An earlier observed day reached \1 MW, equal to or higher than the latest observation.'),
    (r'Latest cell reading rests on a single detected pixel; it is not corroborated within that day\.', 'The latest observation is based on a single thermal pixel and is not corroborated within that day.'),
    (rf'Persistent candidate is sensitive to distance/coverage assumptions: review-first requires at least seven observed days and over {N} km from every catalog point, unless an independently corroborated high-ranked escalation exists\.',
     r'The persistence finding depends on distance and catalogue coverage. The top priority requires at least seven observed days and more than \1 km from every catalogued flare, or a corroborated increase with a high model rank.'),
    (r'Fewer than five earlier observed days; no learned forecast should be trusted\.', 'Fewer than five earlier observed days are available, which is insufficient for a reliable model forecast.'),
    (r'Raw pixel catalog proximity could not be calculated\.', 'The distance between thermal pixels and catalogued flares could not be calculated.'),
    (r'Latest raw pixel metadata unavailable in the bounded recent archive\.', 'Metadata for the latest thermal pixels are not available in the recent archive.'),
    # Limitations
    (r'No detection does not mean zero thermal activity\.', 'The absence of a detection does not indicate zero thermal activity.'),
    (r'A cell or nearest catalog record does not identify a source or prove a violation\.', 'A grid cell or nearby catalogue record does not identify a source or prove a violation.'),
    (r'Risk is elevated observed thermal activity, not illegal activity or emissions\.', 'The risk estimate refers to elevated observed thermal activity, not to illegal activity or emissions.'),
    (r'Recent NRT may be revised; generated during target UTC day, not an earlier issued forecast\.', 'Near-real-time observations may be revised. The estimate was generated during the target UTC day and was not issued in advance.'),
    (r'Registry and annual catalog are incomplete snapshots; not contemporaneous historical ground truth\.', 'The field registry and annual flare catalogue are incomplete and do not provide ground truth for the observation date.'),
    # Reason
    (r'No escalation or priority condition met', 'No review condition met'),
    (r'Persistent catalog-unmatched thermal observations', 'Persistent thermal activity without a nearby catalogued flare'),
    (r'Elevated forecast rank or catalog context warrants observation', 'High model rank or catalogue context warrants continued observation'),
    (r'Not enough earlier observed days', 'Insufficient observation history'),
    (r'Corroborated escalation and high conditional model rank', 'Corroborated increase and high conditional model rank'),
    (r'Uncorroborated observed escalation', 'Observed increase without corroboration'),
    # Recommended next step
    (r'Continue monitoring; not a determination of safety\.', 'Continue monitoring. This is not a determination of safety.'),
    (r'Inspect dated optical imagery and verify source records before any field inspection\.', 'Examine dated optical imagery and verify source records before any field inspection.'),
    (r'Wait for another clear satellite pass and compare source records\.', 'Await another clear satellite observation and compare it with source records.'),
    (r'Acquire more observations before ranking\.', 'Collect further observations before ranking.'),
    # Forecast
    (r'Only if thermal activity is detected on the target day; not a forecast of detection occurrence or flaring\.', 'The estimate applies only if thermal activity is detected on the target date. It does not predict whether a detection or flaring will occur.'),
    (r'Rolling historical median with NOAA-only XGBoost/CatBoost risk blend \(V2, experimental NRT transfer\)', 'Rolling historical median. Risk from the NOAA-only XGBoost and CatBoost blend (V2, experimental application to near-real-time data)'),
    (r'Insufficient observation history', 'Insufficient observation history'),
    # Imagery check
    (r'Raster pixels with B12 reflectance above 0\.5 and above B11, clustered; reported when the peak is at least 1\.0 within 1 km of the cell center\.', 'Criterion: clustered pixels with B12 reflectance above 0.5 and above B11, reported when the peak is at least 1.0 within 1 km of the cell centre.'),
    (r'Descriptive check added by this app on the cached scene\. Not part of the exported ranking, not source identification\. One scene without a bright spot does not show that heat was absent\.', 'This descriptive check is not used in the ranking and does not identify a source or measure temperature. A single image without a bright area does not show that thermal activity was absent.'),
]]
PLURAL = re.compile(r'(\d+) ([a-z ]+?)(day|pass)\((s|es)\)')


def reword(t):
    if not isinstance(t, str):
        return t
    for rule, new in RULES:
        if rule.fullmatch(t):
            return PLURAL.sub(lambda m: f"{m[1]} {m[2]}{m[3]}{'' if m[1] == '1' else m[4]}", rule.sub(new, t))
    return t


def present(c):
    """A copy of one exported case with reader-facing sentences. Values, identifiers and dates are untouched."""
    out = {**c, **{k: [reword(t) for t in c[k]] for k in ('supports', 'cautions', 'limits')}, 'reason': reword(c['reason']), 'next_step': reword(c['next_step'])}
    out['forecast'] = {**c['forecast'], 'model': reword(c['forecast']['model']), 'condition': reword(c['forecast']['condition'])}
    return out


def present_context(x):
    """The same for the note stored beside a dated image."""
    s = (x or {}).get('swir_check')
    return {**x, 'swir_check': {**s, 'rule': reword(s['rule']), 'meaning': reword(s['meaning'])}} if s else x
