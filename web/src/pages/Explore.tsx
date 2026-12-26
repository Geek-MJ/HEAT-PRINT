import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigationType } from 'react-router-dom'
import MapView, { type Basemap, type Fly, type LayerKey, type RegistryStats } from '../components/MapView'
import { Refresh } from '../components/Refresh'
import { Failed, Facts, Loading, Mark, PriorityTag } from '../components/ui'
import { request, useApi, useLeads, useStatus } from '../lib/api'
import { MODEL, PRIORITIES, PRIORITY, coord, day, km, mw, parsePoint, placeName, plural, sensor, townLine, utc, weak } from '../lib/format'
import { useMedia, useWorkspace } from '../lib/state'
import type { CaseFile, Lead, Nearby, Region, SearchHit, Status } from '../lib/types'

const DEFAULT: LayerKey[] = ['cases', 'regions'], CLOSE = 12.2, FIRST = 10
const EXTRA: [LayerKey, string, string][] = [['regions', 'Monitored areas', 'k-box'], ['fields', 'Oil and gas fields', 'k-field'], ['flares', 'Catalogued flares', 'k-tri'], ['relief', 'Terrain shading', 'k-relief']]
const point = (v: string | null) => { const p = v ? parsePoint(v) : null; return p && p !== 'outside' ? p : null }

