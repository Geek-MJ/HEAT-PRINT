"""Read-only view of the investigation export. Validates before serving and keeps the last good snapshot on failure.

Nothing here runs a model, changes a threshold or writes to the export.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
import hashlib, json, math, os, re, threading

from .brief import headline
from .validate import check_export, coverage
from .wording import present, present_context

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / 'demo'
# A public copy never retrieves data, never runs the pipeline and stores nothing about visitors.
PUBLIC = os.environ.get('HEATPRINT_PUBLIC') == '1'


def _processed():
    """This machine's working data, or the small real-data copy in demo/ that ships with the repository."""
    own = ROOT / 'data/processed'
    return DEMO / 'processed' if os.environ.get('HEATPRINT_DATA') == 'demo' or not (own / 'investigation_export/summary.json').exists() else own


PROCESSED = _processed()
IS_DEMO = PROCESSED.is_relative_to(DEMO)
EXPORT = PROCESSED / 'investigation_export'
CACHE = PROCESSED / 'app_cache'
BUNDLED_RAW = ROOT / 'data/raw/global_regions/live'
APP = Path(os.environ.get('HEATPRINT_APP_DIR') or ROOT / 'data/app')
R_EARTH_KM = 6371.0088
REGION_LABEL = {
    'permian': ('Permian Basin', 'United States'), 'eagle_ford': ('Eagle Ford', 'United States'), 'kuwait': ('Kuwait area', 'Kuwait, Iraq and Iran'),
    'algeria_hassi': ('Hassi Messaoud area', 'Algeria'), 'oman': ('Central Oman', 'Oman'), 'alberta': ('Alberta', 'Canada'), 'kazakhstan': ('North Caspian', 'Kazakhstan'),
    'neuquen': ('Neuquén', 'Argentina'), 'libya': ('Sirte Basin', 'Libya'), 'saudi_east': ('Eastern Province', 'Saudi Arabia'),
}
SENSOR = {'N20': 'NOAA-20', 'N21': 'NOAA-21', 'N': 'Suomi NPP'}
CASE_FIELDS = (
    'case_id', 'queue_rank', 'region', 'cell_id', 'source_family', 'risk_model_version', 'latitude', 'longitude', 'observation_date', 'generated_utc', 'priority', 'reason', 'next_step',
    'latest_observed_mw', 'prior_7_observed_median_mw', 'prior_observation_days', 'historical_max_mw', 'historical_p90_mw', 'recent_distinct_observed_days', 'today_pixel_count',
    'today_approx_pass_count', 'earlier_escalated_days_30d', 'observed_escalation', 'persistent_catalog_unmatched', 'strong_persistent_catalog_unmatched', 'catalog_status',
    'latest_catalog', 'any_historical_catalog', 'nearest_field', 'risk_probability_conditional', 'risk_rank_within_region_sensor', 'risk_eligible_count', 'forecast', 'supports', 'cautions', 'timeline', 'limits')
LEAD_FIELDS = (
    'case_id', 'queue_rank', 'region', 'cell_id', 'source_family', 'risk_model_version', 'latitude', 'longitude', 'observation_date', 'priority', 'reason', 'next_step', 'latest_observed_mw',
    'prior_7_observed_median_mw', 'prior_observation_days', 'recent_distinct_observed_days', 'today_pixel_count', 'today_approx_pass_count', 'earlier_escalated_days_30d', 'observed_escalation', 'historical_max_mw',
    'catalog_status', 'persistent_catalog_unmatched', 'strong_persistent_catalog_unmatched', 'risk_probability_conditional', 'risk_rank_within_region_sensor', 'risk_eligible_count', 'supports', 'cautions')


class SnapshotError(RuntimeError):
    pass


def read(p: Path):
    return json.loads(p.read_text())


def optional(p: Path):
    try:
        return read(p)
    except (OSError, ValueError):
        return None


def distance_km(lat1, lon1, lat2, lon2):
    a, b, c, d = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 2 * R_EARTH_KM * math.asin(min(1, math.sqrt(h)))


def product_label(source_file: str | None):
    """Turn a local file name into a public product description."""
    m = re.match(r'VIIRS_(NOAA20|NOAA21|SNPP)_(NRT|SP)_(\d{4}-\d{2}-\d{2})_(\d+)d', source_file or '')
    if not m:
        return 'NASA FIRMS VIIRS active fire product'
    sat = {'NOAA20': 'NOAA-20', 'NOAA21': 'NOAA-21', 'SNPP': 'Suomi NPP'}[m[1]]
    return f"NASA FIRMS VIIRS 375 m, {sat}, {'near real time' if m[2] == 'NRT' else 'standard'}, {m[4]}-day file starting {m[3]}"


