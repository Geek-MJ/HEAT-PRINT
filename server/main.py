"""HEATPRINT API. Serves validated fields from local exports; no downloads, inference or credentials at request time."""
from pathlib import Path
from zipfile import ZipFile
from typing import Literal
import base64, json, os, re, subprocess
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import evidence
from .brief import brief
from .report import compose, markdown, pdf
from . import snapshot as snapmod
from .snapshot import CACHE, PLACES, ROOT, History, Registry, Store, distance_km, optional

DIST = ROOT / 'web/dist'
BLANK = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGBgAAAABQABpfZFQAAAAABJRU5ErkJggg==')
app = FastAPI(title='HEATPRINT', docs_url='/api/docs', openapi_url='/api/openapi.json')
app.add_middleware(GZipMiddleware, minimum_size=1200)
store, registry, history = Store(), Registry(), History()
store.reload()


def snap():
    if store.current is None:
        raise HTTPException(503, store.error or 'No investigation snapshot is available')
    return store.current


def case_or_404(case_id):
    c = snap().cases.get(case_id)
    if c is None:
        raise HTTPException(404, 'This case is not in the current dataset')
    return evidence.merge(c, snap().name)


@app.middleware('http')
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers['X-Content-Type-Options'] = 'nosniff'
    r.headers['Referrer-Policy'] = 'no-referrer'
    if request.url.path.startswith('/api/') and 'cache-control' not in r.headers:
        r.headers['Cache-Control'] = 'no-store'
    return r


@app.get('/api/health')
def health():
    return {'ok': True, 'snapshot_id': snap().id}


@app.get('/api/status')
def status():
    store.sync()
    s = snap()
    return {'snapshot_id': s.id, 'observation_date': s.summary['origin_date'], 'generated_utc': s.summary['generated_utc'], 'models_computed_utc': s.model_version.get('computed_at_utc'), 'cases': s.summary['cases'],
            'by_priority': s.summary['by_priority'], 'risk_models': s.summary.get('risk_models'), 'regions': list(s.regions.values()), 'catalog_note': s.summary['known_catalog_coverage'], 'forecast_scope': s.summary['forecast_scope'],
            'retrieval': s.retrieval, 'integrity': {k: s.validation.get(k) for k in ('checks_passed', 'checks_total', 'interpretation', 'checks')}, 'model_version': s.model_version.get('version'), 'decision': s.model_version.get('decision'),
            'copy': {'demo': snapmod.IS_DEMO, 'public': snapmod.PUBLIC}, 'last_reload_error': store.error, 'changed_on_disk': store.changed_on_disk(), 'warnings': s.warnings}


def operator(request: Request):
    """Operator actions: this machine only, and never triggerable by another website in the same browser."""
    if snapmod.PUBLIC:
        raise HTTPException(403, 'This public copy does not retrieve new data')
    if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'testclient'):
        raise HTTPException(403, 'This action is only available on the machine that runs HEATPRINT')
    if request.headers.get('x-heatprint') != '1':
        raise HTTPException(403, 'Missing the X-HEATPRINT header')


@app.post('/api/snapshot/reload')
def reload_snapshot(request: Request):
    """Validate the active export on disk, then switch. The last good snapshot stays on failure."""
    operator(request)
    store.reload()
    return {'snapshot_id': snap().id, 'error': store.error}


# --- refresh --------------------------------------------------------------------------------------------------------
COOLDOWN = timedelta(minutes=30)
PIPELINE = ROOT / '.venv/bin/python'
job: subprocess.Popen | None = None


def alive(pid):
    if job is not None and job.pid == pid:
        return job.poll() is None
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def configured():
    if snapmod.PUBLIC:
        return False
    if os.environ.get('FIRMS_MAP_KEY'):
        return PIPELINE.exists()
    try:
        return PIPELINE.exists() and any(re.match(r'FIRMS_MAP_KEY=\S', x) for x in (ROOT / '.env').read_text().splitlines())
    except OSError:
        return False


