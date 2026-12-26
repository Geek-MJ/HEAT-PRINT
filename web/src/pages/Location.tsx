import { lazy, Suspense, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { CompareDrawer } from '../components/CompareDrawer'
import { Pictures } from '../components/Pictures'
import { Swipe } from '../components/Swipe'
import { Timeline } from '../components/Timeline'
import { Facts, Failed, Loading, Mark, Note, PriorityTag } from '../components/ui'
import { useApi, useEvidence, useLeads } from '../lib/api'
import { MODEL, clock, coord, day, dist, mw, pct, picture, placeName, plural, rankRule, ratio, sceneDate, sensor, townLine, utc } from '../lib/format'
import { backTarget, neighbours, session } from '../lib/state'
import type { CaseFile, Item } from '../lib/types'

const MapView = lazy(() => import('../components/MapView'))
const GAS = ['s5p_no2', 's5p_so2', 's5p_co', 's5p_ch4']
const SUP: Record<string, string> = { '-': '⁻', '+': '', ...Object.fromEntries([...'⁰¹²³⁴⁵⁶⁷⁸⁹'].map((c, i) => [i, c])) }
const sci = (v: number, u?: string) => { if (u === 'ppb') return v.toFixed(0); const [m, e] = v.toExponential(1).split('e'); return `${m.replace('-', '−')} × 10${[...e].map((c) => SUP[c]).join('')}` }

interface CamsData { product: string; initialized_utc: string; bbox: number[]; grid: number[]; lead_hours: number[]; valid_utc: string[]; note: string; variables: Record<string, { label: string; units: string; mean: number[]; min: number[]; max: number[] }> }

const TABS = [['overview', 'Overview'], ['history', 'History and forecast'], ['evidence', 'Evidence']] as const
type Tab = (typeof TABS)[number][0]
/** Sections of the earlier single-page layout, so saved links still open the right tab. */
const OLD: Record<string, Tab> = { history: 'history', forecast: 'history', evidence: 'evidence', imagery: 'overview', sources: 'evidence' }

export default function Location() {
  const { id } = useParams()
  const { data: c, error, retry } = useApi<CaseFile>(`/api/cases/${encodeURIComponent(id!)}`)
  if (error) return <main id="main" className="page">{error.status === 404 ? <div className="state"><h1>No detection in the current dataset</h1><p>This link refers to a location from an earlier dataset. The absence of a detection means that thermal activity is unknown, not zero.</p><Link className="btn" to="/map">Open Explore</Link></div> : <Failed error={error} retry={retry} what="This location" />}</main>
  if (!c) return <main id="main" className="page"><Loading what="location" /></main>
  return <Body key={c.snapshot_id + c.case_id} c={c} />
}

function Body({ c }: { c: CaseFile }) {
  const [params, setParams] = useSearchParams(), { hash } = useLocation(), cmp = params.get('cmp'), { data: queue } = useLeads()
  const tab: Tab = TABS.find(([k]) => k === params.get('tab'))?.[0] ?? OLD[hash.slice(1)] ?? 'overview'
  const seen = useRef(new Set<Tab>()), bar = useRef<HTMLDivElement>(null), top = useRef<HTMLElement>(null), [away, setAway] = useState(false)
  seen.current.add(tab)
  const has = c.context.status === 'available' && !!c.context.layers, ev = useEvidence(has ? null : c.case_id), back = backTarget(c.case_id)
  const order = queue ? neighbours(queue.leads, c.case_id) : null
  useApi(order?.next ? `/api/cases/${order.next}` : null); useApi(order?.prev ? `/api/cases/${order.prev}` : null) // ready before they are asked for
  // The case name joins the tab bar once the header has scrolled away.
  useEffect(() => { const o = new IntersectionObserver(([e]) => setAway(!e.isIntersecting), { rootMargin: '-90px 0px 0px 0px' }); o.observe(top.current!); return () => o.disconnect() }, [])
  // Stepping through cases replaces this page, so keyboard focus is put back on the control that was used.
  useEffect(() => { const s = session.get('hp:step'); if (s && order) { session.set('hp:step', ''); top.current?.querySelector<HTMLElement>(`[data-step="${s}"]`)?.focus({ preventScroll: true }) } }, [!!order]) // eslint-disable-line
  const patch = (k: string, v: string | null, replace: boolean) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set(k, v); else n.delete(k); return n }, { replace, preventScrollReset: true })
  const go = (t: Tab, replace = false) => { if (t !== tab) patch('tab', t === 'overview' ? null : t, replace); const b = bar.current!; if (b.getBoundingClientRect().top < b.offsetHeight + 20 && away) window.scrollTo(0, top.current!.offsetTop + top.current!.offsetHeight - parseFloat(getComputedStyle(b).top)) }
  const compare = (id: string | null) => patch('cmp', id, true)
  const keys = (e: KeyboardEvent) => { const i = TABS.findIndex(([k]) => k === tab), j = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? TABS.length - 1 : null; if (j == null) return; e.preventDefault(); const [k] = TABS[(j + TABS.length) % TABS.length]; go(k, true); document.getElementById(`tab-${k}`)?.focus() }
  const keep = tab === 'overview' ? '' : `?tab=${tab}`
  const step = (k: 'prev' | 'next', label: string) => { const id = order?.[k]; return id ? <Link to={`/cases/${id}${keep}`} data-step={k} onClick={() => session.set('hp:step', k)}>{label}<span className="vh"> location</span></Link> : <span aria-disabled="true">{label}</span> }
  const panel = (k: Tab, body: () => ReactNode) => seen.current.has(k) && <div role="tabpanel" id={`panel-${k}`} aria-labelledby={`tab-${k}`} hidden={tab !== k} className={`panel panel-${k}`}>{body()}</div>
  return (
    <main id="main" className="page place">
      <header className="case-head" ref={top}>
        <div className="case-nav"><Link to={back.to} className="back">{back.label}</Link>
          <nav aria-label="Locations in this list">{step('prev', 'Previous')}{order && <span className="case-at">{order.at} of {order.of}{order.filtered && ' filtered'}</span>}{step('next', 'Next')}</nav></div>
        <div className="case-title"><h1>{placeName(c)}</h1><PriorityTag p={c.priority} /><a className="btn" href={`/api/cases/${c.case_id}/report.pdf`} download data-fk="download">Download report</a></div>
        <p className="case-meta"><span className="mono">{coord(c.latitude, c.longitude)}</span>{townLine(c) && <span>{townLine(c)}</span>}<span>Country <b>{c.in_country ?? 'Not available'}</b></span><span>Monitored area <b>{c.region_label}</b></span><span>Heat detected <b>{day(c.observation_date)}</b></span><span>Priority position <b>{c.queue_rank}</b>{queue && ` of ${queue.leads.length}`}</span></p>
      </header>
      <div className="tabbar" ref={bar}>
        <div role="tablist" aria-label="Investigation" onKeyDown={keys}>{TABS.map(([k, l]) => <button key={k} role="tab" id={`tab-${k}`} aria-selected={tab === k} aria-controls={`panel-${k}`} tabIndex={tab === k ? 0 : -1} onClick={() => go(k)}>{l}</button>)}</div>
        <p className={away ? 'tab-case on' : 'tab-case'} aria-hidden="true"><Mark p={c.priority} />{placeName(c)}, {coord(c.latitude, c.longitude, 2)}</p>
      </div>
      {panel('overview', () => <Overview c={c} has={has} ev={ev} go={go} />)}
      {panel('history', () => <History c={c} onCompare={() => compare('next')} />)}
      {panel('evidence', () => <Evidence c={c} />)}
      {cmp && <CompareDrawer a={c} other={cmp} on={compare} />}
    </main>
  )
}

