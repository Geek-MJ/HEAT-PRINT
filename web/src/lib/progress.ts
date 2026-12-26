import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { clamp } from './geo'

/** Native scroll in, 0..1 progress out. Nothing is hijacked and every transform is reversible. */
export function useProgress(ref: React.RefObject<HTMLElement | null>, on: boolean, cb: (p: number) => void) {
  const fn = useRef(cb); fn.current = cb
  useLayoutEffect(() => {
    if (!on) return
    let raf = 0
    const run = () => { raf = 0; const el = ref.current; if (!el) return; const r = el.getBoundingClientRect(), room = r.height - innerHeight; if (r.bottom < -innerHeight || r.top > innerHeight * 2) return; fn.current(clamp(-r.top / room)) }
    const ask = () => { if (!raf) raf = requestAnimationFrame(run) }
    run(); addEventListener('scroll', ask, { passive: true }); addEventListener('resize', ask)
    return () => { cancelAnimationFrame(raf); removeEventListener('scroll', ask); removeEventListener('resize', ask) }
  }, [on, ref])
}

/** Turns true shortly before the element comes into view, so data and images below the fold wait until they are needed. */
export function useNear(ref: React.RefObject<HTMLElement | null>) {
  const [near, setNear] = useState(false)
  useEffect(() => {
    if (!ref.current) return
    const o = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setNear(true); o.disconnect() } }, { rootMargin: '0px 0px 60% 0px' })
    o.observe(ref.current); return () => o.disconnect()
  }, [ref])
  return near
}
