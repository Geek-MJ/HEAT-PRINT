import { useEffect, useMemo, useRef } from 'react'
import { Link } from 'react-router-dom'
import { useApi, useLeads } from '../lib/api'
import { coord, dist, mw, placeName, ratio, why } from '../lib/format'
import type { CaseFile } from '../lib/types'
import { Timeline } from './Timeline'
import { Failed, Loading, PriorityTag } from './ui'

const ROWS: [string, string, (c: CaseFile) => string][] = [
  ['Latest observed median', 'MW', (c) => mw(c.latest_observed_mw)],
  ['Median of 7 earlier observed days', 'MW', (c) => mw(c.prior_7_observed_median_mw)],
  ['Relative increase', 'latest divided by earlier median', (c) => { const r = ratio(c.latest_observed_mw, c.prior_7_observed_median_mw); return r ? `${r.toFixed(2)}×` : 'Not available' }],
  ['Observed days', 'of the last 30 calendar days', (c) => String(c.recent_distinct_observed_days)],
  ['Pixels on the latest day', '', (c) => String(c.today_pixel_count)],
  ['Approximate passes on the latest day', '', (c) => String(c.today_approx_pass_count)],
  ['Highest earlier day', 'full record in this dataset', (c) => mw(c.historical_max_mw)],
  ['Earlier observed days on record', 'records differ in length', (c) => String(c.prior_observation_days)],
  ['Nearest catalogued flare', 'from the closest recent thermal pixel', (c) => dist(c.any_historical_catalog.distance_m)],
  ['Nearest field centroid', 'from the cell centre', (c) => `${c.nearest_field.distance_km.toFixed(2)} km`],
  ['Model rank', 'for elevated heat the next day, within its own region and sensor family', (c) => (c.risk_rank_within_region_sensor == null ? 'none' : `${c.risk_rank_within_region_sensor} of ${c.risk_eligible_count}`)],
]

/** Optional side-by-side view. It opens over a location page and never leaves it. */
export function CompareDrawer({ a, other, on }: { a: CaseFile; other: string; on: (id: string | null) => void }) {
  const box = useRef<HTMLDialogElement>(null), { data } = useLeads(), leads = useMemo(() => (data?.leads ?? []).filter((l) => l.case_id !== a.case_id), [data, a.case_id])
  const id = leads.some((l) => l.case_id === other) ? other : leads.find((l) => l.region === a.region)?.case_id ?? leads[0]?.case_id
  const { data: b, error, retry } = useApi<CaseFile>(id ? `/api/cases/${id}` : null)
  useEffect(() => { const d = box.current!; if (!d.open) d.showModal(); return () => d.close() }, [])
  const max = b ? Math.max(...[a, b].flatMap((c) => c.timeline.slice(-30).map((t) => t.observed_median_mw)), 1) : 1
  return (
    <dialog ref={box} className="cmp" aria-labelledby="cmp-h" onCancel={(e) => { e.preventDefault(); on(null) }} onClick={(e) => { if (e.target === box.current) on(null) }}>
      <div className="cmp-in">
        <header><h2 id="cmp-h">Compare with another location</h2><button className="close" onClick={() => on(null)}>Close</button></header>
        <label className="fieldlabel">Comparison location<select value={id ?? ''} onChange={(e) => on(e.target.value)}>{leads.map((l) => <option key={l.case_id} value={l.case_id}>{l.queue_rank}. {placeName(l)}, {coord(l.latitude, l.longitude, 2)}</option>)}</select></label>
        {error ? <Failed error={error} retry={retry} what="The comparison location" /> : !b ? <Loading what="comparison location" /> : <>
          <div className="cmp-heads">{[a, b].map((c, i) => <section key={c.case_id}><PriorityTag p={c.priority} /><h3>{i ? <Link to={`/cases/${c.case_id}`}>{placeName(c)}</Link> : `${placeName(c)} (this case)`}</h3><p className="mono">{coord(c.latitude, c.longitude, 3)}</p><p>{why(c)}</p><Timeline points={c.timeline} end={c.observation_date} max={max} controls={false} height={300} title="Last 30 days, same scale" /></section>)}</div>
          <table><thead><tr><th>Measure</th><th>Current case</th><th>Comparison</th></tr></thead><tbody>{ROWS.map(([l, h, fn]) => <tr key={l}><th scope="row">{l}{h && <small>{h}</small>}</th><td>{fn(a)}</td><td>{fn(b)}</td></tr>)}</tbody></table>
        </>}
      </div>
    </dialog>
  )
}
