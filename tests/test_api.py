"""Contract checks against the bundled 23 December export, in a temporary app folder. Run: .venv-app/bin/python -m pytest tests -q"""
import json, os, re, shutil, subprocess, sys, tempfile
from collections import Counter

os.environ['HEATPRINT_APP_DIR'] = tempfile.mkdtemp()
import pytest
from fastapi.testclient import TestClient
from server import snapshot as snapmod
snapmod.IS_DEMO = False  # A fresh clone would otherwise open its newer demo snapshot. These tests are written against the bundled export.
from server.main import app, store
from server.report import markdown, pdf

api = TestClient(app)
EXPORT = snapmod.EXPORT
OP = {'X-HEATPRINT': '1'}


def test_counts_and_priorities_match_export():
    s, leads = api.get('/api/status').json(), api.get('/api/leads').json()['leads']
    raw = json.loads((EXPORT / 'summary.json').read_text())
    assert len(leads) == s['cases'] == raw['cases']
    assert Counter(r['priority'] for r in leads) == Counter(raw['by_priority'])
    src = {r['case_id']: r for r in json.loads((EXPORT / 'leads.json').read_text())}
    for r in leads:
        assert all(r[k] == src[r['case_id']][k] for k in ('priority', 'queue_rank', 'latest_observed_mw', 'risk_probability_conditional'))


def test_every_case_serves_without_paths_or_secrets():
    for cid in store.current.cases:
        for url in (f'/api/cases/{cid}', f'/api/cases/{cid}/report', f'/api/cases/{cid}/report.md'):
            r = api.get(url)
            assert r.status_code == 200
            assert not any(t in r.text for t in ('data/raw', '/Users/', 'metadata_path', 'source_file', '.csv', 'status.json', 'NaN')), url


def test_null_forecast_stays_null():
    c = next(c for c in store.current.cases.values() if c['priority'] == 'insufficient_history')
    j = api.get(f"/api/cases/{c['case_id']}").json()
    assert j['forecast']['value_mw'] is None and j['risk_probability_conditional'] is None
    assert 'No forecast is available' in api.get(f"/api/cases/{c['case_id']}/report.md").text


def test_drawn_endpoints_agree_with_exported_distances():
    drawn = 0
    for c in store.current.cases.values():
        g = c['geometry']['any_historical_catalog']
        if g and g['endpoint_pixel'] is not None:
            p = c['latest_pixels'][g['endpoint_pixel']]
            assert abs(snapmod.distance_km(p['latitude'], p['longitude'], g['latitude'], g['longitude']) * 1000 - c['any_historical_catalog']['distance_m']) < 2
            drawn += 1
    assert drawn > 0
    # The closest Neuquén pixel is from an earlier day and is not in the export, so nothing may be drawn from it.
    assert store.current.cases['neuquen__514_5711']['geometry']['any_historical_catalog']['endpoint_pixel'] is None


def test_replay_does_not_leak_outcomes_before_reveal():
    idx = api.get('/api/replay')
    assert 'subsequent_observed' not in idx.text
    for d in idx.json()['dates']:
        before = api.get(f"/api/replay/{d['origin_date']}/predictions")
        assert not any(k in before.text for k in ('actual_observed', 'observed_next_day', 'elevated_observed'))
        after = api.get(f"/api/replay/{d['origin_date']}/outcomes").json()['outcomes']
        assert {o['cell_id'] for o in after} == {p['cell_id'] for p in before.json()['predictions']}
        assert all(o['elevated_observed_activity'] is None for o in after if not o['observed_next_day'])
    assert api.get('/api/replay/2020-01-01/outcomes').status_code == 404


def test_unsupported_pin_gets_no_prediction():
    j = api.get('/api/nearby', params={'lat': -25, 'lon': 135}).json()
    assert j['coverage'] == 'registry_only' and j['case_at_point'] is None and 'risk' not in json.dumps(j) and 'forecast' not in json.dumps(j)
    assert j['nearest_case'][0]['distance_km'] > 1000
    assert api.get('/api/nearby', params={'lat': 56, 'lon': -112}).json()['coverage'] == 'no_detections_in_export'
    c = store.current.cases['permian__652_3516']
    assert api.get('/api/nearby', params={'lat': c['latitude'], 'lon': c['longitude']}).json()['case_at_point'] == c['case_id']