@dataclass
class Snapshot:
    id: str
    name: str
    cache: Path
    summary: dict
    cases: dict
    leads: list
    demo: dict
    model_version: dict
    validation: dict
    regions: dict
    retrieval: dict
    warnings: list = field(default_factory=list)


def active_name():
    own = None if os.environ.get('HEATPRINT_DATA') == 'demo' else (optional(APP / 'active.json') or {}).get('name')
    return own or (IS_DEMO and (optional(DEMO / 'active.json') or {}).get('name')) or 'bundled'


def places(name):
    """Export, preview cache and stored source files of a snapshot."""
    if name == 'bundled':
        return EXPORT, CACHE, BUNDLED_RAW
    if not re.fullmatch(r'[\w-]+', name):
        raise SnapshotError('The selected dataset is missing')
    d = next((h / 'snapshots' / name for h in (APP, DEMO) if (h / 'snapshots' / name).is_dir()), None)
    if d is None:
        raise SnapshotError('The selected dataset is missing')
    return d / 'export', d / 'cache', d / 'raw'


def _signature(export):
    h = hashlib.sha256()
    for n in ('summary.json', 'leads.json', 'model_version.json'):
        h.update((export / n).read_bytes())
    return h.hexdigest()[:8]


def _timing(c):
    """When the estimate was computed relative to the day it is for. Never described as issued in advance."""
    made, target = c['generated_utc'][:10], c['forecast']['target_date']
    return 'before the target day' if made < target else 'during the target day' if made == target else 'after the target day'


