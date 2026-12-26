"""Retrieve new NASA FIRMS readings, run the frozen engines in an isolated workspace, validate, then switch.

    .venv/bin/python scripts/refresh_snapshot.py                 retrieve, score, validate, activate
    .venv/bin/python scripts/refresh_snapshot.py --no-activate   stop after validation
    .venv/bin/python scripts/refresh_snapshot.py --context 12    afterwards request dated imagery for the first N review-first places
    .venv/bin/python scripts/refresh_snapshot.py --list          stored snapshots
    .venv/bin/python scripts/refresh_snapshot.py --activate NAME switch to a stored snapshot ("bundled" for the 23 Dec one)

Nothing is trained and no threshold changes. Research outputs in data/processed, reports and models are never written:
the pipeline runs on copies inside data/app/work. A failed run leaves the active snapshot exactly as it was.
Credentials are read from .env here and are never logged or stored.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import argparse, csv, fcntl, hashlib, io, json, os, re, shutil, subprocess, sys, time, urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server.validate import boxes, check_export, coverage  # noqa: E402

APP = Path(os.environ.get('HEATPRINT_APP_DIR') or ROOT / 'data/app')
SNAPS, WORK, STATE = APP / 'snapshots', APP / 'work', APP / 'refresh.json'
FIRMS = os.environ.get('HEATPRINT_FIRMS_HOST') or 'https://firms.modaps.eosdis.nasa.gov'
SENSORS = ('VIIRS_NOAA20_NRT', 'VIIRS_NOAA21_NRT', 'VIIRS_SNPP_NRT')
SATELLITES = {'VIIRS_NOAA20_NRT': {'N20'}, 'VIIRS_NOAA21_NRT': {'N21'}, 'VIIRS_SNPP_NRT': {'N', 'SNPP', 'S-NPP'}}
COLUMNS = {'latitude', 'longitude', 'frp', 'satellite', 'acq_date', 'acq_time', 'scan', 'track', 'daynight', 'bright_ti4', 'bright_ti5', 'confidence'}
RESERVE, MAX_QUOTA_WAIT = 700, 660


class Refused(RuntimeError):
    """A failure with a message that is safe to show."""


def now():
    return datetime.now(timezone.utc)


def write(p, v):
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix('.tmp'); t.write_text(json.dumps(v, indent=1) + '\n'); t.replace(p)


def read(p):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def state(**kw):
    s = {**read(STATE), **kw, 'updated_utc': now().isoformat(timespec='seconds')}
    write(STATE, s); print(kw.get('stage') or kw.get('error') or kw.get('state'), flush=True)


def secret(name):
    v = os.environ.get(name, '')
    if not v and (ROOT / '.env').exists():
        v = next((x.split('=', 1)[1] for x in (ROOT / '.env').read_text().splitlines() if x.startswith(name + '=')), '')
    return v.strip().strip('"').strip("'")


# --- retrieval ------------------------------------------------------------------------------------------------------
def get(url, timeout):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def quota_left(key):
    q = json.loads(get(f'{FIRMS}/mapserver/mapkey_status/?MAP_KEY={key}', 15))
    return int(q['transaction_limit']) - int(q['current_transactions'])


def wait_for_quota(key):
    """NASA counts transactions in ten-minute windows, so a bounded wait is enough. It never waits forever."""
    end, misses = time.monotonic() + MAX_QUOTA_WAIT, 0
    while True:
        try:
            if quota_left(key) >= RESERVE:
                return
            misses = 0
        except Exception:
            misses += 1
            if misses >= 3:
                raise Refused('NASA FIRMS did not respond. Check the network connection and the map key.') from None
        if time.monotonic() > end:
            raise Refused('The NASA FIRMS request limit did not reset in time.')
        time.sleep(2 if misses else 30)


def parse(raw, box, sensor, start, days):
    rows = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not COLUMNS <= set(rows.fieldnames or []):
        raise ValueError('unexpected columns')
    last, n = str(date.fromisoformat(start) + timedelta(days=days - 1)), 0
    for r in rows:
        if not start <= r['acq_date'] <= last or r['satellite'] not in SATELLITES[sensor] or not re.fullmatch(r'\d{1,4}', r['acq_time']):
            raise ValueError('time window or satellite mismatch')
        if not (box[0] - .01 <= float(r['longitude']) <= box[2] + .01 and box[1] - .01 <= float(r['latitude']) <= box[3] + .01) or not float(r['frp']) >= 0:
            raise ValueError('position or power out of range')
        n += 1
    return n


def retrieve(live, today):
    key = secret('FIRMS_MAP_KEY')
    if not key:
        raise Refused('No NASA FIRMS key is configured on this machine.')
    start, jobs = today - timedelta(days=35), []
    for region, box in boxes(ROOT).items():
        d = start
        while d <= today:
            n = min(5, (today - d).days + 1)
            jobs += [(region, box, s, str(d), n) for s in SENSORS]
            d += timedelta(days=n)

    def one(job):
        region, box, sensor, d, n = job
        why = ''
        for k in range(3):
            try:
                raw = get(f'{FIRMS}/api/area/csv/{key}/{sensor}/{",".join(map(str, box))}/{n}/{d}', 60)
                rows = parse(raw, box, sensor, d, n)
                p = live / region / f'{sensor}_{d}_{n}d.csv'
                p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(raw)
                return {'file': f'{region}/{p.name}', 'rows': rows, 'sha256': hashlib.sha256(raw).hexdigest()}
            except Exception as e:  # The message may hold the request address and key, so only the type is kept.
                why = str(e) if type(e) is ValueError and str(e) in ('unexpected columns', 'time window or satellite mismatch', 'position or power out of range') else type(e).__name__
                time.sleep(2 * (k + 1))
        return {'file': f'{region}/{sensor} {d}', 'error': why}

    done = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i in range(0, len(jobs), 24):
            wait_for_quota(key)
            done += pool.map(one, jobs[i:i + 24])
            bad = [x for x in done if 'error' in x]
            if bad:
                raise Refused(f'NASA FIRMS returned {len(bad)} incomplete or invalid response{"s" * (len(bad) > 1)} ({bad[0]["error"]}).')
            state(stage=f'Retrieving NASA FIRMS observations, {len(done)} of {len(jobs)}')
    return done


# --- isolated pipeline ----------------------------------------------------------------------------------------------
def verify_artifacts():
    frozen = json.loads((ROOT / 'reports/ai-model-freeze.json').read_text())['artifacts']
    active = json.loads((ROOT / 'data/processed/investigation_export/model_version.json').read_text())['artifacts']
    for name, want in {**frozen, **active}.items():
        h = hashlib.sha256()
        with (ROOT / name).open('rb') as f:
            while b := f.read(1 << 20):
                h.update(b)
        if h.hexdigest() != want:
            raise Refused(f'The frozen artifact {Path(name).name} has changed. Refusing to score with it.')


def workspace(w, since):
    """Copies of the code and reports, links to read-only inputs. Every path the pipeline writes lands inside w."""
    skip = shutil.ignore_patterns('__pycache__', '*.log')
    for d in ('ml', 'scripts', 'experiments', 'reports'):
        shutil.copytree(ROOT / d, w / d, ignore=skip)
    (w / 'models').symlink_to(ROOT / 'models')
    raw, proc = w / 'data/raw', w / 'data/processed'
    raw.mkdir(parents=True, exist_ok=True); proc.mkdir(parents=True)
    for d in ('firms_extension', 'firms_unseen_oct'):
        (raw / d).symlink_to(ROOT / 'data/raw' / d)
    (raw / 'firms').mkdir()
    # The Permian pilot reads its long history from this folder. NASA revises near-real-time readings, so days covered
    # by the new retrieval come only from it; keeping the older copy too would count the same detection twice.
    for p in (ROOT / 'data/raw/firms').glob('*.csv'):
        if '_NRT_' not in p.name:
            (raw / 'firms' / p.name).symlink_to(p)
            continue
        with p.open(newline='') as f:
            rows = list(csv.DictReader(f))
        old = [r for r in rows if r['acq_date'] < since]
        if old:
            with (raw / 'firms' / f'{p.stem}_before_{since}.csv').open('w', newline='') as f:
                out = csv.DictWriter(f, old[0]); out.writeheader(); out.writerows(old)
    for p in (raw / 'global_regions/live/permian').glob('VIIRS_NOAA2*_NRT_*.csv'):
        (raw / 'firms' / p.name).symlink_to(p)
    for n in ('annual_flare_estimates.parquet', 'industrial_fields.parquet'):
        (proc / n).symlink_to(ROOT / 'data/processed' / n)


def run(w, log, *args, timeout=900, check=True):
    env = {k: v for k, v in os.environ.items() if not re.search('KEY|TOKEN|SECRET', k)} | {'PYTHONDONTWRITEBYTECODE': '1'}
    try:
        r = subprocess.run([sys.executable, *args], cwd=w, env=env, stdout=log, stderr=log, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Refused(f'{Path(args[0]).name} took too long and was stopped.') from None
    if check and r.returncode:
        raise Refused(f'{Path(args[0]).name} failed. See data/app/refresh.log.')


def keep_evidence(name):
    """Imagery belongs to a place and a day, not to one retrieval. Reuse it when a newer retrieval of the same day holds identical pixels for the cell."""
    kept, home = 0, APP / 'evidence'
    for old in sorted(home.glob(name[:10] + '_*'), reverse=True):
        if old.name == name:
            continue
        for r in old.glob('*/result.json'):
            to, case = home / name / r.parent.name, f'export/cases/{r.parent.name}.json'
            new = read(SNAPS / name / case)
            if to.exists() or read(r).get('status') != 'available' or not new or new.get('latest_pixels') != read(SNAPS / old.name / case).get('latest_pixels'):
                continue
            shutil.copytree(r.parent, to); kept += 1
    return kept


def refresh(a):
    started, today = now(), now().date()
    origin = str(today - timedelta(days=1))
    write(STATE, {**{k: v for k, v in read(STATE).items() if k in ('last_success_utc', 'last_snapshot')}, 'state': 'running', 'pid': os.getpid(), 'started_utc': started.isoformat(timespec='seconds')})
    state(stage='Checking frozen models')
    shutil.rmtree(WORK, ignore_errors=True)
    verify_artifacts()
    live = WORK / 'data/raw/global_regions/live'
    files = retrieve(live, today)
    retrieved = now().isoformat(timespec='seconds')
    workspace(WORK, str(today - timedelta(days=35)))
    with (APP / 'refresh.log').open('w') as log:
        state(stage='Building daily observation history')
        for region in boxes(ROOT):
            run(WORK, log, 'ml/23_global_features.py', '--group', 'live', '--region', region)
        state(stage='Scoring regions with the frozen models')
        run(WORK, log, 'ml/26_global_live.py')
        state(stage='Scoring the Permian pilot')
        run(WORK, log, 'ml/21_live_feature_build.py', '--tag', 'live_intelligence')
        run(WORK, log, 'ml/22_live_intelligence.py')
        state(stage='Assembling evidence')
        run(WORK, log, 'ml/32_ranked_investigation.py')
        export = WORK / 'data/processed/investigation_export'
        write(export / 'demo_cases.json', {})
        run(WORK, log, 'scripts/app_build_assets.py', 'geometry')
    state(stage='Validating the new dataset')
    checks = check_export(export, ROOT, expected_origin=origin, retrieved_utc=retrieved)
    cov = coverage(live, boxes(ROOT))
    checks['every requested file present'] = len(files) == 240 == sum(v['files'] for v in cov.values())
    write(export / 'validation.json', {'checks_passed': sum(checks.values()), 'checks_total': len(checks), 'checks': checks, 'interpretation': 'Contract/integrity checks, not scientific accuracy or evidence of violations.'})
    if not all(checks.values()):
        raise Refused('The new dataset failed validation: ' + ', '.join(k for k, v in checks.items() if not v) + '.')
    name = f"{origin}_{started:%Y%m%dT%H%M%SZ}"
    build = SNAPS / ('.' + name)
    shutil.rmtree(build, ignore_errors=True); build.mkdir(parents=True)
    shutil.move(export, build / 'export'); shutil.move(WORK / 'data/processed/app_cache', build / 'cache'); shutil.move(live, build / 'raw')
    write(build / 'manifest.json', {'name': name, 'source': 'NASA FIRMS area API, VIIRS 375 m near real time', 'started_utc': started.isoformat(timespec='seconds'), 'retrieved_utc': retrieved, 'requests': len(files), 'readings': sum(f['rows'] for f in files), 'files': files})
    build.rename(SNAPS / name)
    shutil.rmtree(WORK, ignore_errors=True)
    keep_evidence(name)
    if not a.no_activate:
        write(APP / 'active.json', {'name': name})
    state(state='done', stage=None, error=None, finished_utc=now().isoformat(timespec='seconds'), last_success_utc=retrieved, last_snapshot=name, activated=not a.no_activate)
    print('Snapshot', name, 'active' if not a.no_activate else 'stored, not active')
    if a.context:
        # Imagery comes after the switch and in its own process, so a slow or failing provider can never hold back or break a snapshot.
        subprocess.Popen([sys.executable, str(ROOT / 'scripts/fetch_evidence.py'), '--snapshot', name, '--top', str(a.context)], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def main():
    p = argparse.ArgumentParser(); p.add_argument('--no-activate', action='store_true'); p.add_argument('--context', type=int, choices=range(61), default=0, metavar='N'); p.add_argument('--list', action='store_true'); p.add_argument('--activate')
    a = p.parse_args()
    if a.list:
        on = read(APP / 'active.json').get('name', 'bundled')
        for n in ['bundled', *sorted(q.name for q in SNAPS.glob('2*'))]:
            print('*' if n == on else ' ', n)
        return
    if a.activate:
        if a.activate != 'bundled' and not (re.fullmatch(r'[\w-]+', a.activate) and (SNAPS / a.activate / 'export').is_dir()):
            sys.exit('No stored snapshot has that name. Use --list.')
        write(APP / 'active.json', {'name': a.activate}); print('Active:', a.activate); return
    APP.mkdir(parents=True, exist_ok=True)
    with (APP / 'refresh.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit('A refresh is already running.')
        try:
            refresh(a)
        except BaseException as e:
            # Kept for diagnosis only. Nothing serves from this folder.
            (WORK / '.env').unlink(missing_ok=True)
            shutil.rmtree(APP / 'last-failed', ignore_errors=True)
            if WORK.exists():
                WORK.rename(APP / 'last-failed')
            state(state='failed', stage=None, finished_utc=now().isoformat(timespec='seconds'), error=str(e) if isinstance(e, Refused) else f'The refresh stopped unexpectedly ({type(e).__name__}).')
            sys.exit(1)


if __name__ == '__main__':
    main()
