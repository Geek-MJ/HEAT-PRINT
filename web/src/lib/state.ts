import { useRef, useCallback, useEffect, useMemo, useSyncExternalStore } from 'react'
import { useLocation, useNavigationType, useSearchParams } from 'react-router-dom'
import { PRIORITY } from './format'
import type { Lead, Priority } from './types'

const SHARED = ['region', 'sensor', 'priority', 'case']

type Filters = { region: string; sensor: string; priority: Priority[] }
const filters = (q: URLSearchParams): Filters => ({ region: q.get('region') ?? '', sensor: q.get('sensor') ?? '', priority: (q.get('priority')?.split(',').filter((k) => k in PRIORITY) ?? []) as Priority[] })
const filtered = (leads: Lead[], f: Filters) => leads.filter((l) => (!f.region || l.region === f.region) && (!f.sensor || l.source_family === f.sensor) && (!f.priority.length || f.priority.includes(l.priority))).sort((a, b) => a.queue_rank - b.queue_rank)

/** Filters, selection and map position live in the URL, so every view can be linked and shared between pages. */
export function useWorkspace() {
  const [params, setParams] = useSearchParams()
  // Updates made before the router commits build on each other instead of on a stale URL.
  const live = useRef(params)
  useEffect(() => { live.current = params }, [params])
  const set = useCallback((patch: Record<string, string | null>, push = false) => {
    const next = new URLSearchParams(live.current)
    for (const [k, v] of Object.entries(patch)) if (v == null || v === '') next.delete(k); else next.set(k, v)
    live.current = next
    setParams(next, { replace: !push, preventScrollReset: true })
  }, [setParams])
  const f = useMemo(() => ({ ...filters(params), selected: params.get('case') }), [params])
  const apply = useCallback((leads: Lead[]) => filtered(leads, f), [f])
  const active = !!(f.region || f.sensor || f.priority.length)
  const clear = () => set({ region: null, sensor: null, priority: null, all: null })
  const togglePriority = (p: Priority) => set({ priority: (f.priority.includes(p) ? f.priority.filter((x) => x !== p) : [...f.priority, p]).join(',') || null })
  return { params, f, set, apply, active, clear, togglePriority }
}

const store = {
  get: (k: string) => { try { return sessionStorage.getItem(k) } catch { return null } },
  set: (k: string, v: string) => { try { sessionStorage.setItem(k, v) } catch { /* private mode: state simply does not persist */ } },
}
export const session = store

/** Remember the last Explore view so a location page can return to exactly that place. */
export function useRememberWorkspace() {
  const { pathname, search } = useLocation()
  useEffect(() => { if (pathname === '/map') { store.set('hp:back', pathname + search); store.set('hp:search', search) } }, [pathname, search])
}
export function sharedSearch(current: string) {
  const src = new URLSearchParams(current || store.get('hp:search') || ''), out = new URLSearchParams()
  for (const k of SHARED) { const v = src.get(k); if (v) out.set(k, v) }
  const s = out.toString()
  return s ? `?${s}` : ''
}
/** The view this case was opened from, with this case selected in it. */
export function backTarget(id: string) {
  const [path, search] = (store.get('hp:back') ?? '/map').split('?'), q = new URLSearchParams(search)
  if (q.get('case') !== id) { q.set('case', id); for (const k of ['lat', 'lng', 'z', 'pin', 'area']) q.delete(k) }
  return { to: `${path}?${q}`, label: 'Back to Explore' }
}
/** Neighbours of a case in the order the reader was working in. Outside the current filters, the whole queue is used. */
export function neighbours(leads: Lead[], id: string) {
  const f = filters(new URLSearchParams(store.get('hp:search') ?? '')), some = filtered(leads, f), inside = some.some((l) => l.case_id === id), rows = inside ? some : filtered(leads, { region: '', sensor: '', priority: [] }), i = rows.findIndex((l) => l.case_id === id)
  return { at: i + 1, of: rows.length, filtered: inside && rows.length < leads.length, prev: rows[i - 1]?.case_id ?? null, next: i < 0 ? null : rows[i + 1]?.case_id ?? null }
}
export const scrollKey = (l: { pathname: string; key: string }) => (l.pathname === '/' ? '/' : l.key)

/** On Back, put keyboard focus on the control that was used to leave. */
export function useFocusReturn() {
  const loc = useLocation(), kind = useNavigationType()
  useEffect(() => {
    const save = (e: MouseEvent) => { const el = (e.target as Element).closest?.('[data-fk]'); if (el) store.set(`hp:focus:${loc.key}`, el.getAttribute('data-fk')!) }
    document.addEventListener('click', save, true)
    let t = 0, n = 0
    if (kind === 'POP') {
      const fk = store.get(`hp:focus:${loc.key}`)
      const go = () => { const el = fk && document.querySelector<HTMLElement>(`[data-fk="${CSS.escape(fk)}"]`); if (el) el.focus({ preventScroll: true }); else if (fk && n++ < 20) t = window.setTimeout(go, 100) }
      go()
    }
    return () => { document.removeEventListener('click', save, true); clearTimeout(t) }
  }, [loc.key, kind])
}

export function useMedia(q: string) {
  return useSyncExternalStore((cb) => { const m = matchMedia(q); m.addEventListener('change', cb); return () => m.removeEventListener('change', cb) }, () => matchMedia(q).matches, () => false)
}