def test_registry_is_bounded():
    # The flare layer is an optional download, so a fresh clone answers 503 for it and must still serve the fields.
    if not (snapmod.PROCESSED / 'map_annual_flare_latest.geojson').exists():
        assert api.get('/api/registry/flares', params={'bbox': '-180,-85,180,85', 'zoom': 1}).status_code == 503
    w = api.get('/api/registry/fields', params={'bbox': '-180,-85,180,85', 'zoom': 1}).json()
    assert w['clustered'] and len(w['features']) <= 1500 and sum(f['properties']['count'] for f in w['features']) == w['total']
    assert api.get('/api/registry/fields', params={'bbox': 'x', 'zoom': 1}).status_code == 422
    assert api.get('/api/registry/passwords', params={'bbox': '0,0,1,1'}).status_code == 422


def test_no_verdicts_are_collected():
    cid = 'neuquen__514_5711'
    assert api.get('/api/reviews').status_code == 404
    assert api.put(f'/api/cases/{cid}/review', json={'verdict': 'monitor'}).status_code in (404, 405)
    assert not {'review', 'earlier_review'} & set(api.get(f'/api/cases/{cid}').json())
    assert 'verdict' not in api.get(f'/api/cases/{cid}/report.md').text.lower()


def test_reports_are_generated():
    with_picture = 'permian__652_3516'
    without = next(c['case_id'] for c in store.current.cases.values() if c['context']['status'] != 'available')
    short = next(c['case_id'] for c in store.current.cases.values() if c['priority'] == 'insufficient_history')
    for cid in (with_picture, without, short):
        r = api.get(f'/api/cases/{cid}/report.pdf')
        assert r.status_code == 200 and r.content[:5] == b'%PDF-' and len(r.content) > 20_000 and f'heatprint-{cid}.pdf' in r.headers['content-disposition']
        md = api.get(f'/api/cases/{cid}/report.md').text
        for part in ('Why it stands out', 'What the model indicates', 'Supports follow-up', 'Reasons for caution', 'Not known', 'What to do next'):
            assert f'## {part}' in md
    assert api.get('/api/cases/nope/report.pdf').status_code == 404


def test_brief_matches_the_stored_values():
    from server.brief import brief
    for c in store.current.cases.values():
        b = brief(c)
        assert b['unknown'] and all(e['source'] for k in ('supports', 'cautions', 'unknown') for e in b[k])
        assert {e['text'] for e in b['cautions']} >= set(c['cautions'])
        # A supporting sentence may be reworded, never renumbered. A single pass and zero earlier days are not support, so they are left out.
        said = set(re.findall(r'\d+(?:\.\d+)?', ' '.join(e['text'] for e in b['supports'])))
        for t in c['supports']:
            assert set(re.findall(r'\d+(?:\.\d+)?', t)) - ({'0', '1', '30'} if t.startswith('Supporting observations') else set()) <= said, t
        assert (b['model']['rank'], b['model']['of']) == ((c['risk_rank_within_region_sensor'], c['risk_eligible_count']) if c['risk_rank_within_region_sensor'] else (None, None))
        assert '%' not in b['model']['text'] + b['headline']
        assert not re.search(r'illegal|proven|confirmed|polluti', json.dumps(b), re.I)


def test_outcomes_are_shown_only_for_their_own_day():
    from server.brief import brief
    c = next(c for c in store.current.cases.values() if c['risk_rank_within_region_sensor'])
    seen = lambda **o: brief({**c, 'outcome': {'reference_mw': 1.0, 'observed_mw': 3.0, **o}})['model']['outcome']
    assert 'Elevated' in seen(result='elevated') and '3.00 MW' in seen(result='elevated')
    assert 'cannot be scored' in seen(result='not_detected', observed_mw=None) and 'does not mean no heat' in seen(result='not_detected', observed_mw=None)
    assert brief({**c, 'outcome': None})['model']['outcome'] is None