/* One screen: what stands out, how it compares, what it looks like, both sides of the case and the next step. */
function Overview({ c, has, ev, go }: { c: CaseFile; has: boolean; ev: ReturnType<typeof useEvidence>; go: (t: Tab) => void }) {
  const b = c.brief, m = b.model, r = ratio(c.latest_observed_mw, c.prior_7_observed_median_mw)
  const list = (xs: string[], none: string) => <ul>{(xs.length ? xs : [none]).map((t) => <li key={t}>{t}</li>)}</ul>
  return (
    <div className="ov">
      <section className="ov-say" aria-label="Why this location stands out">
        <h2>{b.headline}</h2>
        <p>{b.because}</p>
        <dl className="metrics m3">
          <div><dt>Compared with usual</dt><dd>{r ? <b className={r >= 2 ? 'hot' : ''}>{r.toFixed(1)}×</b> : <b className="na">Not available</b>}<small>{mw(c.latest_observed_mw)} on {day(c.observation_date, false)}{c.prior_7_observed_median_mw != null && r && `, usually ${mw(c.prior_7_observed_median_mw)}`}</small></dd></div>
          <div><dt>Days detected</dt><dd><b>{c.recent_distinct_observed_days}</b> of 30<small>Other days are unknown, not zero</small></dd></div>
          <div><dt>Model rank</dt><dd>{m.rank ? <><b className="fut">{m.rank}</b> of {m.of}</> : <b className="na">Not available</b>}<small>{m.rank ? 'for elevated heat the next day, in this monitored area' : 'Needs five earlier observed days'}</small></dd></div>
        </dl>
        <div className="ov-model"><h3>What the model indicates</h3><p>{m.rank && m.passed && <b>Historical forecast. </b>}{m.text}</p>{m.outcome ? <p><b>Result.</b> {m.outcome} <button className="linkish" onClick={() => go('history')}>See the forecast and result</button></p> : m.rank && m.passed && <p>Result not available. The observations for that date have not been checked.</p>}</div>
      </section>
      <Viewer c={c} has={has} ev={ev} />
      <div className="sides ov-sides">
        <section className="for"><h3>Supports follow-up</h3>{list(b.short.supports, 'No indicator currently supports further investigation.')}</section>
        <section className="against"><h3>Reasons for caution</h3>{list(b.short.cautions, 'No case-specific caution is recorded. The general limitations apply.')}</section>
      </div>
      <div className="nextcheck"><p><b>What to do next</b>{c.next_step}</p><div><button className="btn" onClick={() => go('evidence')}>Inspect the evidence</button><Link className="btn btn-hot" to={`/cases/${c.case_id}/report`} data-fk="report">Read the report</Link></div></div>
    </div>
  )
}