@app.get('/api/refresh')
def refresh_state():
    store.sync()
    s, now = optional(snapmod.APP / 'refresh.json') or {}, datetime.now(timezone.utc)
    kind, error = s.get('state', 'never'), s.get('error')
    if kind == 'running' and not alive(s.get('pid')):
        kind, error = 'failed', 'The last refresh was interrupted.'
    ready = datetime.fromisoformat(s['finished_utc']) + COOLDOWN if s.get('finished_utc') and kind == 'done' else None
    blocked = None if configured() else 'This public copy displays stored observations and cannot retrieve new data.' if snapmod.PUBLIC else 'This copy displays stored observations. New data require a NASA FIRMS key and the frozen models, which are not included in the repository.' if snapmod.IS_DEMO else 'No NASA FIRMS key or processing pipeline is configured.'
    if not blocked and kind != 'running' and ready and ready > now:
        blocked = f'Refreshed recently. Available again at {ready:%H:%M} UTC.'
    return {'state': kind, 'stage': s.get('stage') if kind == 'running' else None, 'error': error if kind == 'failed' else None, 'started_utc': s.get('started_utc'), 'finished_utc': s.get('finished_utc'),
            'last_success_utc': s.get('last_success_utc'), 'can_start': kind != 'running' and blocked is None, 'blocked': blocked, 'latest_complete_day': str(now.date() - timedelta(days=1)),
            'active_snapshot': snap().id, 'active_day': snap().summary['origin_date'], 'active_retrieved_utc': snap().retrieval['retrieved_utc']}


@app.post('/api/refresh', status_code=202)
def refresh_start(request: Request):
    """Start one isolated refresh in its own process. The active snapshot changes only after validation."""
    global job
    operator(request)
    s = refresh_state()
    if not s['can_start']:
        raise HTTPException(409, s['blocked'] or 'A refresh is already running')
    snapmod.APP.mkdir(parents=True, exist_ok=True)
    job = subprocess.Popen([str(PIPELINE), str(ROOT / 'scripts/refresh_snapshot.py'), '--context', os.environ.get('HEATPRINT_IMAGERY_LIMIT') or '12'], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    # The job writes its own progress. This covers the moment before it has started.
    (snapmod.APP / 'refresh.json').write_text(json.dumps({**{k: s[k] for k in ('last_success_utc',)}, 'state': 'running', 'pid': job.pid, 'stage': 'Starting', 'started_utc': datetime.now(timezone.utc).isoformat(timespec='seconds')}))
    return refresh_state()


@app.get('/api/leads')
def leads():
    s = snap()
    return {'snapshot_id': s.id, 'leads': [r if r['has_context'] else {**r, 'has_context': evidence.merge(s.cases[r['case_id']], s.name)['context']['status'] == 'available'} for r in s.leads]}


@app.get('/api/cases/{case_id}')
def case(case_id: str):
    c = case_or_404(case_id)
    return {**c, 'snapshot_id': snap().id, 'image_base': f'/api/cases/{case_id}/context/', 'retrieved_utc': snap().retrieval['retrieved_utc'], 'brief': brief(c)}


Layer = Literal['s2_natural', 's2_swir', 's5p_no2', 's5p_so2', 's5p_co', 's5p_ch4']


@app.get('/api/cases/{case_id}/context/{layer}')
def context_layer(case_id: str, layer: Layer):
    s = snap(); c = case_or_404(case_id)
    stored = s.cases[case_id]['context']['status'] == 'available'
    return picture(c, s.cache / 'context' / case_id if stored else evidence.folder(s.name, case_id), layer)


@app.get('/api/cases/{case_id}/evidence')
def evidence_state(case_id: str):
    return evidence.state(case_or_404(case_id), snap().name)


@app.post('/api/cases/{case_id}/evidence', status_code=202)
def evidence_start(case_id: str, request: Request):
    """Ask Copernicus for this place's dated imagery. Asking twice never sends two requests."""
    operator(request)
    c = case_or_404(case_id); s = evidence.state(c, snap().name)
    if s['state'] in ('available', 'running'):
        return s
    if not s['can_start']:
        raise HTTPException(409, s['blocked'])
    evidence.start(c, snap().name)
    return evidence.state(c, snap().name)


@app.get('/api/showcase')
def showcase():
    """Dated examples for the homepage. They come from the project's stored 23 December snapshot, not from the active one."""
    s = store.bundled
    if s is None:
        raise HTTPException(404, 'The archived examples are not stored locally')
    return {'observation_date': s.summary['origin_date'], 'cases': {k: {**s.cases[v], 'snapshot_id': s.id, 'image_base': f'/api/showcase/{v}/', 'queue_total': len(s.leads)} for k, v in s.demo.items() if v in s.cases}}


@app.get('/api/showcase/{case_id}/{layer}')
def showcase_layer(case_id: str, layer: Layer):
    if store.bundled is None or case_id not in store.bundled.cases:
        raise HTTPException(404, 'This example is not stored locally')
    return picture(store.bundled.cases[case_id], store.bundled.cache / 'context' / case_id, layer)


def picture(c, folder, layer):
    if folder is None or layer not in (c['context'].get('layers') or {}):
        raise HTTPException(404, 'No stored imagery layer for this case')
    p = folder / f"{layer}.{'webp' if layer.startswith('s2') else 'png'}"
    if not p.exists():
        raise HTTPException(404, 'This layer has no valid pixels or its preview is unavailable')
    return FileResponse(p, headers={'Cache-Control': 'private, max-age=3600'})


def report_of(case_id):
    return compose(case_or_404(case_id), snap(), history.evaluation)


def attachment(case_id, ext):
    return {'Content-Disposition': f'attachment; filename="heatprint-{case_id}.{ext}"'}


@app.get('/api/cases/{case_id}/report')
def report(case_id: str):
    return report_of(case_id)


@app.get('/api/cases/{case_id}/report.md')
def report_md(case_id: str):
    return PlainTextResponse(markdown(report_of(case_id)), media_type='text/markdown; charset=utf-8', headers=attachment(case_id, 'md'))


@app.get('/api/cases/{case_id}/report.pdf')
def report_pdf(case_id: str):
    def stored(layer):
        try:
            return context_layer(case_id, layer).path
        except HTTPException:
            return None
    return Response(pdf(report_of(case_id), stored), media_type='application/pdf', headers=attachment(case_id, 'pdf'))


# --- global records -------------------------------------------------------------------------------------------------
@app.get('/api/registry/{kind}')
def registry_layer(kind: Literal['fields', 'flares'], bbox: str = Query(..., max_length=100), zoom: float = Query(2, ge=0, le=22)):
    if getattr(registry, kind) is None:
        raise HTTPException(503, 'This record set is not stored locally')
    try:
        w, s, e, n = (float(v) for v in bbox.split(','))
        assert all(abs(v) <= 360 for v in (w, s, e, n)) and s <= n
    except (ValueError, AssertionError):
        raise HTTPException(422, 'bbox must be west,south,east,north')
    if e - w >= 360:
        w, e = -180, 180
    else:
        w, e = (w + 180) % 360 - 180, (e + 180) % 360 - 180
    return registry.query(kind, (w, max(s, -90), e, min(n, 90)), zoom)


@app.get('/api/nearby')
def nearby(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180)):
    s = snap()
    region = next((r for r in s.regions.values() if r['bbox'] and r['bbox'][0] <= lon <= r['bbox'][2] and r['bbox'][1] <= lat <= r['bbox'][3]), None)
    near = sorted(((distance_km(lat, lon, c['latitude'], c['longitude']), c) for c in s.cases.values()), key=lambda t: t[0])[:1]
    fields, flares = registry.near('fields', lat, lon), registry.near('flares', lat, lon)
    kind = 'registry_only' if region is None else 'no_detections_in_export' if region['observed_cells'] == 0 else 'thermal_region'
    inside = next((cid for d, c in near for cid in [c['case_id']] if d < 1.5 and c['geometry'] and _inside(lon, lat, c['geometry']['cell_polygon'])), None)
    return {'latitude': lat, 'longitude': lon, 'coverage': kind, 'region': region, 'case_at_point': inside, 'observation_date': s.summary['origin_date'],
            'nearest_case': [{'case_id': c['case_id'], 'distance_km': d, 'priority': c['priority'], 'region_label': c['region_label'], 'latitude': c['latitude'], 'longitude': c['longitude']} for d, c in near],
            'fields': fields, 'flares': flares, 'search_radius_km': 50}


