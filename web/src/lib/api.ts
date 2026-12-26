import { useCallback, useEffect, useRef, useState } from 'react'
import type { CaseFile, EvidenceState, Lead, RefreshState, Status } from './types'

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

export async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let r: Response
  try { r = await fetch(url, init) } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, 'The HEATPRINT server is not responding. Confirm that it is running, then retry.')
  }
  const body = await r.json().catch(() => null)
  if (!r.ok) throw new ApiError(r.status, typeof body?.detail === 'string' ? body.detail : `The server returned an error (${r.status}).`)
  return body as T
}

const cache = new Map<string, unknown>()
const listeners = new Set<(url: string) => void>()
const tell = (url: string) => listeners.forEach((f) => f(url))
/** Drop a cached response. Mounted readers refetch it. */
export const forget = (url: string) => { cache.delete(url); tell(url) }
/** Change a cached response in place so mounted readers update without a loading state. */
export const patch = <T>(url: string, f: (old: T) => T) => { const old = cache.get(url) as T | undefined; if (old) { cache.set(url, f(old)); tell(url) } }

export function useApi<T>(url: string | null) {
  const [, bump] = useState(0)
  const [error, setError] = useState<{ url: string; error: ApiError } | null>(null)
  const [tick, setTick] = useState(0)
  const data = url ? (cache.get(url) as T | undefined) : undefined
  useEffect(() => {
    if (!url || cache.has(url)) return
    const c = new AbortController()
    request<T>(url, { signal: c.signal }).then(
      (d) => { cache.set(url, d); setError(null); bump((n) => n + 1) },
      (e) => { if (!c.signal.aborted) setError({ url, error: e }) })
    return () => c.abort()
  }, [url, tick])
  useEffect(() => { const f = (u: string) => { if (u === url) setTick((n) => n + 1) }; listeners.add(f); return () => { listeners.delete(f) } }, [url])
  const retry = useCallback(() => { setError(null); setTick((n) => n + 1) }, [])
  const err = error && error.url === url ? error.error : null
  return { data, error: err, loading: !!url && !data && !err, retry }
}

/** Forget everything after the active snapshot changes, then let mounted views load again. */
export const forgetAll = () => { const urls = [...cache.keys()]; cache.clear(); urls.forEach(tell) }

export const useStatus = () => useApi<Status>('/api/status')
export const useLeads = () => useApi<{ snapshot_id: string; leads: Lead[] }>('/api/leads')

/** Dated pictures for one place: what is stored, and a way to ask for them. The open page updates in place when they arrive. */
export function useEvidence(id: string | null) {
  const [state, setState] = useState<EvidenceState | null>(null), [error, setError] = useState<string | null>(null), [n, poll] = useState(0), was = useRef<string | null>(null)
  useEffect(() => {
    if (!id) return
    let on = true, t = 0
    if (was.current && !was.current.startsWith(id + ' ')) { was.current = null; setState(null); setError(null) }
    request<EvidenceState>(`/api/cases/${id}/evidence`).then((s) => {
      if (!on) return
      if (s.state === 'available' && was.current === id + ' running') {
        void request<CaseFile>(`/api/cases/${id}`).then((c) => { patch<CaseFile>(`/api/cases/${id}`, () => c); patch<{ snapshot_id: string; leads: Lead[] }>('/api/leads', (d) => ({ ...d, leads: d.leads.map((l) => (l.case_id === id ? { ...l, has_context: true } : l)) })); if (on) setState(s) }, () => {})
      } else setState(s)
      was.current = `${id} ${s.state}`
      if (s.state === 'running') t = window.setTimeout(() => poll((k) => k + 1), 1500)
    }, (e) => { if (on) setError((e as ApiError).message) })
    return () => { on = false; clearTimeout(t) }
  }, [id, n])
  const start = async () => {
    setError(null)
    try { const s = await request<EvidenceState>(`/api/cases/${id}/evidence`, { method: 'POST', headers: { 'X-HEATPRINT': '1' } }); setState(s); was.current = `${id} running`; window.setTimeout(() => poll((k) => k + 1), 900) } catch (e) { setError((e as ApiError).message) }
  }
  return { state, error, start }
}

/** Follow a refresh while it runs. When a new snapshot becomes active, every view reloads its data. */
export function useRefresh() {
  const [state, setState] = useState<RefreshState | null>(null), [error, setError] = useState<string | null>(null), [n, poll] = useState(0)
  useEffect(() => {
    let on = true, t = 0
    request<RefreshState>('/api/refresh').then((s) => {
      if (!on) return
      setState(s)
      const shown = cache.get('/api/status') as Status | undefined
      if (shown && shown.snapshot_id !== s.active_snapshot) forgetAll()
      if (s.state === 'running') t = window.setTimeout(() => poll((k) => k + 1), 2000)
    }, () => { if (on) t = window.setTimeout(() => poll((k) => k + 1), 15000) })
    return () => { on = false; clearTimeout(t) }
  }, [n])
  const start = async () => {
    setError(null)
    try { setState(await request<RefreshState>('/api/refresh', { method: 'POST', headers: { 'X-HEATPRINT': '1' } })); window.setTimeout(() => poll((k) => k + 1), 1200) } catch (e) { setError((e as ApiError).message) }
  }
  return { state, error, start }
}