export default function Explore() {
  const w = useWorkspace(), { f, set, apply, params } = w, wide = useMedia('(min-width: 900px)'), { key } = useLocation(), kind = useNavigationType()
  const { data: status } = useStatus(), { data, error, retry } = useLeads()
  const layers = useMemo(() => (params.get('layers')?.split(',') ?? DEFAULT) as LayerKey[], [params.get('layers')]) // eslint-disable-line
  const basemap: Basemap = params.get('basemap') === 'satellite' ? 'satellite' : 'map'
  const [sceneCase, setSceneCase] = useState<string | null>(null), [panels, setPanels] = useState(0)
  const pin = useMemo(() => point(params.get('pin')), [params.get('pin')]) // eslint-disable-line
  const view = params.get('lat') && params.get('lng') ? { lat: +params.get('lat')!, lng: +params.get('lng')!, z: +(params.get('z') ?? 4) } : null
  const [start] = useState(view), [fly, setFly] = useState<Fly | null>(null), [reg, setReg] = useState<RegistryStats>({}), first = useRef(true), drawer = useRef<HTMLElement>(null), chosen = useRef(false), rowsBox = useRef<HTMLOListElement>(null)
  const leads = useMemo(() => data?.leads ?? [], [data]), rows = useMemo(() => apply(leads), [apply, leads]), sel = leads.find((l) => l.case_id === f.selected), area = status?.regions.find((r) => r.id === params.get('area'))
  const shown = useMemo(() => (sel && !rows.includes(sel) ? [...rows, sel] : rows), [rows, sel])
  const near = useApi<Nearby>(pin ? `/api/nearby?lat=${pin.lat}&lon=${pin.lon}` : null), file = useApi<CaseFile>(sel ? `/api/cases/${sel.case_id}` : null).data
  const go = useCallback((lat: number, lon: number, z?: number) => setFly({ lat, lon, z, key: `${lat},${lon},${Date.now()}` }), [])
  // Each choice is a step in the browser history. Moving the map only updates the current step.
  const choose = useCallback((patch: Record<string, string | null>, push = true) => { chosen.current = true; setSceneCase(null); setPanels((n) => n + 1); set({ case: null, pin: null, area: null, ...patch }, push) }, [set])
  const pick = useCallback((l: { case_id: string; latitude: number; longitude: number }, push = true) => { choose({ case: l.case_id }, push); go(l.latitude, l.longitude, CLOSE) }, [choose, go])
  const pickId = useCallback((id: string) => { const l = leads.find((x) => x.case_id === id); if (l) pick(l) }, [leads, pick])
  const drop = useCallback((lat: number, lon: number) => choose({ pin: `${lat.toFixed(5)},${lon.toFixed(5)}` }), [choose])
  const enter = useCallback((id: string) => { const r = status?.regions.find((x) => x.id === id); if (!r?.bbox) return; choose({ area: id }); setFly({ lat: 0, lon: 0, bbox: r.bbox, key: id + Date.now() }) }, [choose, status])
  const onMove = useCallback((v: { lat: number; lng: number; z: number }) => set({ lat: v.lat.toFixed(4), lng: v.lng.toFixed(4), z: v.z.toFixed(2) }), [set])
  const close = useCallback(() => { setSceneCase(null); set({ case: null, pin: null, area: null }, true); document.querySelector<HTMLElement>('.explore canvas')?.focus({ preventScroll: true }) }, [set])
  // A point inside an observed cell opens that cell. Any other point never borrows a prediction.
  useEffect(() => { const id = near.data?.case_at_point, l = leads.find((x) => x.case_id === id); if (l) pick(l, false) }, [near.data]) // eslint-disable-line
  // A shared link that names a place without a view opens at that place.
  useEffect(() => { if (start || fly) return; if (sel) go(sel.latitude, sel.longitude, CLOSE); else if (pin) go(pin.lat, pin.lon, 7); else if (area?.bbox) setFly({ lat: 0, lon: 0, bbox: area.bbox, key: area.id }) }, [!!sel, !!area]) // eslint-disable-line
  // Browser Back and Forward restore the earlier selection together with its view.
  useEffect(() => { if (first.current) { first.current = false; return } if (kind !== 'POP') return; setSceneCase(null); setFly(view ? { lat: view.lat, lon: view.lng, z: view.z, exact: true, key: 'back' + key } : { lat: 0, lon: 0, key: 'world' + key }) }, [key]) // eslint-disable-line
  // A location chosen on the map, or on an earlier visit, is brought into view in the list.
  useEffect(() => { const e = f.selected && rowsBox.current?.querySelector<HTMLElement>(`[data-id="${CSS.escape(f.selected)}"]`); if (e) { const box = rowsBox.current!, y = e.offsetTop - box.offsetTop; if (y < box.scrollTop || y + e.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTop = y - 40 } }, [f.selected, !!data, !!status]) // eslint-disable-line
  const open = sel?.case_id ?? params.get('pin') ?? area?.id ?? null
  useEffect(() => { if (open && chosen.current) drawer.current?.focus({ preventScroll: true }); chosen.current = false }, [open])
  useEffect(() => { if (!open) return; const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !e.defaultPrevented) close() }; addEventListener('keydown', esc); return () => removeEventListener('keydown', esc) }, [open, close])
  if (error) return <main id="main" className="page"><Failed error={error} retry={retry} what="The map" /></main>
  if (!data || !status) return <main id="main" className="page"><Loading what="the map" /></main>
  const toggle = (k: LayerKey) => set({ layers: (layers.includes(k) ? layers.filter((x) => x !== k) : [...layers, k]).join(',') || 'none' })
  const other = [f.region && status.regions.find((r) => r.id === f.region)?.label, f.sensor && sensor(f.sensor), ...f.priority.map((p) => PRIORITY[p].label)].filter(Boolean).join(', ')
  const scene = (l: Lead) => { const L = file?.context.layers?.s2_natural; if (!L) return; if (sceneCase === l.case_id) { setSceneCase(null); return } setSceneCase(l.case_id); setFly({ lat: l.latitude, lon: l.longitude, bbox: L.bounds, key: 'scene' + Date.now() }) }
  const side = (label: string, body: ReactNode) => <aside className="drawer" ref={drawer} tabIndex={-1} aria-label={label}><button className="close" onClick={close}>Close</button>{body}</aside>
  // On a phone the three panels share one row and only one is open at a time.
  const panel = (k: string, label: string, body: ReactNode, on = false) => <details key={k + wide + (wide ? '' : panels)} className={`ex-panel ex-${k}`} name={wide ? undefined : 'ex'} open={wide && on}><summary>{label}</summary><div>{body}</div></details>
  const byRegion = (id: string) => { const r = status.regions.find((x) => x.id === id); if (r && !r.observed_cells) { set({ region: null }); enter(id); return } choose({ region: id || null, all: null }); setFly(r?.bbox ? { lat: 0, lon: 0, bbox: r.bbox, key: id + Date.now() } : { lat: 0, lon: 0, key: 'world' + Date.now() }) }
  const top = params.get('all') || rows.findIndex((l) => l.case_id === f.selected) >= FIRST ? rows : rows.slice(0, FIRST)
  const filters = <div className="ex-pick">
    <label><span>Monitored area</span><select value={f.region} onChange={(e) => byRegion(e.target.value)}><option value="">All areas</option>{[...status.regions].sort((a, b) => b.observed_cells - a.observed_cells).map((r) => <option key={r.id} value={r.id}>{r.label} ({r.observed_cells || 'no detections'})</option>)}</select></label>
    <label><span>Priority</span><select value={f.priority[0] ?? ''} onChange={(e) => set({ priority: e.target.value || null, all: null })}><option value="">All priorities</option>{PRIORITIES.map((p) => <option key={p} value={p}>{PRIORITY[p].label} ({leads.filter((l) => l.priority === p && (!f.region || l.region === f.region)).length})</option>)}</select></label>
  </div>
  const list = <>{rows.length ? <ol className="ex-list" ref={rowsBox}>{top.map((l) => <li key={l.case_id}><button data-id={l.case_id} aria-pressed={f.selected === l.case_id} onClick={() => pick(l)}><i>{l.queue_rank}</i><span><b><Mark p={l.priority} size={15} />{placeName(l)}</b>{l.headline}</span><strong>{l.latest_observed_mw.toFixed(1)}<small>MW</small></strong></button></li>)}</ol> : <p className="ex-none">No locations match. <button onClick={w.clear}>Clear filters</button></p>}
    {top.length < rows.length && <button className="ex-all" onClick={() => set({ all: '1' })}>Show all {rows.length}</button>}</>
  return (
    <main id="main" className="explore">
      <h1 className="vh">Explore</h1>
      <section className="ex-side" aria-label="Map controls">
        <Search onHit={(h) => { if (h.type === 'region') enter(h.id); else if (h.type === 'location') pickId(h.id); else { choose({ ...(h.type === 'field' && !layers.includes('fields') ? { layers: [...layers, 'fields'].join(',') } : {}) }); go(h.lat!, h.lon!, 9) } }} onPoint={(lat, lon) => { drop(lat, lon); go(lat, lon, 8) }} />
        <p className="ex-date"><b>{leads.length} locations</b> with heat on <b>{day(status.observation_date)}</b><span>{status.regions.filter((r) => r.observed_cells).length} of {status.regions.length} monitored areas had detections. Nothing outside the outlined areas is analysed.</span></p>
        <div className="ex-panels">
          {wide ? <>{filters}<section className="ex-panel ex-top" aria-labelledby="top-h"><h2 id="top-h">{top.length < rows.length ? `First ${top.length} to look at` : `All ${rows.length} locations`}</h2>{list}</section></> : <>{panel('top', `Top ${Math.min(FIRST, rows.length)}`, list)}{panel('pick', 'Filter', filters)}</>}
          {panel('layers', wide ? 'Map layers' : 'Layers', <div role="group" aria-label="Map layers">{EXTRA.map(([k, l, c]) => <label key={k}><input type="checkbox" checked={layers.includes(k)} onChange={() => toggle(k)} /><i className={c} />{l}{layers.includes(k) && reg[k] && <b>{reg[k].error ? 'unavailable' : reg[k].total.toLocaleString('en')}</b>}</label>)}</div>)}
          {wide && !status.copy.public && <details className="ex-panel ex-data"><summary>Data and updates</summary><div><Refresh s={status} /></div></details>}
        </div>
      </section>
      <div className="ex-map">
        <MapView leads={shown} regions={status.regions} layers={layers} selected={f.selected} onSelect={pickId} onRegion={enter} onPin={drop} pin={pin} start={start} onMove={onMove} fly={fly} detail={file ?? null} basemap={basemap} imagery={sceneCase && sceneCase === sel?.case_id ? 's2_natural' : null} onBasemapChange={(mode) => { setSceneCase(null); set({ basemap: mode === 'satellite' ? mode : null }) }} onRegistry={setReg} label="World map of satellite thermal observations. Select a marker for details, or any other point for nearby records." />
        {w.active && <p className="ex-filter" role="status">Showing {rows.length} of {leads.length}: {other}<button onClick={w.clear}>Clear</button></p>}
        {sel ? side('Selected location', <Place l={sel} ready={!!file?.context.layers?.s2_natural} scene={sceneCase === sel.case_id} onScene={() => scene(sel)} />)
          : pin ? side('Selected point', <><h2>{coord(pin.lat, pin.lon)}</h2>{near.error ? <Failed error={near.error} retry={near.retry} what="This location" /> : !near.data ? <Loading what="nearby records" /> : <Point n={near.data} onArea={enter} onCase={pickId} />}</>)
            : area && side('Monitored area', <Area r={area} s={status} leads={leads.filter((l) => l.region === area.id)} onCase={pick} onList={() => byRegion(area.id)} />)}
      </div>
    </main>
  )
}

