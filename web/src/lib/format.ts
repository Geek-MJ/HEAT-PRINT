import type { CaseFile, ContextLayer, Lead, Priority, Town } from './types'

export const PRIORITY: Record<Priority, { label: string; short: string; color: string; meaning: string }> = {
  review_first: { label: 'Investigate first', short: 'Investigate', color: '#F4512C', meaning: 'Persistent activity with no nearby catalogued flare, or a corroborated increase with a high model rank.' },
  watch: { label: 'Watch', short: 'Watch', color: '#F4512C', meaning: 'An increase, a high model rank or unmatched pixels, without enough evidence for the top priority.' },
  routine_observed: { label: 'Routine', short: 'Routine', color: '#F4512C', meaning: 'Thermal activity was observed and no review condition was met. This is not a safety assessment.' },
  insufficient_history: { label: 'Insufficient history', short: 'No history', color: '#FFFFFF', meaning: 'Fewer than five earlier observed days, so no reliable comparison is possible.' },
}
export const PRIORITIES = Object.keys(PRIORITY) as Priority[]
export const MODEL: Record<string, string> = { regional_v2_noaa: 'Regional V2, NOAA-only variant', regional_v2_aux: 'Regional V2, with recent Suomi NPP', permian_catboost_v1: 'Permian CatBoost V1', global_v1: 'Global ranker V1', unavailable: 'No model score' }

