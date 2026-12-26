import { ratio } from './format'
import type { Lead } from './types'

/** Two real locations for the home page, chosen by a fixed rule and never by hand.
 *  odd: the highest-priority location with a stored image whose heat is at least three times its usual level.
 *  usual: the strongest Routine location in the same region that is at or below its usual level, seen on 20 or more days and in several passes. */
export function pair(leads: Lead[]): { odd: Lead; usual: Lead | null } | null {
  const by = [...leads].sort((a, b) => a.queue_rank - b.queue_rank), up = (l: Lead) => ratio(l.latest_observed_mw, l.prior_7_observed_median_mw) ?? 0
  const calm = (o: Lead) => leads.filter((l) => l.region === o.region && l.priority === 'routine_observed' && up(l) > 0 && up(l) <= 1 && l.recent_distinct_observed_days >= 20 && l.today_approx_pass_count > 1 && l.latest_observed_mw > o.latest_observed_mw).sort((a, b) => b.latest_observed_mw - a.latest_observed_mw)[0] ?? null
  const odd = by.filter((l) => l.priority === 'review_first' && l.has_context && up(l) >= 3), first = odd.find((o) => calm(o)) ?? odd[0] ?? by.find((l) => l.has_context) ?? by[0]
  return first ? { odd: first, usual: calm(first) } : null
}
