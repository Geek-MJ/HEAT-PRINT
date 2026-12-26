"""Dated imagery kept beside a snapshot. scripts/fetch_evidence.py writes it; this only reads it, starts it and reports its state."""
from __future__ import annotations
import json, os, re, subprocess
from pathlib import Path

from . import snapshot as snapmod
from .snapshot import ROOT, optional
from .wording import present_context

job: subprocess.Popen | None = None
_seen: dict[Path, tuple[float, dict]] = {}


def folder(name, case_id) -> Path | None:
    """The stored answer for one place, from this machine first and then from the demo data that ships with the project."""
    for home in (snapmod.APP / 'evidence', snapmod.DEMO / 'evidence'):
        if (home / name / case_id / 'result.json').exists():
            return home / name / case_id
    return None


def result(name, case_id) -> dict | None:
    d = folder(name, case_id)
    if d is None:
        return None
    p = d / 'result.json'; t = p.stat().st_mtime
    if _seen.get(p, (None,))[0] != t:
        _seen[p] = (t, optional(p) or {})
    return _seen[p][1]


def merge(c, name):
    """The case with its newest evidence. Imagery stored inside the snapshot always wins, so nothing is shown twice."""
    r = None if c['context']['status'] == 'available' else result(name, c['case_id'])
    if not r:
        return c
    if r.get('status') == 'available':
        return {**c, 'context': {'status': 'available', **present_context(r['context'])}}
    return {**c, 'context': {'status': r.get('status', 'failed'), 'reason': r.get('reason'), 'checked_utc': r.get('checked_utc')}}


def configured():
    if snapmod.PUBLIC or not (ROOT / '.venv/bin/python').exists():
        return False
    try:
        rows = (ROOT / '.env').read_text().splitlines()
        return all(any(re.match(rf'{k}=\S', x) for x in rows) for k in ('CDSE_CLIENT_ID', 'CDSE_CLIENT_SECRET'))
    except OSError:
        return False


def running():
    """The current retrieval, or None. A stopped process never looks like a running one."""
    s = optional(snapmod.APP / 'evidence/job.json') or {}
    if job is not None and job.poll() is None:
        return s if s.get('pid') == job.pid else {'case_id': getattr(job, 'case_id', None), 'stage': 'Starting'}
    if s.get('state') != 'running':
        return None
    if job is not None and s.get('pid') == job.pid:
        return None
    try:
        os.kill(int(s['pid']), 0)
        return s
    except (OSError, TypeError, ValueError, KeyError):
        return None


def state(c, name):
    now, have = running(), merge(c, name)['context']
    mine = bool(now) and now.get('case_id') == c['case_id']
    kind = 'available' if have['status'] == 'available' else 'running' if mine else have['status'] if have['status'] in ('unavailable', 'failed') else 'idle'
    why = None
    if kind in ('idle', 'failed', 'unavailable') and not configured():
        why = 'This public copy displays stored imagery only and cannot request new images.' if snapmod.PUBLIC else 'New imagery requires Copernicus credentials and the local data tools. Stored imagery remains available.'
    elif kind in ('idle', 'failed', 'unavailable') and now:
        why = 'Imagery for another location is being retrieved. Try again shortly.'
    return {'state': kind, 'stage': now.get('stage') if mine else None, 'reason': have.get('reason'), 'checked_utc': have.get('checked_utc'), 'can_start': kind in ('idle', 'failed', 'unavailable') and why is None, 'blocked': why}


def start(c, name):
    global job
    snapmod.APP.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}
    job = subprocess.Popen([str(ROOT / '.venv/bin/python'), str(ROOT / 'scripts/fetch_evidence.py'), '--case', c['case_id'], '--snapshot', name, '--again'], cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    job.case_id = c['case_id']