def test_allowlisted_files_only():
    assert api.get('/api/cases/permian__652_3516/context/s2_natural').status_code == 200
    assert api.get('/api/cases/permian__652_3516/context/..%2f..%2fgeometry').status_code in (404, 422)
    for path in ('/.env', '/../.env', '/%2e%2e/.env', '/..%2f..%2f.env', '/data/processed/investigation_export/leads.json'):
        r = api.get(path)
        assert r.status_code == 404 and 'KEY' not in r.text


def test_failed_reload_keeps_last_good(monkeypatch, tmp_path):
    good = store.current.id
    monkeypatch.setattr(snapmod, 'EXPORT', tmp_path)
    assert api.post('/api/snapshot/reload', headers=OP).json() == {'snapshot_id': good, 'error': 'The investigation export could not be read'}
    assert api.get('/api/status').json()['last_reload_error']
    monkeypatch.undo()
    assert api.post('/api/snapshot/reload', headers=OP).json()['error'] is None


def store_copy(name, change=None):
    d = snapmod.APP / 'snapshots' / name
    shutil.copytree(EXPORT, d / 'export')
    (d / 'manifest.json').write_text(json.dumps({'retrieved_utc': '2026-12-25T01:00:00+00:00', 'readings': 5}))
    if change:
        change(d / 'export')
    (snapmod.APP / 'active.json').write_text(json.dumps({'name': name}))


def back_to_bundled():
    (snapmod.APP / 'active.json').unlink()
    assert api.get('/api/status').json()['retrieval']['kind'] == 'bundled'


def test_invalid_snapshot_is_rejected_and_the_last_one_stays():
    good = store.current.id

    def break_dates(e):
        p = e / 'cases/neuquen__514_5711.json'
        c = json.loads(p.read_text()); c['latest_pixels'][0]['observed_utc'] = '2027-01-01T00:00:00+00:00'; p.write_text(json.dumps(c))
    store_copy('broken', break_dates)
    s = api.get('/api/status').json()
    assert s['snapshot_id'] == good and 'pixels belong to the observation date' in s['last_reload_error']
    (snapmod.APP / 'active.json').write_text(json.dumps({'name': '../../etc'}))
    assert 'missing' in api.get('/api/status').json()['last_reload_error'] and store.current.id == good
    back_to_bundled()


def test_valid_snapshot_activates():
    old = store.current.id

    def edit(e):
        m = json.loads((e / 'model_version.json').read_text()); (e / 'model_version.json').write_text(json.dumps({**m, 'note': 'copy'}))
    store_copy('good', edit)
    s = api.get('/api/status').json()
    assert s['snapshot_id'] != old and s['retrieval'] == {'retrieved_utc': '2026-12-25T01:00:00+00:00', 'readings': 5, 'kind': 'refreshed'} and s['last_reload_error'] is None
    assert api.get('/api/showcase').json()['observation_date'] == '2026-12-23'
    back_to_bundled()


def test_operator_actions_need_the_header_and_this_machine():
    for path in ('/api/refresh', '/api/snapshot/reload'):
        assert api.post(path).status_code == 403
    assert TestClient(app, client=('203.0.113.9', 1)).post('/api/refresh', headers=OP).status_code == 403


@pytest.mark.skipif(not (snapmod.ROOT / '.venv/bin/python').exists() or not (snapmod.ROOT / 'models').exists(), reason='needs the research environment and the frozen models, which are not in the repository')
def test_failed_refresh_keeps_everything(tmp_path):
    env = {**os.environ, 'HEATPRINT_APP_DIR': str(tmp_path), 'HEATPRINT_FIRMS_HOST': 'http://127.0.0.1:9', 'FIRMS_MAP_KEY': 'not-a-real-key'}
    r = subprocess.run([sys.executable, 'scripts/refresh_snapshot.py'], cwd=snapmod.ROOT, env=env, capture_output=True, text=True, timeout=120)
    s = json.loads((tmp_path / 'refresh.json').read_text())
    assert r.returncode == 1 and s['state'] == 'failed' and 'did not respond' in s['error']
    assert 'not-a-real-key' not in r.stdout + r.stderr + json.dumps(s)
    assert not (tmp_path / 'active.json').exists() and not (tmp_path / 'work').exists() and not (tmp_path / 'snapshots').exists()