def _inside(x, y, ring):
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def _fold(t):
    import unicodedata
    return ''.join(ch for ch in unicodedata.normalize('NFD', t.lower()) if not unicodedata.combining(ch))


ALIAS = {'permian': 'texas new mexico delaware midland', 'eagle_ford': 'texas', 'neuquen': 'vaca muerta', 'kuwait': 'iraq iran abadan basra rumaila persian gulf', 'saudi_east': 'ghawar dammam persian gulf', 'alberta': 'fort mcmurray oil sands', 'kazakhstan': 'tengiz kashagan caspian'}


@app.get('/api/search')
def search(q: str = Query(..., min_length=2, max_length=80)):
    k, s = _fold(q.strip()), snap()
    when = datetime.fromisoformat(s.summary['origin_date'])
    regions = [{'type': 'region', 'id': r['id'], 'label': r['label'], 'detail': f"{r['country']}, {r['observed_cells']} observed grid cells" if r['observed_cells'] else f"{r['country']}, no detections on {when.day} {when:%b}", 'bbox': r['bbox']}
               for r in s.regions.values() if r['bbox'] and k in _fold(f"{r['label']} {r['country']} {r['id']} {ALIAS.get(r['id'], '')}")]
    cases = [{'type': 'location', 'id': c['case_id'], 'label': f"{c['region_label']}, position {c['queue_rank']}", 'detail': f"grid cell {c['cell_id']}", 'lat': c['latitude'], 'lon': c['longitude']}
             for c in sorted(s.cases.values(), key=lambda c: c['queue_rank']) if k in _fold(f"{c['case_id']} {c['cell_id']}")][:5]
    places = [{'type': 'place', 'id': f"{p['name']}-{p['lat']}", 'label': p['name'], 'detail': p['country'], 'lat': p['lat'], 'lon': p['lon']} for p in sorted(PLACES, key=lambda p: p['rank']) if k in _fold(f"{p['name']}")][:4]
    fields = [{'type': 'field', 'id': f['id'], 'label': f['name'], 'detail': f"{f['country'] or 'country unknown'}, {f['status'] or 'status unknown'}, {f['accuracy'] or 'unknown'} location", 'lat': f['lat'], 'lon': f['lon']} for f in registry.fields or [] if k in _fold(f['name'] or '')][:7]
    return {'results': regions[:4] + cases[:3] + places + fields}