def load(name='bundled') -> Snapshot:
    export, cache, raw_dir = places(name)
    try:
        failed = [k for k, ok in check_export(export, ROOT).items() if not ok]
        if failed:
            raise SnapshotError('Export failed validation: ' + '; '.join(failed))
        summary, leads = read(export / 'summary.json'), read(export / 'leads.json')
        raw = {p.stem: read(p) for p in sorted((export / 'cases').glob('*.json'))}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise SnapshotError('The investigation export could not be read') from e

    geometry, context, warnings = optional(cache / 'geometry.json'), optional(cache / 'context.json'), []
    if geometry is None:
        warnings.append('Case geometry is not available, so distances are shown without connecting lines.')
    outcomes = optional(cache / 'outcomes.json') or {}
    cases = {}
    for cid, c in raw.items():
        out = present({k: c.get(k) for k in CASE_FIELDS})
        out['region_label'], out['country'] = REGION_LABEL.get(c['region'], (c['region'].replace('_', ' ').title(), ''))
        out['latest_pixels'] = [{'observed_utc': q['observed_utc'], 'latitude': q['latitude'], 'longitude': q['longitude'], 'satellite': SENSOR.get(q['satellite'], q['satellite']),
                                 'confidence': {'n': 'nominal', 'l': 'low', 'h': 'high'}.get(q['confidence'], q['confidence']), 'frp_mw': q['frp_mw'], 'source': product_label(q.get('source_file'))} for q in c['latest_pixels']]
        out['geometry'], out['near_place'] = (geometry or {}).get(cid), nearest_place(c['latitude'], c['longitude'])
        out['in_country'] = country_of(c['region'], c['latitude'], c['longitude'])
        out['place_name'] = place_name(out)
        out['forecast_timing'] = _timing(c)
        # What the satellites recorded on the target day, when scripts/check_outcomes.py has looked.
        out['outcome'] = {**o, 'target_date': outcomes['target_date'], 'retrieved_utc': outcomes['retrieved_utc']} if (o := (outcomes.get('cases') or {}).get(cid)) and outcomes['target_date'] == c['forecast']['target_date'] else None
        cached = c['satellite_context'].get('status') == 'cached'
        have = (context or {}).get(cid)
        out['context'] = {'status': 'available' if have else 'preview_missing' if cached else 'not_requested', **(present_context(have) or {})}
        cases[cid] = out

    cfg = read(ROOT / 'scripts/global_regions.json')
    boxes = {'permian': [-104, 31, -102, 33], **{k: v['bbox'] for g in ('train', 'fresh_holdout') for k, v in cfg[g].items()}}
    # The demo copy carries the summary of the source files instead of the files.
    got = coverage(raw_dir, boxes) if raw_dir.is_dir() else optional(cache / 'coverage.json') or {}
    regions = {k: {'id': k, 'label': REGION_LABEL.get(k, (k, ''))[0], 'country': REGION_LABEL.get(k, ('', ''))[1], 'bbox': boxes.get(k), **v, 'retrieval': got.get(k)} for k, v in summary['regional_coverage'].items()}
    manifest = optional(export.parent / 'manifest.json') if name != 'bundled' else None
    if manifest:
        when, n = manifest['retrieved_utc'], manifest['readings']
    else:
        files = list(raw_dir.glob('*/*.csv')) if raw_dir.is_dir() else []
        when = datetime.fromtimestamp(max(p.stat().st_mtime for p in files), timezone.utc).isoformat(timespec='seconds') if files else None
        when = when or (optional(cache / 'retrieval.json') or {}).get('retrieved_utc')
        n = sum(v['readings'] for v in got.values()) or None

    leads_out = []
    for r in sorted(leads, key=lambda r: r['queue_rank']):
        c = cases[r['case_id']]
        leads_out.append({**{k: c[k] for k in LEAD_FIELDS}, 'region_label': c['region_label'], 'country': c['country'], 'in_country': c['in_country'], 'place_name': c['place_name'], 'has_context': c['context']['status'] == 'available', 'headline': headline(c), 'near_place': c['near_place'], 'outcome': (c['outcome'] or {}).get('result'),
                          'forecast_mw': c['forecast']['value_mw'], 'forecast_low_mw': c['forecast']['interval_low_mw'], 'forecast_high_mw': c['forecast']['interval_high_mw'],
                          'nearest_field_name': c['nearest_field']['name'], 'nearest_field_km': c['nearest_field']['distance_km'], 'catalog_distance_m': c['any_historical_catalog']['distance_m'],
                          # The last 30 calendar days only, so list sparklines share one axis.
                          'recent': [[t['date'], t['observed_median_mw']] for t in c['timeline'] if _days(t['date'], c['observation_date']) < 30]})
    return Snapshot(f"{summary['origin_date']}_{_signature(export)}", name, cache, summary, cases, leads_out, optional(export / 'demo_cases.json') or {}, optional(export / 'model_version.json') or {},
                    optional(export / 'validation.json') or {}, regions, {'retrieved_utc': when, 'readings': n, 'kind': 'bundled' if name == 'bundled' else 'refreshed'}, warnings)


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


PLACES = [{'name': f['properties']['name'], 'country': f['properties']['country'], 'lon': f['geometry']['coordinates'][0], 'lat': f['geometry']['coordinates'][1], 'rank': f['properties']['rank']}
          for f in (next((d for d in (optional(ROOT / w / 'basemap/places.json') for w in ('web/public', 'web/dist')) if d), None) or {'features': []})['features']]


TERRITORIES = optional(ROOT / 'server/territories.json') or {}


def short_country(n):
    return 'United States' if n == 'United States of America' else n


def country_of(region, lat, lon):
    """The country whose outline (Natural Earth, 1:10m) holds the point. Not the monitored area, which can cross borders. None at sea or if unresolved."""
    def held(ring):
        hit = False
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                hit = not hit
        return hit
    return next((short_country(t['country']) for t in TERRITORIES.get(region, []) if held(t['rings'][0]) and not any(held(r) for r in t['rings'][1:])), None)


def place_name(c):
    """A town within 25 km, or the monitored area. An area that crosses borders is named with the country the cell is really in."""
    near, area, own = c['near_place'], c['region_label'], c['in_country']
    if near and near['distance_km'] <= 25:
        return f"Near {near['name']}, {near['country']}"
    return area if ' and ' not in c['country'] or not own else own if area.startswith(own) else f'{area}, {own}'


def nearest_place(lat, lon):
    """The closest town in the drawn basemap (Natural Earth), so a reader can recognise a coordinate. It says nothing about the source."""
    d, p = min(((distance_km(lat, lon, p['lat'], p['lon']), p) for p in PLACES if abs(p['lat'] - lat) < 4), key=lambda t: t[0], default=(None, None))
    return {'name': p['name'], 'country': short_country(p['country']), 'distance_km': round(d, 1)} if p and d <= 150 else None