def test_refresh_state_reports_failure_and_interruption():
    p = snapmod.APP / 'refresh.json'
    p.write_text(json.dumps({'state': 'failed', 'error': 'NASA FIRMS did not answer.', 'finished_utc': '2026-12-25T01:00:00+00:00'}))
    assert api.get('/api/refresh').json()['error'] == 'NASA FIRMS did not answer.'
    p.write_text(json.dumps({'state': 'running', 'pid': 999999999, 'stage': 'x'}))
    s = api.get('/api/refresh').json()
    assert s['state'] == 'failed' and 'interrupted' in s['error'] and s['active_day'] == '2026-12-23'
    p.unlink()


def test_refresh_switches_before_it_asks_for_pictures(tmp_path, monkeypatch):
    """Network, models and validation are stubbed. This covers the order of the last steps, not a real retrieval."""
    sys.path.insert(0, str(snapmod.ROOT / 'scripts'))
    import argparse, refresh_snapshot as job
    for k, v in {'APP': tmp_path, 'SNAPS': tmp_path / 'snapshots', 'WORK': tmp_path / 'work', 'STATE': tmp_path / 'refresh.json'}.items():
        monkeypatch.setattr(job, k, v)

    def workspace(w, since):
        shutil.copytree(EXPORT, w / 'data/processed/investigation_export'); (w / 'data/processed/app_cache').mkdir()
    calls = []
    monkeypatch.setattr(job, 'verify_artifacts', lambda: None)
    monkeypatch.setattr(job, 'retrieve', lambda live, today: live.mkdir(parents=True) or [{'rows': 1}] * 240)
    monkeypatch.setattr(job, 'workspace', workspace)
    monkeypatch.setattr(job, 'run', lambda *a, **k: None)
    monkeypatch.setattr(job, 'coverage', lambda *a: {'x': {'files': 240}})
    monkeypatch.setattr(job, 'check_export', lambda *a, **k: {'stub': True})
    monkeypatch.setattr(job.subprocess, 'Popen', lambda args, **k: calls.append((args, json.loads((tmp_path / 'active.json').read_text())['name'], json.loads((tmp_path / 'refresh.json').read_text())['state'])))
    job.refresh(argparse.Namespace(no_activate=False, context=12))
    (args, active, state), = calls
    assert state == 'done' and active in args and args[-4:] == ['--snapshot', active, '--top', '12'] and args[1].endswith('fetch_evidence.py')
    assert (tmp_path / 'snapshots' / active / 'export/leads.json').exists() and not (tmp_path / 'work').exists()


def test_imagery_survives_a_second_retrieval_of_the_same_day(tmp_path, monkeypatch):
    from scripts import refresh_snapshot as r
    monkeypatch.setattr(r, 'APP', tmp_path); monkeypatch.setattr(r, 'SNAPS', tmp_path / 'snapshots')
    old, new = '2026-12-24_A', '2026-12-24_B'
    for cid, same in (('same', True), ('revised', False)):
        for name in (old, new):
            r.write(r.SNAPS / name / f'export/cases/{cid}.json', {'latest_pixels': [{'frp_mw': 1 if same or name == old else 2}]})
        r.write(tmp_path / 'evidence' / old / cid / 'result.json', {'status': 'available'})
    assert r.keep_evidence(new) == 1
    assert (tmp_path / 'evidence' / new / 'same/result.json').exists() and not (tmp_path / 'evidence' / new / 'revised').exists()