# --- replay ---------------------------------------------------------------------------------------------------------
@app.get('/api/replay')
def replay_index():
    # The export's index also counts next-day observations. That is an outcome, so it is withheld until the reveal.
    return {'dates': [{k: v['index'][k] for k in ('origin_date', 'target_date', 'eligible', 'mode')} for v in history.replay.values()], 'model': 'Permian pilot V1: TCN-attention and XGBoost intensity models, CatBoost risk model', 'bbox': [-104, 31, -102, 33]}


def replay_or_404(date):
    if not re.fullmatch(r'\d{4}-\d\d-\d\d', date) or date not in history.replay:
        raise HTTPException(404, 'No replay for this date')
    return history.replay[date]


@app.get('/api/replay/{date}/predictions')
def replay_predictions(date: str):
    return {'origin_date': date, 'predictions': replay_or_404(date)['predictions']}


@app.get('/api/replay/{date}/outcomes')
def replay_outcomes(date: str):
    r = replay_or_404(date)
    return {'origin_date': date, 'target_date': r['index']['target_date'], 'outcomes': r['outcomes']}


@app.get('/api/benchmark')
def benchmark():
    if not history.benchmark:
        raise HTTPException(503, 'The evaluation results are not stored locally')
    return {'export': history.benchmark, 'ranking': history.ranking}


@app.get('/api/evaluation')
def evaluation():
    """The saved result of scripts/evaluate.py. Every performance figure in the app and the reports comes from this file."""
    if not history.evaluation:
        raise HTTPException(503, 'The evaluation results are not stored locally')
    return history.evaluation


@app.get('/api/cams')
def cams():
    c = optional(CACHE / 'cams.json')
    if c is None:
        raise HTTPException(404, 'No regional atmospheric forecast is stored')
    return c


# --- static files ---------------------------------------------------------------------------------------------------
# Index the bundled relief once. Local research exports can still use loose tiles.
TILE_ARCHIVE = CACHE / 'ink.zip'
TILES = ZipFile(TILE_ARCHIVE) if TILE_ARCHIVE.is_file() else None


@app.get('/api/ink/{z}/{x}/{y}.webp')
def ink_tile(z: int, x: int, y: int):
    name = f'{z}/{x}/{y}.webp'
    headers = {'Cache-Control': 'public, max-age=86400'}
    if TILES is not None:
        try:
            return Response(TILES.read(name), media_type='image/webp', headers=headers)
        except KeyError:
            pass
    else:
        tile = CACHE / 'ink' / name
        if tile.is_file():
            return FileResponse(tile, headers=headers)
    # Blank relief is normal over sea and flat ground.
    return Response(BLANK, media_type='image/png', headers=headers)


@app.api_route('/api/{rest:path}', methods=['GET', 'POST', 'PUT', 'DELETE'], include_in_schema=False)
def unknown(rest: str):
    return JSONResponse({'detail': 'Unknown endpoint'}, 404)


if (DIST / 'assets').exists():
    app.mount('/assets', StaticFiles(directory=DIST / 'assets'), name='assets')


@app.get('/{path:path}', include_in_schema=False)
def spa(path: str):
    p = (DIST / path).resolve()
    if path and p.is_file() and p.is_relative_to(DIST.resolve()):
        return FileResponse(p, headers={'Cache-Control': 'public, max-age=3600'})
    if '.' in Path(path).name or not (DIST / 'index.html').exists():
        return PlainTextResponse('Not found' if (DIST / 'index.html').exists() else 'The web app has not been built. Run ./start.sh', status_code=404)
    return FileResponse(DIST / 'index.html', headers={'Cache-Control': 'no-cache'})