/** A short preview: what, how strong, why, what can be examined. The case page holds the rest. */
function Place({ l, ready, scene, onScene }: { l: Lead; ready: boolean; scene: boolean; onScene: () => void }) {
  const k = weak(l)
  return <>
    <PriorityTag p={l.priority} />
    <h2>{placeName(l)}</h2><p>{townLine(l) && <>{townLine(l)}<br /></>}Country: <b>{l.in_country ?? 'Not available'}</b><br />Monitored area: <b>{l.region_label}</b></p><p className="mono">{coord(l.latitude, l.longitude)}</p>
    <p className="d-mw"><b>{mw(l.latest_observed_mw)}</b>on {day(l.observation_date)}</p>
    <p className="d-why"><b>{l.headline}.</b></p>{k && <p className="weak">{k}</p>}
    <ul className="d-facts"><li>Detected on {l.recent_distinct_observed_days} of the last 30 days</li><li>{l.risk_rank_within_region_sensor != null ? `Model rank ${l.risk_rank_within_region_sensor} of ${l.risk_eligible_count}` : 'No model rank'}</li><li>{l.has_context ? 'Dated satellite image stored' : 'No dated satellite image'}</li></ul>
    <div className="row"><Link className="btn btn-hot" to={`/cases/${l.case_id}`} data-fk="open-case">Open investigation</Link>{l.has_context && <button className="btn" aria-pressed={scene} disabled={!ready} onClick={onScene}>{scene ? 'Hide image' : 'Show image'}</button>}</div>
  </>
}