def test_source_rows_are_checked_before_use():
    sys.path.insert(0, str(snapmod.ROOT / 'scripts'))
    from refresh_snapshot import parse
    head = 'latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight\n'
    row = lambda **k: ','.join(str({**dict(lat=32, lon=-103, b='300', s=.4, t=.4, d='2026-12-24', h='0812', sat='N20', i='VIIRS', c='n', v='2', b5='290', f=1.2, dn='N'), **k}[x]) for x in ('lat', 'lon', 'b', 's', 't', 'd', 'h', 'sat', 'i', 'c', 'v', 'b5', 'f', 'dn')) + '\n'
    ok = lambda text: parse(text.encode(), [-104, 31, -102, 33], 'VIIRS_NOAA20_NRT', '2026-12-20', 5)
    assert ok(head) == 0 and ok(head + row()) == 1
    for bad in ('Invalid MAP_KEY', head + row(d='2026-12-25'), head + row(sat='N21'), head + row(lat=50), head + row(f=-1)):
        with pytest.raises(ValueError):
            ok(bad)


# --- dated imagery beside a snapshot --------------------------------------------------------------------------------
def test_evidence_states_and_overlay():
    from server import evidence
    cid = next(c['case_id'] for c in store.current.cases.values() if c['context']['status'] != 'available')
    url, d = f'/api/cases/{cid}/evidence', snapmod.APP / 'evidence' / store.current.name / cid
    assert api.get(url).json()['state'] == 'idle' and api.get(f'/api/cases/{cid}/context/s2_natural').status_code == 404
    d.mkdir(parents=True)
    (d / 'result.json').write_text(json.dumps({'status': 'unavailable', 'reason': 'No clear pass.', 'checked_utc': '2026-12-25T01:00:00+00:00'}))
    s = api.get(url).json()
    assert s['state'] == 'unavailable' and s['reason'] == 'No clear pass.'
    assert next(r for r in api.get('/api/leads').json()['leads'] if r['case_id'] == cid)['has_context'] is False
    layers = store.current.cases['permian__652_3516']['context']
    (d / 's2_natural.webp').write_bytes(b'x')
    (d / 'result.json').write_text(json.dumps({'status': 'available', 'checked_utc': 'x', 'context': {k: layers[k] for k in ('layers', 'swir_check')}}))
    os.utime(d / 'result.json', (2e9, 2e9))
    assert api.get(url).json()['state'] == 'available' and api.get(f'/api/cases/{cid}').json()['context']['layers']
    assert api.get(f'/api/cases/{cid}/context/s2_natural').content == b'x'
    # Already here: asking again starts nothing.
    assert api.post(url, headers=OP).json()['state'] == 'available' and evidence.job is None
    # The snapshot itself was not touched.
    assert store.current.cases[cid]['context']['status'] != 'available'
    shutil.rmtree(snapmod.APP / 'evidence')


def test_evidence_requests_are_guarded_and_never_doubled(monkeypatch):
    from server import evidence
    a, b = [c for c in store.current.cases if store.current.cases[c]['context']['status'] != 'available'][:2]
    started = []
    monkeypatch.setattr(evidence, 'start', lambda c, name: started.append(c['case_id']))
    monkeypatch.setattr(evidence, 'configured', lambda: True)
    assert api.post(f'/api/cases/{a}/evidence').status_code == 403
    assert TestClient(app, client=('203.0.113.9', 1)).post(f'/api/cases/{a}/evidence', headers=OP).status_code == 403
    monkeypatch.setattr(evidence, 'running', lambda: {'case_id': a, 'stage': 'Requesting'})
    assert api.post(f'/api/cases/{a}/evidence', headers=OP).json()['state'] == 'running'
    assert api.post(f'/api/cases/{b}/evidence', headers=OP).status_code == 409
    assert started == []
    monkeypatch.setattr(evidence, 'running', lambda: None)
    api.post(f'/api/cases/{b}/evidence', headers=OP)
    assert started == [b]
    monkeypatch.setattr(evidence, 'configured', lambda: False)
    assert api.post(f'/api/cases/{a}/evidence', headers=OP).status_code == 409 and started == [b]


