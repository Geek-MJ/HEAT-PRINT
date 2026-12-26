import type { useEvidence } from '../lib/api'
import { day, sceneDate, utc } from '../lib/format'
import type { CaseFile } from '../lib/types'

/** Dated satellite imagery of one location: stored, being retrieved, unavailable, or failed. Never a substitute image. */
export function Pictures({ c, ev: { state: s, error, start } }: { c: CaseFile; ev: ReturnType<typeof useEvidence> }) {
  const has = c.context.status === 'available', L = c.context.layers?.s2_natural
  if (has && L) return <p className="fine pics">Sentinel-2 image acquired {sceneDate(L)}{L.days_before_observation ? `, ${L.days_before_observation} ${L.days_before_observation === 1 ? 'day' : 'days'} before the thermal observation` : L.days_before_observation === 0 ? ', the same day as the thermal observation' : ''}. Resolution 10 to 20 m, about 7 km across.</p>
  return (
    <div className="pics" role="status">
      {error ? <p className="bad">{error}</p>
        : !s ? <p>Checking imagery availability</p>
          : s.state === 'running' ? <><span className="state-bar" aria-hidden="true" /><p><b>{s.stage ?? 'Starting'}.</b> Images will appear here when retrieval is complete.</p></>
            : s.state === 'unavailable' ? <p><b>No suitable image is available.</b> {s.reason} Checked {utc(s.checked_utc!)}.</p>
              : s.state === 'failed' ? <p><b className="bad">The last request failed.</b> {s.reason}</p>
                : <p><b>No dated imagery is stored for this location.</b> {s.can_start && `The most recent clear Sentinel-2 image up to ${day(c.observation_date, false)} can be requested from Copernicus.`}</p>}
      {s && s.state !== 'running' && s.state !== 'available' && (s.can_start ? <button className="btn" onClick={() => void start()}>{s.state === 'idle' ? 'Retrieve imagery' : 'Try again'}</button> : s.blocked && <p className="fine">{s.blocked}</p>)}
    </div>
  )
}
