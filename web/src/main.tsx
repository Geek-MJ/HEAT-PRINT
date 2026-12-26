import { StrictMode, lazy, Suspense, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, isRouteErrorResponse, Link, Navigate, Outlet, RouterProvider, ScrollRestoration, useLocation, useRouteError } from 'react-router-dom'
import '@fontsource/anton/400.css'
import '@fontsource-variable/source-sans-3'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import '@fontsource/ibm-plex-mono/600.css'
import './styles.css'
import './story.css'
import { Loading, Masthead } from './components/ui'
import { scrollKey, useFocusReturn, useRememberWorkspace } from './lib/state'
import Home from './pages/Home'

const Explore = lazy(() => import('./pages/Explore')), Location = lazy(() => import('./pages/Location')), HowItWorks = lazy(() => import('./pages/HowItWorks')), ReportPage = lazy(() => import('./pages/ReportPage'))

const TITLES: [RegExp, string][] = [[/^\/map/, 'Explore'], [/report$/, 'Evidence report'], [/^\/cases/, 'Investigation'], [/^\/how-it-works/, 'How it works']]
/** Links saved before the four-page layout still land on the view that replaced them. */
function Moved({ to }: { to: (q: URLSearchParams) => string }) {
  const { search } = useLocation()
  return <Navigate replace to={to(new URLSearchParams(search))} />
}
const id = encodeURIComponent
function Shell() {
  const { pathname } = useLocation()
  useRememberWorkspace(); useFocusReturn()
  useEffect(() => { const t = TITLES.find(([r]) => r.test(pathname))?.[1]; document.title = t ? `${t} | HEATPRINT` : 'HEATPRINT | Thermal activity investigation' }, [pathname])
  return <><Masthead /><Suspense fallback={<main id="main"><Loading what="page" /></main>}><Outlet /></Suspense><ScrollRestoration getKey={scrollKey} /></>
}
function Lost() {
  const e = useRouteError()
  const missing = !e || (isRouteErrorResponse(e) && e.status === 404)
  return <><Masthead /><main id="main" className="page"><div className="state"><h1>{missing ? 'Page not found' : 'This page could not be displayed'}</h1><p>{missing ? 'The address does not match a HEATPRINT page.' : 'Reload the page to try again.'}</p><Link className="btn" to="/map">Open Explore</Link></div></main></>
}
const router = createBrowserRouter([{ element: <Shell />, errorElement: <Lost />, children: [
  { path: '/', element: <Home /> }, { path: '/map', element: <Explore /> }, { path: '/dashboard', element: <Moved to={(q) => `/map?${q}`} /> }, { path: '/how-it-works', element: <HowItWorks /> }, { path: '/cases/:id', element: <Location /> }, { path: '/cases/:id/report', element: <ReportPage /> },
  { path: '/atlas', element: <Moved to={(q) => `/map?${q}`} /> }, { path: '/method', element: <Moved to={() => '/how-it-works'} /> }, { path: '/replay', element: <Moved to={(q) => `/how-it-works${q.get('date') ? `?date=${id(q.get('date')!)}` : ''}#replay`} /> },
  { path: '/forecasts', element: <Moved to={(q) => (q.get('case') ? `/cases/${id(q.get('case')!)}?tab=history` : '/map')} /> }, { path: '/compare', element: <Moved to={(q) => (q.get('a') ? `/cases/${id(q.get('a')!)}${q.get('b') ? `?cmp=${id(q.get('b')!)}` : ''}` : '/map')} /> },
] }])
createRoot(document.getElementById('root')!).render(<StrictMode><RouterProvider router={router} /></StrictMode>)

// A page transition replaced by a newer one rejects its promise. Nothing failed, so keep it out of the console.
addEventListener('unhandledrejection', (e) => { if (/ViewTransition|Transition was skipped/.test(String(e.reason?.message))) e.preventDefault() })