const num = (v: number, d: number) => v.toFixed(d)
export const mw = (v: number | null | undefined) => (v == null ? 'Not available' : `${num(v, 2)} MW`)
export const n2 = (v: number | null | undefined) => (v == null ? 'Not available' : num(v, 2))
export const pct = (v: number | null | undefined, d = 0) => (v == null ? 'Not available' : `${num(v * 100, d)}%`)
export const dist = (m: number | null | undefined) => (m == null ? 'Not available' : m < 1000 ? `${Math.round(m)} m` : `${num(m / 1000, 2)} km`)
export const km = (v: number) => (v < 1 ? `${Math.round(v * 1000)} m` : v < 100 ? `${num(v, 1)} km` : `${Math.round(v).toLocaleString('en')} km`)
export const coord = (lat: number, lon: number, d = 4) => `${Math.abs(lat).toFixed(d)}° ${lat >= 0 ? 'N' : 'S'}, ${Math.abs(lon).toFixed(d)}° ${lon >= 0 ? 'E' : 'W'}`
const M = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export const day = (iso: string, year = true) => { const [y, m, d] = iso.slice(0, 10).split('-').map(Number); return `${d} ${M[m - 1]}${year ? ` ${y}` : ''}` }
export const utc = (iso: string) => `${day(iso)}, ${iso.slice(11, 16)} UTC`
export const clock = (iso: string) => iso.slice(11, 16)
export const dayNumber = (iso: string) => Math.round(Date.parse(iso.slice(0, 10) + 'T00:00:00Z') / 864e5)
export const ratio = (a: number, b: number | null) => (b ? a / b : null)
export const SENSORS: Record<string, string> = { 'NOAA20/21 VIIRS': 'NOAA-20 and NOAA-21', 'Suomi-NPP VIIRS': 'Suomi NPP' }
export const sensor = (s: string) => SENSORS[s] ?? s
/** Address of a cached picture. The snapshot id keeps browsers from mixing two snapshots. */
export const picture = (c: Pick<CaseFile, 'image_base' | 'snapshot_id'>, layer: string) => `${c.image_base}${layer}?v=${c.snapshot_id}`
/** Accepts 31.77, -103.39 and 31.77 N 103.39 W. */
export function parsePoint(q: string): { lat: number; lon: number } | 'outside' | null {
  const m = q.trim().toUpperCase().match(/^(-?\d+(?:\.\d+)?)\s*°?\s*([NS])?\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*°?\s*([EW])?$/)
  if (!m) return null
  const lat = +m[1] * (m[2] === 'S' ? -1 : 1), lon = +m[3] * (m[4] === 'W' ? -1 : 1)
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? { lat, lon } : 'outside'
}
export const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`

/** A name a reader can recognise, written once on the server. A nearby town says nothing about the source. */
export const placeName = (l: { place_name: string }) => l.place_name
export const townLine = (l: { near_place: Town | null }) => (l.near_place ? `${l.near_place.distance_km < 10 ? l.near_place.distance_km.toFixed(1) : Math.round(l.near_place.distance_km)} km from ${l.near_place.name}, ${l.near_place.country}` : null)
/** True once the day a forecast was made for has ended. */
export const isPast = (date: string) => new Date().toISOString().slice(0, 10) > date

type Core = Pick<Lead, 'priority' | 'latest_observed_mw' | 'prior_7_observed_median_mw' | 'recent_distinct_observed_days' | 'today_approx_pass_count' | 'today_pixel_count' | 'strong_persistent_catalog_unmatched' | 'persistent_catalog_unmatched'
  | 'observed_escalation' | 'catalog_status' | 'risk_rank_within_region_sensor' | 'risk_eligible_count' | 'prior_observation_days' | 'historical_max_mw'>

/** One plain sentence, built only from exported fields. */
export function why(c: Core): string {
  const r = ratio(c.latest_observed_mw, c.prior_7_observed_median_mw)
  const top = c.risk_rank_within_region_sensor != null && c.risk_eligible_count >= 10 && c.risk_rank_within_region_sensor <= Math.ceil(c.risk_eligible_count * 0.1)
  if (c.strong_persistent_catalog_unmatched) return `Detected on ${c.recent_distinct_observed_days} of the last 30 days, with no catalogued flare within 1 km.`
  if (c.observed_escalation && r) return `${r.toFixed(1)}× its earlier median${c.priority === 'review_first' ? `, with ${c.today_approx_pass_count > 1 ? 'repeat satellite passes' : 'an earlier elevated day'} and a top 10% model rank` : ', without enough support for the top priority'}.`
  if (c.priority === 'insufficient_history') return `${plural(c.prior_observation_days, 'earlier observed day')} on record. At least five are needed for comparison.`
  if (c.persistent_catalog_unmatched) return `Detected on ${c.recent_distinct_observed_days} of the last 30 days with no catalogued flare within 375 m.`
  if (top) return `Ranked ${c.risk_rank_within_region_sensor} of ${c.risk_eligible_count} in its region for conditional risk, without other support.`
  if (c.catalog_status === 'unmatched_recent_pixels') return `No catalogued flare within 375 m, with few recent observations.`
  return 'No review condition met by the current observation.'
}

/** Why a cell holds its priority: a fixed rule, a corroborated increase supported by the model, or limited evidence. */
export type Basis = 'rule' | 'model' | 'thin' | 'none'
export const basis = (c: Pick<Lead, 'priority' | 'strong_persistent_catalog_unmatched'>): Basis => (c.priority === 'review_first' ? (c.strong_persistent_catalog_unmatched ? 'rule' : 'model') : c.priority === 'routine_observed' ? 'none' : 'thin')

/** When an image was acquired. Older stored scenes only know the days that were searched. */
export const sceneDate = (l: ContextLayer) => (l.acquired_utc ? day(l.acquired_utc) : l.window[0] === l.window[1] ? day(l.window[0]) : `between ${day(l.window[0], false)} and ${day(l.window[1])}`)

/** The main limitation of the evidence, or null. */
export function weak(c: Core & { catalog_distance_m?: number | null }): string | null {
  if (c.priority === 'insufficient_history') return 'No historical baseline'
  if (c.today_pixel_count === 1) return 'Single pixel, single pass'
  if (c.catalog_status === 'near_catalog') return c.catalog_distance_m != null ? `Catalogued flare ${dist(c.catalog_distance_m)} away` : 'Catalogued flare nearby'
  if (c.historical_max_mw != null && c.latest_observed_mw <= c.historical_max_mw) return `Below the earlier peak of ${mw(c.historical_max_mw)}`
  return null
}

export function rankRule(c: Lead | CaseFile): string {
  if (c.strong_persistent_catalog_unmatched) return 'Rule met: at least 7 observed days in the last 30, with every recent pixel more than 1 km from any flare catalogued between 2012 and 2025. The model score is not used.'
  if (c.priority === 'review_first') return 'Rule met: at least twice the earlier median and 1 MW higher, supported by a further pass or an earlier elevated day, and ranked in the top 10% by the model for this region.'
  if (c.priority === 'watch' && c.observed_escalation) return 'Increase rule met (at least twice the earlier median and 1 MW higher), but not supported by a further pass or an earlier elevated day in the last 30. The case therefore remains at Watch.'
  if (c.priority === 'watch') return 'One indicator present: a model rank in the top 10% for the region, or recent pixels with no catalogued flare within 375 m. Neither is sufficient for Investigate first.'
  if (c.priority === 'insufficient_history') return 'Fewer than 5 earlier observed days, so neither a comparison nor a model score is used.'
  return 'No increase, no high model rank and a catalogued flare within 375 m. Routine is not a safety assessment.'
}
