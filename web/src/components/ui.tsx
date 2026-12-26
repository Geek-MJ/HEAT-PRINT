import type { ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { PRIORITY } from '../lib/format'
import { sharedSearch } from '../lib/state'
import type { ApiError } from '../lib/api'
import type { Priority } from '../lib/types'

/** Thermal activity is always vermilion. Shape and size carry the priority, so colour is never the only cue. */
export function Mark({ p, size = 16 }: { p: Priority; size?: number }) {
  return (
    <svg className="mark" width={size} height={size} viewBox="0 0 16 16" aria-hidden="true">
      {p === 'review_first' && <rect x="1.8" y="1.8" width="12.4" height="12.4" fill="#F4512C" stroke="#14151B" strokeWidth="1.6" />}
      {p === 'watch' && <path d="M8 1 15 8 8 15 1 8Z" fill="#F4512C" stroke="#14151B" strokeWidth="1.5" />}
      {p === 'routine_observed' && <circle cx="8" cy="8" r="4.8" fill="#F4512C" stroke="#14151B" strokeWidth="1.4" />}
      {p === 'insufficient_history' && <circle cx="8" cy="8" r="4.8" fill="#fff" stroke="#F4512C" strokeWidth="2.6" />}
    </svg>
  )
}
export const PriorityTag = ({ p }: { p: Priority }) => <span className={`ptag ptag-${p}`}><Mark p={p} />{PRIORITY[p].label}</span>

export function Masthead() {
  const { search, pathname } = useLocation()
  const q = sharedSearch(search)
  return (
    <header className={`masthead${pathname === '/' ? ' masthead-story' : ''}`}>
      <a className="skip" href="#main">Skip to content</a>
      <Link to="/" className="wordmark" aria-hidden="true" tabIndex={-1}>HEATPRINT</Link>
      <nav aria-label="Main">
        <NavLink to="/" end>Home</NavLink>
        <NavLink to={`/map${q}`} className={() => (/^\/(map|cases)/.test(pathname) ? 'active' : '')}>Explore</NavLink>
        <NavLink to="/how-it-works">How it works</NavLink>
      </nav>
    </header>
  )
}

export const Loading = ({ what }: { what: string }) => <div className="state" role="status"><span className="state-bar" aria-hidden="true" /><p>Loading {what}</p></div>
export const Failed = ({ error, retry, what }: { error: ApiError; retry?: () => void; what: string }) => (
  <div className="state state-error" role="alert"><h2>{what} could not be loaded</h2><p>{error.message}</p>{retry && <button className="btn" onClick={retry}>Retry</button>}</div>
)
export const Facts = ({ rows }: { rows: [ReactNode, ReactNode][] }) => <dl className="facts">{rows.map(([k, v], i) => <div key={i}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
export const Note = ({ children }: { children: ReactNode }) => <p className="note">{children}</p>
