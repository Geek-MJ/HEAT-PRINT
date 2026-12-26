import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError, request } from '../lib/api'
import { Facts, Failed, Loading } from '../components/ui'
import { clock, coord, day, mw, utc } from '../lib/format'
import type { Item, Report } from '../lib/types'

export default function ReportPage() {
  const { id } = useParams()
  const [r, setR] = useState<Report | null>(null), [error, setError] = useState<ApiError | null>(null), [n, setN] = useState(0)
  useEffect(() => { let on = true; setError(null); request<Report>(`/api/cases/${encodeURIComponent(id!)}/report`).then((d) => on && setR(d), (e) => on && setError(e)); return () => { on = false } }, [id, n])
  // The file name offered when saving as PDF.
  useEffect(() => { if (r) document.title = `HEATPRINT report ${r.case_id} ${r.observation_date}` }, [r])
  if (error) return <main id="main" className="page"><Failed error={error} retry={() => setN(n + 1)} what="The report" /></main>
  if (!r) return <main id="main" className="page"><Loading what="report" /></main>
  const b = r.brief, m = b.model, q = r.imagery_check, items = (xs: Item[], none: string) => (xs.length ? <ul>{xs.map((x) => <li key={x.text}>{x.text}<small>{x.source}</small></li>)}</ul> : <p>{none}</p>)
  return (
    <main id="main" className="page report">
      <div className="row noprint"><Link to={`/cases/${r.case_id}`}>Back to investigation</Link><a className="btn btn-hot" href={`/api/cases/${r.case_id}/report.pdf`} download>Download PDF</a><button className="btn" onClick={() => print()}>Print</button><a className="btn" href={`/api/cases/${r.case_id}/report.md`} download>Download Markdown</a></div>
      <article>
        <header className="rp-head"><p className="rp-brand"><b>HEATPRINT</b> Evidence report</p><h1>{r.title}</h1><p className="rp-id">{coord(r.latitude, r.longitude, 5)}<span>Observed {day(r.observation_date)}</span><span>Case {r.case_id}</span></p></header>
        <section className="rp-sum"><h2>{b.headline}</h2><p>{b.because}</p><p>{r.summary.join(' ')}</p></section>
        <dl className="rp-line">{r.headline.map(([k, v, note]) => <div key={k}><dt>{k}</dt><dd><b>{v}</b>{note}</dd></div>)}</dl>
        <p className="rp-why"><b>{r.priority_label}, position {r.queue_rank} of {r.queue_total}.</b> Priorities are set by fixed rules, not by the model alone.</p>
        <section><h2>What the model indicates</h2><p>{m.rank && m.passed && 'Historical forecast. '}{m.text} {m.outcome ?? (m.rank && m.passed ? 'The result for that date is not available.' : '')}</p></section>
        <div className="sides"><section className="for"><h2>Supports follow-up</h2>{items(b.supports, 'No indicator currently supports further investigation.')}</section><section className="against"><h2>Reasons for caution</h2>{items(b.cautions, 'No case-specific caution is recorded. The general limitations apply.')}</section></div>
        <section className="nextcheck"><p><b>What to do next</b>{r.next_step}</p></section>
        <section><h2>Not known</h2>{items(b.unknown, '')}</section>
        <section><h2>Model limitations</h2><ul>{r.model_limits.map((l) => <li key={l}>{l}</li>)}</ul></section>

        <h2 className="rp-part">Source records</h2>
        <section><h3>Satellite imagery</h3>{r.pictures.length ? <div className="rp-pics">{r.pictures.map((p) => <figure key={p.url}><img src={p.url} alt={`${p.label} satellite image of the location`} /><figcaption><b>{p.label}.</b> {p.caption}</figcaption></figure>)}</div> : <p>Not available. No dated imagery is stored for this location.</p>}
          {q && <>{q.found.length ? q.found.map((x, i) => <p key={i}>A bright shortwave-infrared area lies {x.distance_to_cell_center_m} m from the cell centre{x.distance_to_nearest_latest_pixel_m != null && ` and ${x.distance_to_nearest_latest_pixel_m} m from the nearest thermal pixel`}. Peak B12 reflectance {x.peak_b12_reflectance}.</p>) : <p>No shortwave-infrared area near the cell centre met the criterion.</p>}<p className="fine">{q.rule} {q.meaning}</p></>}</section>
        <section><h3>Location and dates</h3><Facts rows={r.location} /></section>
        <section><h3>Observations</h3><Facts rows={r.observations} /></section>
        {r.pixels.length > 0 && <section className="rp-long"><h3>Thermal pixels on the observation date</h3><div className="tablewrap"><table><thead><tr><th>UTC</th><th>Satellite</th><th>FRP</th><th>Confidence</th><th>Position</th></tr></thead><tbody>{r.pixels.map((p, i) => <tr key={i}><td>{clock(p.observed_utc)}</td><td>{p.satellite}</td><td>{mw(p.frp_mw)}</td><td>{p.confidence}</td><td>{coord(p.latitude, p.longitude, 5)}</td></tr>)}</tbody></table></div></section>}
        <section><h3>Nearby records</h3><Facts rows={r.context} /><p>Proximity to a record does not identify the source.</p></section>
        <section><h3>Conditional forecast</h3>{r.forecast.available ? <><Facts rows={[...r.forecast.rows, ['Power estimate', r.forecast.model], ['Ranking model', r.forecast.model_version]]} /><p>{r.forecast.timing} {r.forecast.condition}</p></> : <p>No forecast is available. The location has fewer than five earlier observed days.</p>}</section>
        <section><h3>General limitations</h3><ul>{r.limits.map((l) => <li key={l}>{l}</li>)}</ul></section>
        <section><h3>Data sources</h3><ul>{r.sources.map((l) => <li key={l}>{l}</li>)}</ul></section>
        <footer className="rp-foot">HEATPRINT · dataset {r.snapshot_id} · generated {utc(r.composed_utc)}</footer>
      </article>
    </main>
  )
}
