"""Compare the stored forecasts with what NASA recorded on their target date.

    .venv-app/bin/python scripts/check_outcomes.py            retrieve the target day and write outcomes.json
    .venv-app/bin/python scripts/check_outcomes.py --offline  use the files that are already stored

One day, ten regions, NOAA-20 and NOAA-21, the same product the forecasts were made from. The active dataset is not changed.
A location that was not detected again has an unknown outcome. It is never counted as a correct or an incorrect forecast.
The map key is read from .env and is never logged or stored.
"""
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median
import csv, hashlib, json, sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
import refresh_snapshot as R  # noqa: E402
from server import snapshot as S  # noqa: E402
from server.validate import boxes  # noqa: E402

SENSORS = ('VIIRS_NOAA20_NRT', 'VIIRS_NOAA21_NRT')
RULE = 'Elevated means a median of at least twice the median of the seven most recent observed days, and at least 1 MW higher.'


def inside(lon, lat, ring):
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def retrieve(raw, day):
    key = R.secret('FIRMS_MAP_KEY')
    if not key:
        sys.exit('No NASA FIRMS key is configured. Use --offline to read stored files.')
    R.wait_for_quota(key)
    for region, box in boxes(ROOT).items():
        for sensor in SENSORS:
            try:
                got = R.get(f'{R.FIRMS}/api/area/csv/{key}/{sensor}/{",".join(map(str, box))}/1/{day}', 60)
                n = R.parse(got, box, sensor, day, 1)
            except Exception as e:  # The message may hold the request address and key.
                sys.exit(f'{region} {sensor}: {type(e).__name__}. Nothing was changed.')
            (raw / f'{region}_{sensor}_{day}.csv').write_bytes(got)
            print(region, sensor, n)
    R.write(raw / f'{day}.json', {'retrieved_utc': R.now().isoformat(timespec='seconds'), 'target_date': day})


def main():
    snap = S.load(S.active_name())
    day = {c['forecast']['target_date'] for c in snap.cases.values()}.pop()
    if date.fromisoformat(day) >= datetime.now(timezone.utc).date():
        sys.exit(f'The target date {day} is not complete yet.')
    raw = S.APP / 'outcomes/raw'
    raw.mkdir(parents=True, exist_ok=True)
    if '--offline' not in sys.argv:
        retrieve(raw, day)
    files = sorted(raw.glob(f'*_{day}.csv'))
    if len(files) != len(SENSORS) * len(boxes(ROOT)):
        sys.exit(f'{len(files)} of {len(SENSORS) * len(boxes(ROOT))} files are stored for {day}. Nothing was written.')
    pixels, seen = [], set()
    for f in files:
        with f.open(newline='', encoding='utf-8-sig') as h:
            for r in csv.DictReader(h):
                k = (r['satellite'], r['acq_date'], r['acq_time'], r['latitude'], r['longitude'])
                if k not in seen:
                    seen.add(k); pixels.append((float(r['longitude']), float(r['latitude']), float(r['frp']), f"{r['acq_date']}T{int(r['acq_time']):04d}"))
    out = {}
    for cid, c in snap.cases.items():
        ring = c['geometry']['cell_polygon'] if c['geometry'] else None
        if ring is None or c['source_family'] != 'NOAA20/21 VIIRS':
            continue
        hits = [p for p in pixels if abs(p[1] - c['latitude']) < .02 and abs(p[0] - c['longitude']) < .05 and inside(p[0], p[1], ring)]
        got = [p[2] for p in hits]
        last = [t['observed_median_mw'] for t in c['timeline']][-7:]
        assert c['timeline'][-1]['date'] == c['observation_date']
        ref, v = median(last), median(got) if got else None
        scored = v is not None and c['prior_observation_days'] >= 5
        out[cid] = {'observed_mw': v, 'pixels': len(got), 'first_observed_utc': min((f'{p[3][:13]}:{p[3][13:]}Z' for p in hits), default=None), 'reference_mw': ref, 'result': 'not_detected' if v is None else 'no_baseline' if not scored else 'elevated' if v >= 2 * ref and v - ref >= 1 else 'not_elevated'}
    n = {k: sum(o['result'] == k for o in out.values()) for k in ('elevated', 'not_elevated', 'no_baseline', 'not_detected')}
    kept = json.loads((raw / f'{day}.json').read_text())
    done = {'target_date': day, 'snapshot': snap.name, 'retrieved_utc': kept['retrieved_utc'], 'rule': RULE, 'source': 'NASA FIRMS VIIRS 375 m, NOAA-20 and NOAA-21, near real time. Values may be revised.', 'counts': n, 'cases': out,
            'files': {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}
    R.write(snap.cache / 'outcomes.json', done)
    print(len(pixels), 'pixels;', n, '->', (snap.cache / 'outcomes.json').relative_to(ROOT))


if __name__ == '__main__':
    main()