/** What NASA returned for a region, without inferring why nothing was detected. */
function Retrieval({ r, date }: { r: Region; date: string }) {
  const q = r.retrieval
  if (!q) return <p>Source files for this region are not stored locally, so retrieval details are unavailable.</p>
  if (r.observed_cells) return <p>NASA FIRMS returned {q.readings.toLocaleString('en')} thermal detections since {day(q.window_start)}, recorded on {plural(q.days_with_readings, 'day')}.</p>
  return <><p><b>No detections were recorded on {day(date)}.</b> All {q.files} NASA FIRMS requests for this region were completed. The files contain {plural(q.readings, 'thermal detection')} on {plural(q.days_with_readings, 'day')} since {day(q.window_start)}{q.last_reading && <>, most recently on {day(q.last_reading)}</>}.</p>
    <p>The files list positive detections only. They do not show whether cloud, timing or low intensity prevented detection, so thermal activity in this region is unknown.</p></>
}

function Area({ r, s, leads, onCase, onList }: { r: Region; s: Status; leads: Lead[]; onCase: (l: Lead) => void; onList: () => void }) {
  const [w, S, e, n] = r.bbox!, models = [...new Set(leads.map((l) => l.risk_model_version))].filter((k) => k !== 'unavailable'), more = <Facts rows={[['Boundary', <>{coord(S, w, 1)}<br />to {coord(n, e, 1)}</>], ...(models.length ? [['Risk model', models.map((k) => MODEL[k]).join(', ')] as [string, string]] : []), ...(leads.length ? [['Locations with a model rank', `${leads.filter((l) => l.risk_rank_within_region_sensor != null).length} of ${leads.length}`] as [string, string]] : []), ['Retrieved', s.retrieval.retrieved_utc ? utc(s.retrieval.retrieved_utc) : 'time not recorded']]} />
  return <>
    <h2>{r.label}</h2><p>{r.country}</p>
    {r.observed_cells > 0 ? <>
      <p className="d-mw"><b>{r.observed_cells}</b>{r.observed_cells === 1 ? 'location' : 'locations'} with thermal activity on {day(s.observation_date)}</p>
      <h3>Highest priority</h3><ul className="tops">{leads.slice(0, 4).map((l) => <li key={l.case_id}><button onClick={() => onCase(l)}><Mark p={l.priority} />{placeName(l)}<b>{mw(l.latest_observed_mw)}</b></button></li>)}</ul>
      <div className="row"><button className="btn btn-hot" onClick={onList}>List this area</button></div>
      <details><summary>Source records and coverage</summary><Retrieval r={r} date={s.observation_date} />{more}</details>
    </> : <><Retrieval r={r} date={s.observation_date} /><details><summary>Coverage details</summary>{more}</details></>}
  </>
}