type Mode = 'compare' | 'satellite' | 'map'
/** The same place three ways. The dated image and the detection date are always both shown. */
function Viewer({ c, has, ev }: { c: CaseFile; has: boolean; ev: ReturnType<typeof useEvidence> }) {
  const [mode, setMode] = useState<Mode>(has ? 'compare' : 'map'), img = c.context.layers?.s2_natural, passes = [...new Set(c.latest_pixels.map((p) => clock(p.observed_utc)))].sort()
  // Imagery that arrives while the page is open is shown at once.
  useEffect(() => { if (has) setMode('compare') }, [has])
  const gap = img?.days_before_observation
  return (
    <section className="ov-view" aria-label="The location from above">
      <div className="seg" role="group" aria-label="View">{([['compare', 'Compare'], ['satellite', 'Satellite'], ['map', 'Map']] as const).map(([k, l]) => <button key={k} aria-pressed={mode === k} onClick={() => setMode(k)}>{l}</button>)}</div>
      {mode === 'compare' && has ? <Swipe c={c} /> : mode === 'compare' ? <div className="ov-none"><Pictures c={c} ev={ev} /></div>
        : <div className="ov-map"><Suspense fallback={<Loading what="map" />}><MapView inline bare leads={[]} layers={[]} detail={c} imagery={mode === 'satellite' && has ? 's2_natural' : null} basemap={mode === 'satellite' && !has ? 'satellite' : 'map'} start={{ lat: c.latitude, lng: c.longitude, z: mode === 'satellite' ? 13.4 : 12.2 }} label="Map of this location showing thermal pixels, the 1 km grid cell and nearest records" /></Suspense></div>}
      <p className="ov-dates"><span><b>Image</b> {img ? <>{sceneDate(img)}{img.acquired_utc && `, ${clock(img.acquired_utc)} UTC`}{gap === 0 ? ', same day' : gap ? `, ${plural(gap, 'day')} earlier` : ''}</> : mode === 'satellite' ? '2025 mosaic, background only' : 'Not available'}</span><span><b>Heat detected</b> {day(c.observation_date)}{passes.length > 0 && `, ${passes.join(', ')} UTC`}</span></p>
    </section>
  )
}

