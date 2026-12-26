import { useId, useMemo, useState } from 'react'
import { day, dayNumber, mw, n2, plural } from '../lib/format'
import { useMedia } from '../lib/state'
import type { Forecast, Outcome, TimelinePoint } from '../lib/types'

interface Props { points: TimelinePoint[]; end: string; forecast?: Forecast | null; outcome?: Outcome | null; height?: number; max?: number; windowDays?: number | 'all'; controls?: boolean; title?: string }
const iso = (n: number) => new Date(n * 864e5).toISOString().slice(0, 10)

/** Actual observed days as points. Days without a recorded detection stay empty and are ticked as unknown, never joined or zeroed. */
export function Timeline({ points, end, forecast, outcome, height = 270, max, windowDays = 30, controls = true, title = 'Observed thermal power' }: Props) {
  const [win, setWin] = useState<number | 'all'>(windowDays), [log, setLog] = useState(false), [hover, setHover] = useState<number | null>(null)
  const id = useId()
  // A narrower drawing on phones keeps the labels at a readable size.
  const small = useMedia('(max-width: 599px)'), W = small ? 440 : 900, H = small ? 250 : height, L = small ? 34 : 52, R = 18, T = 18, B = 40
  const last = dayNumber(end), hasF = forecast?.value_mw != null
  const all = win === 'all', first = all && points.length ? Math.min(dayNumber(points[0].date), last - 29) : last - (all ? 29 : (win as number) - 1)
  const shown = useMemo(() => points.filter((p) => dayNumber(p.date) >= first), [points, first])
  const endX = hasF ? Math.max(dayNumber(forecast!.target_date), last) : last
  const top = (max ?? Math.max(1, ...shown.map((p) => p.observed_median_mw), ...shown.map((p) => p.prior_reference_mw ?? 0), hasF ? forecast!.interval_high_mw ?? 0 : 0, hasF ? outcome?.observed_mw ?? 0 : 0)) * 1.08
  const n = endX - first + 1, cw = (W - L - R) / n
  const x = (d: number) => L + (d - first + 0.5) * cw
  const lo = 0.1, y = (v: number) => (log ? T + (H - T - B) * (1 - Math.log(Math.max(v, lo) / lo) / Math.log(top / lo)) : T + (H - T - B) * (1 - v / top))
  const step = [0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500].find((k) => top / k <= 5) ?? 1000
  const yt = log ? [0.1, 0.3, 1, 3, 10, 30, 100, 300].filter((v) => v <= top) : Array.from({ length: Math.floor(top / step) + 1 }, (_, i) => i * step)
  const seen = new Set(shown.map((p) => dayNumber(p.date))), daily = n <= 62
  const xt = daily ? Array.from({ length: Math.ceil(n / 7) }, (_, i) => last - i * 7).filter((d) => d >= first) : Array.from({ length: 6 }, (_, i) => Math.round(first + ((n - 1) * i) / 5))
  const peak = shown.reduce<TimelinePoint | null>((m, p) => (!m || p.observed_median_mw > m.observed_median_mw ? p : m), null)
  const h = hover != null ? shown[hover] : null
  const summary = shown.length ? `${plural(shown.length, 'observed day')} between ${day(iso(first))} and ${day(end)}. Highest ${mw(peak!.observed_median_mw)} on ${day(peak!.date)}. Latest ${mw(shown[shown.length - 1].observed_median_mw)} on ${day(shown[shown.length - 1].date)}.` : 'No observed days in this window.'
  return (
    <figure className="timeline">
      <figcaption>
        <h3 id={id}>{title}<span className="unit">fire radiative power, MW, daily median</span></h3>
        {controls && <div className="seg-row">
          <div className="seg" role="group" aria-label="Time window">{([30, 'all'] as const).map((k) => <button key={k} aria-pressed={win === k} onClick={() => { setWin(k); setHover(null) }}>{k === 'all' ? `All ${points.length} observed days` : 'Last 30 days'}</button>)}</div>
          <div className="seg" role="group" aria-label="Vertical scale"><button aria-pressed={!log} onClick={() => setLog(false)}>Linear</button><button aria-pressed={log} onClick={() => setLog(true)}>Log</button></div>
        </div>}
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}. ${summary}`} onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => { const b = e.currentTarget.getBoundingClientRect(), d = first + ((e.clientX - b.left) / b.width * W - L) / cw - 0.5; let k = -1, m = 1e9; shown.forEach((p, i) => { const q = Math.abs(dayNumber(p.date) - d); if (q < m) { m = q; k = i } }); setHover(k >= 0 && m * cw < 40 ? k : null) }}>
        {yt.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" /><text x={L - 8} y={y(v) + 4} textAnchor="end" className="axis">{v}</text></g>)}
        {daily && Array.from({ length: last - first + 1 }, (_, i) => first + i).filter((d) => !seen.has(d)).map((d) => <path key={d} d={`M${x(d) - 4} ${H - B + 4}l8 -8`} className="gap" />)}
        <line x1={L} x2={W - R} y1={H - B} y2={H - B} className="base" />
        {xt.map((d) => <text key={d} x={x(d)} y={H - B + 20} textAnchor="middle" className="axis">{day(iso(d), !daily)}</text>)}
        {shown.map((p) => p.prior_reference_mw != null && <line key={'r' + p.date} x1={x(dayNumber(p.date)) - Math.max(cw * 0.45, 3)} x2={x(dayNumber(p.date)) + Math.max(cw * 0.45, 3)} y1={y(p.prior_reference_mw)} y2={y(p.prior_reference_mw)} className="ref" />)}
        {shown.map((p, i) => { const latest = i === shown.length - 1 && p.date === end; return <g key={p.date}>{daily && <line x1={x(dayNumber(p.date))} x2={x(dayNumber(p.date))} y1={H - B} y2={y(p.observed_median_mw)} className="stem" />}<circle cx={x(dayNumber(p.date))} cy={y(p.observed_median_mw)} r={latest ? 7 : daily ? 5 : 3.6} className={latest ? 'dot dot-latest' : 'dot'} /></g> })}
        {hasF && (() => { const fx = x(dayNumber(forecast!.target_date)), a = y(forecast!.interval_high_mw!), b = y(forecast!.interval_low_mw!); return <g className="fc"><line x1={fx} x2={fx} y1={a} y2={b} /><line x1={fx - 6} x2={fx + 6} y1={a} y2={a} /><line x1={fx - 6} x2={fx + 6} y1={b} y2={b} /><path d={`M${fx} ${y(forecast!.value_mw!) - 8}l7 8l-7 8l-7-8Z`} /></g> })()}
        {hasF && outcome?.observed_mw != null && <circle cx={x(dayNumber(outcome.target_date))} cy={y(outcome.observed_mw)} r="7" className="dot-after" />}
        {h && (() => { const hx = x(dayNumber(h.date)), t = `${day(h.date)}  ${n2(h.observed_median_mw)} MW`, w = 176, bx = Math.min(Math.max(hx - w / 2, L), W - R - w); return <g pointerEvents="none"><line x1={hx} x2={hx} y1={T} y2={H - B} className="cursor" /><rect x={bx} y={T - 14} width={w} height={h.prior_reference_mw != null ? 38 : 22} className="tip" /><text x={bx + 8} y={T + 1} className="tip-t">{t}</text>{h.prior_reference_mw != null && <text x={bx + 8} y={T + 17} className="tip-t">reference {n2(h.prior_reference_mw)} MW</text>}</g> })()}
      </svg>
      <div className="legend">
        <span><i className="k-dot" />Observed day</span><span><i className="k-ref" />Median of 7 earlier observed days</span>{daily && <span><i className="k-gap" />No detection (unknown, not zero)</span>}{hasF && <span><i className="k-fc" />Expected if detected, with interval</span>}{hasF && outcome?.observed_mw != null && <span><i className="k-after" />What was observed on {day(outcome.target_date, false)}</span>}
      </div>
      {controls && <details><summary>View as table</summary><div className="tablewrap"><table><thead><tr><th>Date</th><th>Daily median, MW</th><th>Pixels</th><th>Earlier reference, MW</th></tr></thead><tbody>{[...shown].reverse().map((p) => <tr key={p.date}><td>{day(p.date)}</td><td>{n2(p.observed_median_mw)}</td><td>{p.pixel_count}</td><td>{n2(p.prior_reference_mw)}</td></tr>)}</tbody></table></div></details>}
    </figure>
  )
}

/** Thirty calendar days in one line, for lists. */
export function Strip({ recent, end }: { recent: [string, number][]; end: string }) {
  const last = dayNumber(end), m = Math.max(...recent.map((r) => r[1]), 0.1)
  return (
    <svg className="strip" viewBox="0 0 150 30" role="img" aria-label={`${plural(recent.length, 'observed day')} in the last 30`}>
      <line x1="0" x2="150" y1="28.5" y2="28.5" stroke="#14151B" strokeOpacity=".35" />
      {recent.map(([d, v]) => { const i = 29 - (last - dayNumber(d)), h = 4 + 21 * Math.sqrt(v / m); return <rect key={d} x={i * 5 + 0.8} y={28 - h} width="3.4" height={h} fill={i === 29 ? '#F4512C' : '#14151B'} /> })}
    </svg>
  )
}
