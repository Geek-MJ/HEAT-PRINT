import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApiError, request, useApi } from '../lib/api'
import { coord, day, mw } from '../lib/format'
import type { ReplayOutcome, ReplayPrediction } from '../lib/types'
import { Failed, Loading, Note } from './ui'

interface Index { dates: { origin_date: string; target_date: string; eligible: number; mode: string }[]; model: string }

/** Past predictions first. The next day's observations are requested only when the reader asks for them. */
export function Replay() {
  const [params, setParams] = useSearchParams(), { data: idx, error, retry } = useApi<Index>('/api/replay')
  if (error) return <Failed error={error} retry={retry} what="The replay" />
  if (!idx) return <Loading what="replay" />
  const d = idx.dates.find((x) => x.origin_date === params.get('date')) ?? idx.dates[0]
  if (!d) return <p>No archived predictions are stored locally.</p>
  return <>
    <div className="seg" role="group" aria-label="Replay date">{idx.dates.map((x) => <button key={x.origin_date} aria-pressed={x === d} onClick={() => setParams({ date: x.origin_date }, { replace: true, preventScrollReset: true })}>{day(x.origin_date)}</button>)}</div>
    <Day key={d.origin_date} d={d} />
    <Note>{idx.model}. The model was trained on earlier data. These predictions were generated retrospectively and were not issued on the dates shown.</Note>
  </>
}

/** Mounted per date, so changing the date discards any revealed outcome. */
function Day({ d }: { d: Index['dates'][number] }) {
  const { data, error, retry } = useApi<{ predictions: ReplayPrediction[] }>(`/api/replay/${d.origin_date}/predictions`)
  const [out, setOut] = useState<Map<string, ReplayOutcome> | null>(null), [busy, setBusy] = useState(false), [bad, setBad] = useState<string | null>(null)
  if (error) return <Failed error={error} retry={retry} what="Predictions for this date" />
  if (!data) return <Loading what="predictions" />
  const reveal = async () => { setBusy(true); setBad(null); try { const r = await request<{ outcomes: ReplayOutcome[] }>(`/api/replay/${d.origin_date}/outcomes`); setOut(new Map(r.outcomes.map((o) => [o.cell_id, o]))) } catch (e) { setBad((e as ApiError).message) } setBusy(false) }
  const preds = data.predictions, all = out ? [...out.values()] : [], seen = all.filter((o) => o.observed_next_day), hits = seen.filter((o) => o.elevated_observed_activity)
  const k = Math.ceil(preds.length / 10), top = out ? preds.slice(0, k).map((x) => out.get(x.cell_id)!) : []
  return <>
    <div className="tablewrap"><table className="rp"><caption>Highest-ranked {Math.min(8, preds.length)} of {preds.length} Permian grid cells, {day(d.origin_date)}</caption>
      <thead><tr><th>Rank</th><th>Location</th><th>Observed</th><th>Conditional forecast</th><th>{day(d.target_date)}</th></tr></thead>
      <tbody>{preds.slice(0, 8).map((x) => { const o = out?.get(x.cell_id); return <tr key={x.cell_id}><td>{x.rank}</td><th scope="row">{coord(x.latitude, x.longitude, 2)}</th><td>{mw(x.observed_median_mw)}</td><td>{mw(x.forecast_mw)}<small>{x.interval_low_mw.toFixed(2)} to {x.interval_high_mw.toFixed(2)}</small></td><td className={o?.elevated_observed_activity ? 'best' : ''}>{!o ? 'hidden' : o.observed_next_day ? <>{mw(o.actual_observed_mw)}<small>{o.elevated_observed_activity ? 'elevated' : 'not elevated'}</small></> : <>unknown<small>no detection</small></>}</td></tr> })}</tbody></table></div>
    <div aria-live="polite">{!out ? <div className="row"><button className="btn btn-hot" disabled={busy} onClick={() => void reveal()}>{busy ? 'Loading outcomes' : 'Show next-day observations'}</button>{bad && <p className="msg msg-bad" role="alert">{bad}</p>}</div>
      : <p className="rp-sum"><b>{seen.length} of {preds.length} grid cells were detected the next day, and {hits.length} of those showed elevated activity.</b> Among the highest-ranked {k}, {top.filter((o) => o.observed_next_day).length} were detected and {top.filter((o) => o.elevated_observed_activity).length} showed elevated activity. The other {preds.length - seen.length} have unobserved outcomes and are not counted as correct or incorrect. A single day is not sufficient to assess model performance.</p>}</div>
  </>
}