function History({ c, onCompare }: { c: CaseFile; onCompare: () => void }) {
  const f = c.forecast, r = ratio(c.latest_observed_mw, c.prior_7_observed_median_mw), m = c.brief.model, when = day(f.target_date, false)
  return <>
    <div className="panel-head"><h2>Every day heat was detected here</h2><button className="btn" onClick={onCompare}>Compare with another location</button></div>
    <Timeline points={c.timeline} end={c.observation_date} forecast={f} outcome={c.outcome} height={290} />
    <div className="two hist">
      <section><h2>Compared with its own history</h2>
        <Facts rows={[['Latest observed day', mw(c.latest_observed_mw)], [`Median of ${Math.min(7, c.prior_observation_days)} earlier observed ${c.prior_observation_days === 1 ? 'day' : 'days'}`, c.prior_7_observed_median_mw == null ? 'Not available' : <>{mw(c.prior_7_observed_median_mw)}{r && <small>the latest day is {r.toFixed(2)}×</small>}</>], ['Highest earlier day', c.historical_max_mw == null ? 'Not available' : mw(c.historical_max_mw)], ['Elevated days in the last 30', c.earlier_escalated_days_30d], ['Earlier observed days on record', c.prior_observation_days]]} /></section>
      <section id="forecast"><h2>{m.passed ? 'Historical forecast' : 'Forecast'} for {when}, if detected again</h2>
        {!m.rank ? <p>{m.text}</p> : <Facts rows={[['Model rank for elevated heat', <span className="fut">{m.rank} of {m.of}</span>], [<>Expected power<small>{c.risk_model_version === 'permian_catboost_v1' ? 'model estimate' : 'its recent median, not a model estimate'}</small></>, <>{mw(f.value_mw)}<small>{pct(f.historical_interval_nominal)} interval {f.interval_low_mw!.toFixed(1)} to {f.interval_high_mw!.toFixed(1)} MW</small></>],
          ['Forecast generated', <>{utc(c.generated_utc)}<small>from observations up to {day(c.observation_date)}</small></>],
          [`Observed on ${when}`, c.outcome ? <>{c.outcome.observed_mw == null ? 'No detection' : mw(c.outcome.observed_mw)}<small>{{ elevated: 'Elevated', not_elevated: 'Not elevated', no_baseline: 'Too little history to score', not_detected: 'Cannot be scored. No detection does not mean no heat' }[c.outcome.result]}{c.outcome.first_observed_utc && `, first detected at ${clock(c.outcome.first_observed_utc)} UTC`}</small></> : m.passed ? 'Not available' : 'Not yet known']]} />}</section>
    </div>
    <details className="method-detail"><summary>Model details</summary>
      <Facts rows={[['Ranking model', MODEL[c.risk_model_version] ?? c.risk_model_version], ['Power estimate', f.value_mw == null ? 'Not available' : f.model], ['Interval reliability', f.pilot_holdout_empirical_coverage != null ? `Contained the observed value ${pct(f.pilot_holdout_empirical_coverage, 1)} of the time in held-out Permian data` : 'Not measured for this region'], ['Definition of elevated', 'At least twice the median of the previous seven observed days, and at least 1 MW higher'], ['When the forecast was generated', f.value_mw == null ? 'Not available' : c.forecast_timing], ...(c.outcome ? [['Outcome retrieved', `${utc(c.outcome.retrieved_utc)}, near-real-time data that may be revised`] as [string, string]] : []), ['Effect on priority', rankRule(c)]]} />
      <p>The app shows a rank instead of a percentage because the stated probabilities were not equally reliable in every test region. <Link to="/how-it-works#evidence">How the model was tested</Link></p></details>
  </>
}

type Status = 'Available' | 'Partial' | 'Not stored' | 'Unavailable' | 'None'
const Group = ({ title, status, finding, open, id, children }: { title: string; status?: Status; finding: ReactNode; open?: boolean; id?: string; children: ReactNode }) => (
  <details className="group" open={open} id={id}><summary><h2>{title}</h2>{status && <span className={`pill pill-${status.toLowerCase().replace(' ', '-')}`}>{status}</span>}<span className="group-f">{finding}</span></summary><div className="group-b">{children}</div></details>
)