def test_public_copy_never_retrieves_and_sets_no_cookie(monkeypatch):
    monkeypatch.setattr(snapmod, 'PUBLIC', True)
    one, cid = TestClient(app), 'neuquen__514_5711'
    r = one.get('/api/status')
    assert r.json()['copy']['public'] is True and 'set-cookie' not in r.headers
    for path in ('/api/refresh', '/api/snapshot/reload', f'/api/cases/{cid}/evidence'):
        assert one.post(path, headers=OP).status_code == 403


# --- published comparison -------------------------------------------------------------------------------------------
def test_health_and_flare_layer_reader(tmp_path):
    assert api.get('/api/health').json()['ok']
    import zipfile
    sys.path.insert(0, str(snapmod.ROOT / 'scripts'))
    from fetch_flare_layer import layer
    ns, rel = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    head = ['id', 'Year', 'Country', 'Flaring Vol (million m3)', 'lat', 'lon']
    rows = [head, ['a', '2024', 'X', '1', '10', '20'], ['b', '2025', 'Y', '2.5', '11', '21'], ['c', '2025', 'Y', '3', 'bad', '21']]
    cells = ''.join(f'<row r="{i}">' + ''.join(f'<c r="{chr(65 + j)}{i}" t="inlineStr"><is><t>{v}</t></is></c>' for j, v in enumerate(r)) + '</row>' for i, r in enumerate(rows, 1))
    with zipfile.ZipFile(tmp_path / 'x.xlsx', 'w') as z:
        z.writestr('xl/workbook.xml', f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets><sheet name="Dashboard_file" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{ns}"><sheetData>{cells}</sheetData></worksheet>')
    f = layer(tmp_path / 'x.xlsx')['features']
    assert [(x['properties']['id'], x['geometry']['coordinates'], x['properties']['Flaring Vol (million m3)']) for x in f] == [('b', [21, 11], 2.5)]


def test_ranking_comparison_is_served_as_measured():
    saved = json.loads((snapmod.ROOT / 'reports/ranking_comparison/results.json').read_text())
    r = api.get('/api/benchmark').json()['ranking']
    assert r == saved and all(r['reproduction']['checks'].values())
    assert {m: v['elevated_found'] for m, v in r['pooled'].items()} == {'intensity': 99, 'anomaly': 201, 'ml': 296, 'heatprint': 112, 'rise': 168}
    assert len({v['reviewed'] for v in r['pooled'].values()}) == 1


def test_rewording_keeps_every_number_and_covers_every_exported_sentence():
    """The reader sees clearer sentences. The stored exports, their numbers and their caveats stay as they were."""
    from server.wording import RULES, reword
    numbers = lambda t: re.findall(r'\d+(?:\.\d+)?', t)
    exports = [snapmod.EXPORT, *(d / 'export' for d in sorted((snapmod.DEMO / 'snapshots').glob('*')))]
    seen = set()
    for e in exports:
        for p in (e / 'cases').glob('*.json'):
            c = json.loads(p.read_text())
            seen |= {*c['supports'], *c['cautions'], *c['limits'], c['reason'], c['next_step'], c['forecast']['condition']}
    assert len(seen) > 100
    for t in seen:
        new = reword(t)
        assert any(r.fullmatch(t) for r, _ in RULES), t
        # Counted words such as "eleven" are never introduced, so the digits must match one for one.
        assert sorted(numbers(new)) == sorted(numbers(t)), (t, new)
        assert 'independent' not in new and 'catalog ' not in new and '(es)' not in new and '(s)' not in new
    assert reword('A sentence nobody has mapped yet, 12.5 MW.') == 'A sentence nobody has mapped yet, 12.5 MW.'
    c = next(iter(store.current.cases.values()))
    raw = json.loads((snapmod.places(store.current.name)[0] / 'cases' / f"{c['case_id']}.json").read_text())
    assert c['forecast']['value_mw'] == raw['forecast']['value_mw'] and c['risk_probability_conditional'] == raw['risk_probability_conditional'] and len(c['cautions']) == len(raw['cautions'])


# --- evaluation -----------------------------------------------------------------------------------------------------
def test_evaluation_is_served_as_measured():
    e = api.get('/api/evaluation').json()
    assert e == json.loads((snapmod.ROOT / 'reports/evaluation/evaluation.json').read_text())
    old = api.get('/api/benchmark').json()['ranking']['pooled']
    assert {k: e['ranking'][k]['elevated_in_top_tenth'] for k in ('model', 'ratio', 'power', 'queue')} == {k: old[m]['elevated_found'] for k, m in (('model', 'ml'), ('ratio', 'anomaly'), ('power', 'intensity'), ('queue', 'heatprint'))}
    assert all(a['passed'] for a in e['leakage_audit'].values())
    # The app shows ranks, not percentages, for as long as this stays false.
    assert e['calibration']['percentages_supported'] is False


def test_the_usual_level_uses_earlier_days_only():
    import statistics
    for c in store.current.cases.values():
        before = [t['observed_median_mw'] for t in c['timeline'] if t['date'] < c['observation_date']]
        if len(before) >= 7:
            assert c['prior_7_observed_median_mw'] == pytest.approx(statistics.median(before[-7:])), c['case_id']


@pytest.mark.skipif(not (snapmod.ROOT / 'demo/active.json').exists(), reason='needs the stored demo data')
def test_demo_cases_match_what_the_video_says():
    """Runs apart, because the public copy reads its data location when it starts."""
    import os, subprocess, sys
    code = '''
from fastapi.testclient import TestClient
from server.main import app
with TestClient(app) as c:
    a, b, d = (c.get('/api/cases/' + i).json() for i in ('kuwait__767_3211', 'kuwait__815_3362', 'saudi_east__331_2785'))
    assert a['observation_date'] == b['observation_date'] == '2026-12-24' and a['region'] == b['region']
    assert (round(a['latest_observed_mw'], 2), a['priority'], a['outcome']['result']) == (19.23, 'routine_observed', 'not_elevated')
    assert (round(b['latest_observed_mw'], 2), b['priority'], b['queue_rank'], b['outcome']['result']) == (6.31, 'review_first', 1, 'elevated')
    assert b['brief']['headline'].startswith('4.7 times') and b['in_country'] == b['near_place']['country'] == 'Iran' and b['region_label'] == 'Kuwait area' and b['brief']['model']['rank'] == 1
    assert d['priority'] == 'review_first' and d['outcome']['result'] == 'elevated' and d['brief']['cautions']
    for x in (a, b, d):
        assert c.get('/api/cases/' + x['case_id'] + '/report.pdf').content.startswith(b'%PDF')
'''
    r = subprocess.run([sys.executable, '-c', code], cwd=snapmod.ROOT, env={**os.environ, 'HEATPRINT_DATA': 'demo', 'HEATPRINT_PUBLIC': '1'}, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]


def test_country_comes_from_the_coordinates_not_the_monitored_area():
    from server.snapshot import country_of
    assert country_of('kuwait', 30.3533, 48.2820) == 'Iran' and country_of('kuwait', 29.0037, 47.7459) == 'Kuwait' and country_of('kuwait', 30.5, 47.4) == 'Iraq'
    assert country_of('permian', 31.8, -103.0) == 'United States' and country_of('nowhere', 0, 0) is None
    for c in store.current.cases.values():
        assert c['place_name'] and 'in_country' in c


def test_relief_tiles_and_blank_fallback(monkeypatch):
    from zipfile import ZipFile
    from server.main import BLANK

    with ZipFile(snapmod.DEMO / 'processed/app_cache/ink.zip') as archive:
        monkeypatch.setattr('server.main.TILES', archive)
        tile = archive.namelist()[0]
        response = api.get('/api/ink/' + tile)
        assert response.headers['content-type'] == 'image/webp'
        assert response.content == archive.read(tile)
        missing = api.get('/api/ink/0/99999/99999.webp')
        assert missing.headers['content-type'] == 'image/png'
        assert missing.content == BLANK
