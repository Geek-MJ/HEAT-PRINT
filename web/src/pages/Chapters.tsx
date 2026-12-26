import { useRef, useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { SceneSvg } from '../components/Swipe'
import { Mark } from '../components/ui'
import { PRIORITY, day, dayNumber, mw, n2, pct, placeName, plural, ratio } from '../lib/format'
import { lerp } from '../lib/geo'
import { useProgress } from '../lib/progress'
import type { CaseFile, Evaluation, Lead, Status } from '../lib/types'

/** The satellite rides one arc over the horizon. */
function fly(W: number, H: number, t: number, sat: HTMLElement | null, scale: number, P: number[][]) {
  const [x, y] = [0, 1].map((i) => ((1 - t) ** 2 * P[0][i] + 2 * t * (1 - t) * P[1][i] + t * t * P[2][i]) * (i ? H : W))
  if (sat) sat.style.transform = `translate3d(${x}px,${y}px,0) translate(-50%,-50%) rotate(${lerp(-8, 10, t)}deg) scale(${scale})`
}

/* 1. The wordmark stands behind the drawn horizon and sinks as the camera moves in. */
export function Hero({ motion, offline, status, id }: { motion: boolean; offline: boolean; status?: Status; id?: string }) {
  const root = useRef<HTMLElement>(null), stage = useRef<HTMLDivElement>(null), sat = useRef<HTMLImageElement>(null)
  useProgress(root, motion, (p) => {
    const el = stage.current; if (!el) return
    el.style.setProperty('--p', p.toFixed(4))
    fly(el.clientWidth, el.clientHeight, lerp(0.79, 0.93, p), sat.current, lerp(1, 0.9, p), [[-0.05, 0.72], [0.5, 0.48], [1.1, 0.7]])
  })
  return (
    <section className="hero" ref={root} aria-label="Introduction">
      <div className="stage" ref={stage}>
        <div className="h-art"><img src="/art/orbit.webp" alt="" fetchPriority="high" /></div>
        <h1 className="h-word"><span>HEATPRINT</span></h1>
        <div className="h-art h-earth"><img src="/art/orbit.webp" alt="" /></div>
        <img ref={sat} className="h-sat" src="/art/satellite.webp" alt="" />
        <div className="h-copy">
          <h2>Thousands of heat signals. Which one deserves a closer look?</h2>
          <p>HEATPRINT compares satellite heat detections with the history of each place, and shows environmental analysts which to investigate first and why.</p>
          <div className="row"><Link className="btn btn-hot" to={id ? `/cases/${id}` : '/map'} data-fk="hero-case">Open an investigation</Link><Link className="h-link" to="/map" data-fk="explore">Explore all locations</Link></div>
          {offline ? <p className="warn">The data service is unavailable. Observations cannot be displayed.</p>
            : <p className="h-data">{status && <>Satellite data from {day(status.observation_date)}: {status.cases} locations with heat, in {status.regions.filter((r) => r.observed_cells).length} of {status.regions.length} monitored areas.</>}</p>}
        </div>
      </div>
    </section>
  )
}

/* 2. Two real places on one day. Scrolling adds what power alone leaves out: first their history, then the priority. */
export function Duel({ motion, odd, usual }: { motion: boolean; odd: Lead; usual: Lead }) {
  const root = useRef<HTMLElement>(null), [step, setStep] = useState(motion ? 0 : 2)
  useProgress(root, motion, (p) => setStep(p < 0.04 ? 0 : p < 0.5 ? 1 : 2))
  const times = (l: Lead) => ratio(l.latest_observed_mw, l.prior_7_observed_median_mw)!
  const side = (l: Lead, k: 'usual' | 'odd', line: string) => (
    <li className={`du du-${k}`}><div className="du-in">
      <header><h3>{placeName(l)}</h3><p><b>{n2(l.latest_observed_mw)}</b> MW</p></header>
      <div className={step > 0 ? 'du-hist on' : 'du-hist'} aria-hidden={step < 1}><Bars l={l} /><p>{line}</p></div>
      <p className={step > 1 ? 'du-out on' : 'du-out'} aria-hidden={step < 2}><Mark p={l.priority} size={22} /><b>{PRIORITY[l.priority].label}</b><span>position {l.queue_rank}</span></p>
    </div></li>
  )
  return (
    <section className="duel" ref={root} aria-labelledby="duel-h">
      <div className="stage">
        <header><h2 id="duel-h">The strongest signal is not always the one to check</h2>
          <p>Gas flaring wastes fuel and pollutes the air. Satellites see the heat, but its strength alone does not show what has changed.</p></header>
        <ol>
          {side(usual, 'usual', `${times(usual).toFixed(1)}× its usual level. Heat like this is normal here.`)}
          {side(odd, 'odd', `${times(odd).toFixed(1)}× its usual level. This is unusual here.`)}
        </ol>
        <p className="duel-foot">Two real locations in one monitored area, the {odd.region_label}, both observed on {day(odd.observation_date)}. The cause of the heat is not known at either. <Link to={`/cases/${odd.case_id}`} data-fk="duel-case">See why the weaker one comes first</Link></p>
      </div>
    </section>
  )
}

/** The observed days of the last 30, with the usual level as a line. */
function Bars({ l }: { l: Lead }) {
  const last = dayNumber(l.observation_date), m = Math.max(...l.recent.map((x) => x[1])), ref = l.prior_7_observed_median_mw
  return (
    <div className="cp-bars" role="img" aria-label={`${plural(l.recent.length, 'observed day')} in the last 30. Latest ${mw(l.latest_observed_mw)}, earlier median ${mw(ref)}.`}>
      {l.recent.map(([d, v]) => { const i = 29 - (last - dayNumber(d)); return <i key={d} className={i === 29 ? 'now' : ''} style={{ left: `${(i / 30) * 100}%`, height: `${(v / m) * 100}%`, '--i': i } as CSSProperties} /> })}
      {ref != null && <><u style={{ bottom: `${(ref / m) * 100}%` }} /><span>Last 30 days. Dashed line: usual level, {n2(ref)} MW</span></>}
    </div>
  )
}

/* 3. How the order is reached, with the measured result of the model and the way in. */
export function Steps({ c, e }: { c: CaseFile | null; e: Evaluation | null }) {
  const r = c && ratio(c.latest_observed_mw, c.prior_7_observed_median_mw), L = c?.context.layers
  return (
    <section className="steps" aria-labelledby="steps-h">
      <h2 id="steps-h">Three steps from a signal to a decision</h2>
      <ol>
        <li className="s-heat"><h3>Detect</h3><p>Statistics compare the latest heat with earlier days at the same place.</p>{r && <p className="st-n"><b>{r.toFixed(1)}×</b>its usual level, {placeName(c).replace(/^Near/, 'near')}</p>}</li>
        <li className="s-fc"><h3>Forecast</h3><p>A trained model ranks where heat is most likely to be elevated the next day.</p>{e && <p className="st-n"><b>{pct(e.ranking.model.rate, 1)}</b>of its top picks were elevated, against {pct(e.cohort.base_rate, 1)} overall, in {e.cohort.regions.length} regions it had never seen</p>}</li>
        <li className="s-inv"><div><h3>Investigate</h3><p>Fixed rules set the priority. Dated images and records show what supports it and what weakens it.</p></div>{c && L?.s2_natural && L.s2_swir && <SceneSvg c={c} cut={50} fill />}</li>
      </ol>
      <div className="row">{c && <Link className="btn btn-hot" to={`/cases/${c.case_id}`} data-fk="steps-case">Open this investigation</Link>}<Link className="btn" to="/map" data-fk="steps-map">Explore all locations</Link><Link to="/how-it-works" data-fk="steps-how">How it was tested</Link></div>
    </section>
  )
}

export function Footer() {
  return (
    <footer className="foot">
      <p className="foot-n">HEATPRINT</p>
      <p><b>Designed and developed by Mahij Gosai &amp; Preeti Gorial.</b><br />ForgeHacks December 2026, AI for Social Good</p>
      <p>Data from NASA FIRMS, Copernicus, the World Bank and Global Energy Monitor. <Link to="/how-it-works#sources">Sources and licences</Link></p>
    </footer>
  )
}