function Evidence({ c }: { c: CaseFile }) {
  const L = c.context.layers, b = c.brief, img = L?.s2_natural, chk = c.context.swir_check, cat = c.any_historical_catalog, vol = c.latest_catalog.estimated_flared_volume_million_m3, near = chk?.clusters_near_cell[0], gases = L ? GAS.filter((k) => L[k]) : [], usable = gases.filter((k) => (L![k].valid_fraction ?? 0) >= 0.5).length
  const [gas, setGas] = useState<string | null>(null)
  const column = (cls: string, title: string, xs: Item[], none: string) => <section className={cls}><h2>{title}</h2>{xs.length ? <ul>{xs.map((x) => <li key={x.text}>{x.text}<small>{x.source}</small></li>)}</ul> : <p>{none}</p>}</section>
  return <>
    <div className="ledger">
      {column('l-for', 'Supports follow-up', b.supports, 'No indicator currently supports further investigation.')}
      {column('l-against', 'Reasons for caution', b.cautions, 'No case-specific caution is recorded.')}
      {column('l-unknown', 'Not known', b.unknown, '')}
    </div>
    <h2 className="ledger-h">Source records</h2>
    <Group title="Thermal observations" status="Available" finding={`${plural(c.today_pixel_count, 'pixel')} in about ${plural(c.today_approx_pass_count, 'satellite pass', 'satellite passes')} on ${day(c.observation_date)}`}>
      <p>Fire radiative power (FRP) from the NASA FIRMS VIIRS 375 m active fire product. It measures heat. It is not a gas volume or an emission rate.{c.today_approx_pass_count > 1 && ' Passes on the same day are related observations, not independent confirmations.'}</p>
      <div className="tablewrap"><table><thead><tr><th>UTC</th><th>Satellite</th><th>FRP</th><th>Confidence</th><th>Position</th></tr></thead><tbody>{[...c.latest_pixels].sort((a, z) => a.observed_utc.localeCompare(z.observed_utc)).map((p, i) => <tr key={i}><td>{clock(p.observed_utc)}</td><td>{p.satellite}</td><td>{mw(p.frp_mw)}</td><td>{p.confidence}</td><td>{coord(p.latitude, p.longitude, 5)}</td></tr>)}</tbody></table></div>
    </Group>
    <Group id="imagery" title="Satellite image" status={img ? 'Available' : 'Not stored'} finding={img ? `Sentinel-2, ${sceneDate(img)}. ${near ? `Bright area ${near.distance_to_nearest_latest_pixel_m} m from a thermal pixel` : 'No bright area near the location'}` : 'No dated image is stored for this location'}>
      {img ? <><Facts rows={[['Acquired', img.acquired_utc ? utc(img.acquired_utc) : `${sceneDate(img)}, exact date not recorded`], ['Detection date', day(c.observation_date)], ['Cloud, shadow or snow', pct(img.cloud_fraction, 1)], ['Valid pixels', pct(img.valid_fraction)], ['Resolution', '10 to 20 m, about 7 km across'], ['Retrieved', utc(img.retrieved_utc)]]} />
        {chk && <Note>{near ? 'Hot surfaces and some reflective materials can both appear bright in shortwave infrared. ' : ''}{chk.meaning} {chk.rule}</Note>}</> : <p>The Compare view on the Overview tab shows whether an image can be retrieved. The Satellite view there is a 2025 mosaic and is not evidence for this date.</p>}
    </Group>
    <Group title="Flare catalogue and field records" status="Available" finding={`Nearest catalogued flare ${dist(cat.distance_m)}, nearest field centroid ${c.nearest_field.distance_km.toFixed(1)} km`}>
      <Facts rows={[[<>Nearest catalogued flare, {cat.year}<small>World Bank catalogue, 2012 to 2025, searched worldwide. Measured from the closest thermal pixel of the last 30 days</small></>, <>{dist(cat.distance_m)}{c.geometry?.any_historical_catalog && c.geometry.any_historical_catalog.endpoint_pixel == null && <small>The closest pixel was recorded on {utc(cat.pixel_observed_utc)}, so no connecting line is drawn.</small>}</>],
        [<>Nearest oil or gas field centroid<small>Global Energy Monitor. Measured from the cell centre, {c.nearest_field.location_accuracy} location</small></>, <>{c.nearest_field.distance_km.toFixed(2)} km<small>{c.nearest_field.name}</small></>],
        ...(vol != null ? [[<>Estimated gas volume flared at the nearest {c.latest_catalog.year} record<small>annual estimate, not current activity or emissions</small></>, `${vol.toFixed(1)} million m³`] as [ReactNode, ReactNode]] : [])]} />
      <Note>A nearby record does not identify the source, and a missing record is not evidence of an unregistered facility.</Note>
    </Group>
    <Group title="Atmospheric background" status={!gases.length ? 'None' : usable === gases.length ? 'Available' : usable ? 'Partial' : 'Unavailable'} finding={gases.length ? `${usable} of ${gases.length} gases with sufficient data. Regional background, not this site` : 'Retrieved together with dated imagery'}>
      <p>Sentinel-5P measures gas columns over several kilometres. The values are regional background and cannot be attributed to this site or any facility.</p>
      {gases.length > 0 && <><div className="gasrow">{gases.map((k) => { const q = L![k]; return (
        <button key={k} className={gas === k ? 'gas on' : 'gas'} onClick={() => setGas(gas === k ? null : k)} aria-pressed={gas === k}>
          <span className="gasimg">{q.stats ? <img src={picture(c, k)} alt="" loading="lazy" /> : null}</span>
          <b>{q.label}</b><span>{q.description}</span><span>{pct(q.valid_fraction)} of the area with valid data</span>
          {q.stats && <span className="mono">{sci(q.stats.legend[0], q.units)} to {sci(q.stats.legend[2], q.units)} {q.units}</span>}
        </button>) })}</div>
        {gas && <div className="gasmap"><Suspense fallback={<Loading what="map" />}><MapView key={gas} inline leads={[]} layers={[]} detail={c} imagery={gas} fly={{ lat: 0, lon: 0, bbox: L![gas].bounds, key: gas }} label={`Map of ${L![gas].label} around this location`} /></Suspense></div>}
        <Note>Select a gas to view it on a map. Observed {day(L!.s5p_no2.window[0])}, retrieved {utc(L!.s5p_no2.retrieved_utc)}. Striped areas are missing data, not zero. Negative values reflect retrieval noise around zero.</Note></>}
      {c.region === 'permian' && <Cams />}
    </Group>
    <Group id="sources" title="Sources and limitations" finding="Datasets, retrieval times and what the evidence cannot show">
      <ul className="plain">{c.limits.map((l) => <li key={l}>{l}</li>)}</ul>
      <Facts rows={[['Thermal observations', [...new Set(c.latest_pixels.map((p) => p.source))].join('; ')], ['Sensors', sensor(c.source_family)], ...(c.retrieved_utc ? [['Observations retrieved', utc(c.retrieved_utc)] as [string, string]] : []), ['Evidence generated', utc(c.generated_utc)], ['Dataset and cell', `${c.snapshot_id}, ${c.cell_id}`]]} />
    </Group>
  </>
}

function Cams() {
  const { data: d } = useApi<CamsData>('/api/cams')
  if (!d) return null
  return (
    <details><summary>Atmospheric forecast for the wider Permian area</summary>
      <p>{d.product}, issued {utc(d.initialized_utc)}, averaged over a {d.grid[0]} × {d.grid[1]} grid. This is regional background from a separate atmospheric model. It is not an observation, is not used in the ranking and cannot be attributed to a site.</p>
      <div className="tablewrap"><table><thead><tr><th>Quantity</th>{d.lead_hours.map((h, i) => <th key={h}>+{h} h<small>{day(d.valid_utc[i], false)}</small></th>)}</tr></thead><tbody>{Object.entries(d.variables).map(([k, v]) => <tr key={k}><th scope="row">{v.label}<small>{v.units}</small></th>{v.mean.map((m, i) => <td key={i}>{k === 'wind' ? m.toFixed(1) : m.toExponential(2)}</td>)}</tr>)}</tbody></table></div>
    </details>
  )
}
