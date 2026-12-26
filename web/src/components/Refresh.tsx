import { useRefresh } from '../lib/api'
import { day, utc } from '../lib/format'
import type { Status } from '../lib/types'

/** When the data was observed, when it was retrieved, and whether something newer exists. */
export function Refresh({ s }: { s: Status }) {
  const { state: r, error, start } = useRefresh(), behind = !!r && r.latest_complete_day > s.observation_date, busy = r?.state === 'running'
  const state = s.copy.demo ? 'Archived, not live' : busy ? 'Refreshing' : behind ? 'A newer complete day is available' : r ? 'Latest complete UTC day' : 'Checking'
  return (
    <section className="fresh" aria-label="Data freshness">
      <div><p className="fresh-day">Observed <b>{day(s.observation_date)}</b><span className={behind || s.copy.demo ? 'old' : ''}>{state}</span></p>
        <p role="status">{busy ? <><span className="state-bar" aria-hidden="true" />{r!.stage}. The current data remain in use until the new dataset passes validation.</>
          : error ? <span className="bad">{error}</span>
            : r?.state === 'failed' ? <><b className="bad">The last refresh failed.</b> {r.error} The last valid dataset is shown.</>
              : s.last_reload_error ? <><b className="bad">A newer dataset failed validation.</b> {s.last_reload_error}. The last valid dataset is shown.</>
                : <>{s.retrieval.retrieved_utc ? `Retrieved from NASA FIRMS ${utc(s.retrieval.retrieved_utc)}.` : 'Retrieval time not recorded.'} {r?.blocked ?? (s.retrieval.kind === 'bundled' ? 'Archived records supplied with the project.' : '')}</>}</p></div>
      {r && <button className="btn" disabled={!r.can_start} onClick={() => void start()} title={r.blocked ?? undefined}>{busy ? 'Refreshing' : 'Refresh observations'}</button>}
    </section>
  )
}