function Point({ n, onCase, onArea }: { n: Nearby; onCase: (id: string) => void; onArea: (id: string) => void }) {
  const c = n.nearest_case[0], r = n.region
  return <>
    <p>{n.coverage === 'registry_only' ? <><b>Outside the monitored areas.</b> HEATPRINT does not analyse thermal observations at this location, so no observation or forecast is available.</> : n.coverage === 'no_detections_in_export' ? <><b>Within {r!.label}, with no detections recorded.</b> No forecast is available for this location.</> : <><b>Within {r!.label}, with no detection recorded in this grid cell on {day(n.observation_date)}.</b> Thermal activity is unknown, not zero. No forecast is available.</>}</p>
    {n.coverage === 'no_detections_in_export' && <div className="row"><button className="btn" onClick={() => onArea(r!.id)}>View source records for this region</button></div>}
    <h3>Records within {n.search_radius_km} km</h3>
    {n.fields == null && n.flares == null ? <p>The record sets are not stored locally.</p> : !n.fields?.length && !n.flares?.length ? <p>No records found. Both record sets are incomplete.</p> : <ul className="near">{n.fields?.slice(0, 3).map((x) => <li key={x.id}><i className="k-field" /><span>{x.name}<em>Field centroid, {x.accuracy ?? 'unknown'} location, {x.status ?? 'status unknown'}</em></span><b>{km(x.distance_km)}</b></li>)}{n.flares?.slice(0, 3).map((x) => <li key={x.id}><i className="k-tri" /><span>Catalogued flare, {x.year}<em>{x.volume_million_m3 == null ? 'annual volume not given' : `${x.volume_million_m3.toFixed(1)} million m³, annual estimate`}</em></span><b>{km(x.distance_km)}</b></li>)}</ul>}
    {c && <div className="row"><button className="btn" onClick={() => onCase(c.case_id)}>Nearest thermal activity, {km(c.distance_km)}</button></div>}
  </>
}

const KIND = { region: 'Monitored region', location: 'Thermal activity', place: 'Town', field: 'Oil or gas field' }
function Search({ onHit, onPoint }: { onHit: (h: SearchHit) => void; onPoint: (lat: number, lon: number) => void }) {
  const [q, setQ] = useState(''), [hits, setHits] = useState<SearchHit[] | null>(null), [i, setI] = useState(0), [bad, setBad] = useState(false), t = useRef(0), at = parsePoint(q)
  useEffect(() => { clearTimeout(t.current); setBad(false); if (q.trim().length < 2 || at) { setHits(null); return } let on = true; t.current = window.setTimeout(() => request<{ results: SearchHit[] }>(`/api/search?q=${encodeURIComponent(q.trim())}`).then((d) => { if (on) { setHits(d.results); setI(0) } }, () => on && setBad(true)), 160); return () => { on = false } }, [q]) // eslint-disable-line
  const choose = (h: SearchHit) => { setQ(''); setHits(null); onHit(h) }
  return (
    <form className="ex-search" role="search" onSubmit={(e) => { e.preventDefault(); if (at && at !== 'outside') { onPoint(at.lat, at.lon); setQ('') } else if (hits?.[i]) choose(hits[i]) }}>
      <label htmlFor="as">Search</label>
      <input id="as" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Region, town or coordinates" autoComplete="off" role="combobox" aria-expanded={!!hits?.length} aria-controls="as-list" aria-activedescendant={hits?.length ? `as-${i}` : undefined}
        onKeyDown={(e) => { if (e.key === 'Escape') { if (q) { e.preventDefault(); setQ(''); setHits(null) } return } if (!hits?.length) return; if (e.key === 'ArrowDown') { e.preventDefault(); setI((i + 1) % hits.length) } if (e.key === 'ArrowUp') { e.preventDefault(); setI((i + hits.length - 1) % hits.length) } }} />
      {at && at !== 'outside' && <button className="btn btn-hot">Go to {coord(at.lat, at.lon, 3)}</button>}
      {at === 'outside' && <p className="msg msg-bad">Latitude must be between −90 and 90, and longitude between −180 and 180.</p>}
      {bad && <p className="msg msg-bad" role="alert">Search is unavailable. Try again.</p>}
      {hits && <ul id="as-list" role="listbox">{hits.length ? hits.map((h, k) => <li key={h.type + h.id} id={`as-${k}`} role="option" aria-selected={k === i} onMouseDown={(e) => { e.preventDefault(); choose(h) }}><b>{h.label}</b><span>{KIND[h.type]}. {h.detail}</span></li>) : <li className="none">No results. Try a country, town or coordinates such as 31.77, -103.39.</li>}</ul>}
    </form>
  )
}