class History:
    """Locked evaluation that ships with the project. It never changes when a new snapshot is activated."""

    def __init__(self):
        self.benchmark, self.replay = optional(EXPORT / 'benchmark.json') or {}, {}
        self.ranking = optional(ROOT / 'reports/ranking_comparison/results.json')
        self.evaluation = optional(ROOT / 'reports/evaluation/evaluation.json')
        for row in optional(EXPORT / 'replay/index.json') or []:
            d = EXPORT / 'replay' / row['origin_date']
            p, o = optional(d / 'predictions.json'), optional(d / 'outcomes.json')
            if p and o:
                self.replay[row['origin_date']] = {'index': row, 'predictions': p, 'outcomes': o}


class Store:
    """Holds the active snapshot. A failed reload never replaces a good one."""

    def __init__(self):
        self._lock, self.current, self.bundled, self.error, self._tried = threading.Lock(), None, None, None, None

    def reload(self):
        with self._lock:
            name = active_name()
            self._tried = name
            try:
                self.current, self.error = load(name), None
            except SnapshotError as e:
                self.error = str(e)
            if self.bundled is None:
                try:
                    self.bundled = self.current if name == 'bundled' and self.current else load('bundled')
                except SnapshotError:
                    pass
            self.current = self.current or self.bundled
            return self.current

    def sync(self):
        """Follow the pointer once after a refresh has validated and activated a new snapshot."""
        if active_name() != self._tried:
            self.reload()

    def changed_on_disk(self):
        try:
            return self.current is not None and not self.current.id.endswith(_signature(places(self.current.name)[0]))
        except (OSError, SnapshotError):
            return True


class Registry:
    """Global context records with bounded, optionally clustered, bounding-box reads."""

    def __init__(self):
        self.fields, self.flares = self._load('map_industrial_fields.geojson', self._field), self._load('map_annual_flare_latest.geojson', self._flare)

    @staticmethod
    def _load(name, conv):
        g = optional(PROCESSED / name)
        return None if g is None else [conv(f['geometry']['coordinates'], f['properties']) for f in g['features']]

    @staticmethod
    def _field(c, p):
        return {'lon': c[0], 'lat': c[1], 'id': p['Unit ID'], 'name': p['Unit Name'], 'fuel': p['Fuel type'], 'country': p['Country/Area'], 'status': p['Status'], 'accuracy': p['Location accuracy'], 'operator': p['Operator']}

    @staticmethod
    def _flare(c, p):
        return {'lon': c[0], 'lat': c[1], 'id': p['id'], 'year': p['Year'], 'country': p['Country'], 'volume_million_m3': p['Flaring Vol (million m3)']}

    def query(self, kind, bbox, zoom, limit=1500):
        rows = getattr(self, kind)
        w, s, e, n = bbox
        hit = [r for r in rows if s <= r['lat'] <= n and (w <= r['lon'] <= e if w <= e else r['lon'] >= w or r['lon'] <= e)]
        clustered = len(hit) > 350 and zoom < 10
        if clustered:
            size, groups = 42 / 2 ** zoom, {}
            for r in hit:
                groups.setdefault((r['lon'] // size, r['lat'] // size), []).append(r)
            feats = [self._feature({**g[0], 'count': 1}) if len(g) == 1 else
                     self._feature({'lon': sum(r['lon'] for r in g) / len(g), 'lat': sum(r['lat'] for r in g) / len(g), 'count': len(g)}) for g in groups.values()]
        else:
            feats = [self._feature({**r, 'count': 1}) for r in hit]
        feats.sort(key=lambda f: -f['properties']['count'])
        return {'type': 'FeatureCollection', 'features': feats[:limit], 'total': len(hit), 'clustered': clustered, 'truncated': len(feats) > limit}

    @staticmethod
    def _feature(r):
        return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [r['lon'], r['lat']]}, 'properties': {k: v for k, v in r.items() if k not in ('lon', 'lat')}}

    def near(self, kind, lat, lon, radius_km=50, n=5):
        rows = getattr(self, kind)
        if rows is None:
            return None
        dlat = radius_km / 111
        out = [{**r, 'distance_km': distance_km(lat, lon, r['lat'], r['lon'])} for r in rows if abs(r['lat'] - lat) <= dlat]
        return sorted((r for r in out if r['distance_km'] <= radius_km), key=lambda r: r['distance_km'])[:n]
