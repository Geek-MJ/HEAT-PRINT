"""Retrieve dated Copernicus imagery and gas columns for places in the active snapshot. Used by the app and by hand.

    .venv/bin/python scripts/fetch_evidence.py --top 12          the first 12 "Review first" places without imagery
    .venv/bin/python scripts/fetch_evidence.py --case CASE_ID    one place
    .venv/bin/python scripts/fetch_evidence.py --top 12 --dry-run

For each place it asks the Copernicus catalogue which Sentinel-2 passes exist, requests the newest usable day, and
records that exact date. Sentinel-5P columns are regional, so they are requested once per region and day.
Results go to data/app/evidence. The snapshot itself is never changed, and nothing here feeds the ranking.
Places that already have an answer are not requested again. Only one copy of this script runs at a time.
"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import argparse, fcntl, json, os, subprocess, sys, time, urllib.error, urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from server.snapshot import APP, active_name, places, read  # noqa: E402

STAC = 'https://stac.dataspace.copernicus.eu/v1/search'
HOME, LOCK = APP / 'evidence', APP / 'evidence.lock'
DAYS = int(os.environ.get('HEATPRINT_IMAGERY_DAYS') or 14)
MAX_CLOUD, TRIES = 30, 3


def write(p, v):
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix('.tmp'); t.write_text(json.dumps(v, indent=1, allow_nan=False) + '\n'); t.replace(p)


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def job(**kw):
    write(HOME / 'job.json', {'pid': os.getpid(), 'updated_utc': now(), **kw})


class Failed(RuntimeError):
    """A temporary problem. Trying again later may work."""


def scenes(lon, lat, day):
    """Sentinel-2 passes over the point, newest first: [{'day', 'time', 'cloud'}]. Tile cloud, not cloud over the place."""
    first = day - timedelta(days=DAYS)
    q = {'collections': ['sentinel-2-l2a'], 'intersects': {'type': 'Point', 'coordinates': [lon, lat]}, 'datetime': f'{first}T00:00:00Z/{day}T23:59:59Z', 'limit': 100}
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(STAC, data=json.dumps(q).encode(), headers={'Content-Type': 'application/json'}), timeout=40) as r:
                found = json.load(r)['features']
            break
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
            if k == 3 or getattr(e, 'code', 500) in (400, 401, 403, 404):
                raise Failed('The Copernicus catalogue did not respond.') from None
            time.sleep(5 * 2 ** k)
    best = {}
    for f in found:
        t, c = f['properties']['datetime'], f['properties'].get('eo:cloud_cover')
        if c is not None and (t[:10] not in best or c < best[t[:10]]['cloud']):
            best[t[:10]] = {'day': t[:10], 'time': t[11:16], 'cloud': round(float(c), 1)}
    return sorted(best.values(), key=lambda s: s['day'], reverse=True)


def download(c, out, *args):
    env = {k: v for k, v in os.environ.items()} | {'PYTHONDONTWRITEBYTECODE': '1'}
    try:
        r = subprocess.run([sys.executable, str(ROOT / 'scripts/fetch_region_context.py'), '--region', c['region'], '--day', c['observation_date'], '--lon', str(c['longitude']), '--lat', str(c['latitude']), '--out', str(out), *args],
                           env=env, capture_output=True, text=True, timeout=700)
    except subprocess.TimeoutExpired:
        raise Failed('The Copernicus request timed out.') from None
    if r.returncode:
        raise Failed('No Copernicus credentials are configured.' if 'credentials missing' in r.stderr or '.env' in r.stderr else 'Copernicus rejected the credentials.' if 'OAuth' in r.stderr else 'The imagery request could not be completed.')


def coverage(tif):
    """The same definitions as the frozen exporter: valid mask share, and Sentinel-2 classes 3, 8, 9, 10 and 11 as cloud, shadow or snow."""
    import numpy as np, rasterio
    with rasterio.open(tif) as s:
        ok = s.read(s.count) > 0; scl = s.read(7)
    return {'s2': {'valid_mask_fraction': float(ok.mean()), 'cloud_shadow_snow_or_cloud_fraction_of_valid': float(np.isin(scl[ok], [3, 8, 9, 10, 11]).mean()) if ok.any() else None}}


def retrieve(c, target, progress):
    """One place. Returns the stored result: available, or unavailable with the reason."""
    from app_build_assets import render
    day, cid = date.fromisoformat(c['observation_date']), c['case_id']
    raw = HOME / 'raw' / str(day)
    progress('Searching for a clear Sentinel-2 image')
    seen = scenes(c['longitude'], c['latitude'], day); usable = [s for s in seen if s['cloud'] <= MAX_CLOUD]
    pick = cov = None
    for s in usable[:TRIES]:
        src = raw / cid / s['day']
        if not (src / 's2.tif').exists():
            progress(f"Requesting the image from {s['day']}")
            download(c, src, '--only', 's2', '--s2-day', s['day'])
            if not (src / 's2.tif').exists():
                raise Failed('Copernicus did not return the image.')
        k = coverage(src / 's2.tif')
        if k['s2']['valid_mask_fraction'] >= .8 and k['s2']['cloud_shadow_snow_or_cloud_fraction_of_valid'] <= .5:
            pick, cov = s, k; break
    if pick is None:
        why = f'No sufficiently clear Sentinel-2 image was found in the {DAYS} days up to {day}. ' + (f'{len(seen)} images were checked, of which {len(usable)} had tile cloud cover of {MAX_CLOUD}% or less.' if seen else 'The catalogue lists no image.')
        return {'status': 'unavailable', 'reason': why, 'checked_utc': now()}
    gas = raw / ('_' + c['region'])
    if not all((gas / f's5p_{g}.tif').exists() for g in ('ch4', 'no2', 'co', 'so2')):
        progress('Requesting regional atmospheric observations')
        download(c, gas, '--only', 'gas')
    progress('Preparing previews')
    ctx = render(c, raw / cid / pick['day'], gas, target, cov)
    for k in ('s2_natural', 's2_swir'):
        ctx['layers'][k] |= {'acquired_utc': f"{pick['day']}T{pick['time']}:00Z", 'tile_cloud_percent': pick['cloud'], 'days_before_observation': (day - date.fromisoformat(pick['day'])).days}
    return {'status': 'available', 'checked_utc': now(), 'context': ctx}


def main():
    a = argparse.ArgumentParser(); a.add_argument('--case', action='append', default=[]); a.add_argument('--top', type=int, default=0); a.add_argument('--snapshot'); a.add_argument('--dry-run', action='store_true'); a.add_argument('--again', action='store_true', help='Ask again where the last answer was "unavailable"')
    a = a.parse_args()
    name = a.snapshot or active_name(); export, cache, _ = places(name)
    have = set(json.loads((cache / 'context.json').read_text())) if (cache / 'context.json').exists() else set()
    first = [r['case_id'] for r in sorted(read(export / 'leads.json'), key=lambda r: r['queue_rank']) if r['priority'] == 'review_first'][:a.top]

    def answered(cid):
        try:
            s = read(HOME / name / cid / 'result.json')['status']
            return s == 'available' or (s == 'unavailable' and not a.again)
        except (OSError, ValueError, KeyError):
            return False
    todo = [c for c in dict.fromkeys(a.case + first) if c not in have and not answered(c)]
    if a.dry_run or not todo:
        print(len(todo), 'to retrieve', *todo, sep='\n  '); return
    APP.mkdir(parents=True, exist_ok=True)
    with LOCK.open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit('Imagery is already being retrieved.')
        tally, broken = {}, 0
        for i, cid in enumerate(todo):
            target, t0 = HOME / name / cid, time.monotonic()
            progress = lambda stage: job(state='running', case_id=cid, snapshot=name, stage=stage, position=i + 1, total=len(todo))
            try:
                c = read(export / 'cases' / f'{cid}.json')
                res = retrieve(c, target, progress); broken = 0
            except Failed as e:
                res = {'status': 'failed', 'reason': str(e), 'checked_utc': now()}; broken += 1
            except Exception as e:
                res = {'status': 'failed', 'reason': f'The images could not be prepared ({type(e).__name__}).', 'checked_utc': now()}; broken += 1
            write(target / 'result.json', res)
            tally[res['status']] = tally.get(res['status'], 0) + 1
            print(f"{i + 1}/{len(todo)} {cid} {res['status']} {res.get('reason') or res['context']['layers']['s2_natural']['acquired_utc']} {time.monotonic() - t0:.0f}s", flush=True)
            if broken == 3:
                print('Stopping after three failures in a row.'); break
        job(state='idle', snapshot=name, finished_utc=now(), last=tally)
        print(tally)


if __name__ == '__main__':
    main()
