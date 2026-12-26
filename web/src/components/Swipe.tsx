import { useId, useState } from 'react'
import { KM_PER_DEG } from '../lib/geo'
import { day, picture, sceneDate } from '../lib/format'
import type { CaseFile } from '../lib/types'

/** Natural colour and shortwave infrared of one cached scene, split at `cut` percent, with the real detections aligned on top. */
export function SceneSvg({ c, cut: x, close = true, marks = true, fill = false }: { c: CaseFile; cut: number; close?: boolean; marks?: boolean; fill?: boolean }) {
  const id = useId(), L = c.context.layers!, b = L.s2_natural.bounds
  const cos = Math.cos((((b[1] + b[3]) / 2) * Math.PI) / 180), hKm = (b[3] - b[1]) * KM_PER_DEG, wKm = (b[2] - b[0]) * KM_PER_DEG * cos
  const px = (lon: number) => ((lon - b[0]) / (b[2] - b[0])) * wKm, py = (lat: number) => ((b[3] - lat) / (b[3] - b[1])) * hKm
  const pts = c.latest_pixels, ax = pts.length ? px(pts.reduce((s, p) => s + p.longitude, 0) / pts.length) : wKm / 2, ay = pts.length ? py(pts.reduce((s, p) => s + p.latitude, 0) / pts.length) : hKm / 2
  const vw = close ? 2.4 : wKm, vh = close ? 1.8 : wKm * 0.75
  const vx = Math.min(Math.max(ax - vw / 2, 0), wKm - vw), vy = Math.min(Math.max(ay - vh / 2, 0), hKm - vh)
  const u = vw / 100, cat = c.geometry?.any_historical_catalog, cut = vx + (vw * x) / 100
  return (
    <svg viewBox={`${vx} ${vy} ${vw} ${vh}`} preserveAspectRatio={fill ? 'xMidYMid slice' : undefined} role="img" aria-label={`Sentinel-2 image, ${sceneDate(L.s2_natural)}, with ${pts.length} thermal pixels from ${day(c.observation_date)}`}>
      <clipPath id={id}><rect x={cut} y={vy} width={vw} height={vh} /></clipPath>
      <image href={picture(c, 's2_natural')} x="0" y="0" width={wKm} height={hKm} preserveAspectRatio="none" />
      <image href={picture(c, 's2_swir')} x="0" y="0" width={wKm} height={hKm} preserveAspectRatio="none" clipPath={`url(#${id})`} />
      {marks && <g>
        {c.geometry && <polygon points={c.geometry.cell_polygon.map(([lo, la]) => `${px(lo)},${py(la)}`).join(' ')} fill="none" stroke="#fff" strokeWidth={u * 0.35} strokeDasharray={`${u * 1.6} ${u}`} />}
        {cat && cat.endpoint_pixel != null && <line x1={px(pts[cat.endpoint_pixel].longitude)} y1={py(pts[cat.endpoint_pixel].latitude)} x2={px(cat.longitude)} y2={py(cat.latitude)} stroke="#3BE0CF" strokeWidth={u * 0.5} />}
        {pts.map((p, i) => <g key={i}><rect x={px(p.longitude) - 0.1875} y={py(p.latitude) - 0.1875} width=".375" height=".375" fill="none" stroke="#F4512C" strokeWidth={u * 0.45} /><circle cx={px(p.longitude)} cy={py(p.latitude)} r={u * 0.9} fill="#F4512C" stroke="#fff" strokeWidth={u * 0.3} /></g>)}
        {cat && <path d={`M${px(cat.longitude)} ${py(cat.latitude) - u * 2}l${u * 1.9} ${u * 3.3}h${-u * 3.8}Z`} fill="#087B79" stroke="#fff" strokeWidth={u * 0.35} />}
      </g>}
      {x > 0 && x < 100 && <line x1={cut} x2={cut} y1={vy} y2={vy + vh} stroke="#F7F1E5" strokeWidth={u * 0.8} />}
    </svg>
  )
}

/** The same scene under a slider the reader can drag. Both dates stay in view. */
export function Swipe({ c }: { c: CaseFile }) {
  const [x, setX] = useState(50), [marks, setMarks] = useState(true), [close, setClose] = useState(true)
  const L = c.context.layers!, b = L.s2_natural.bounds, wKm = (b[2] - b[0]) * KM_PER_DEG * Math.cos((((b[1] + b[3]) / 2) * Math.PI) / 180)
  return (
    <figure className="swipe">
      <div className="swipe-stage">
        <SceneSvg c={c} cut={x} close={close} marks={marks} fill />
        <span className="swipe-l">Natural colour</span><span className="swipe-r">Shortwave infrared</span>
        <input type="range" min="0" max="100" value={x} onChange={(e) => setX(+e.target.value)} aria-label="Drag to compare natural colour with shortwave infrared" aria-valuetext={`${x}% natural colour`} />
      </div>
      <figcaption>
        <div className="seg-row">
          <div className="seg" role="group" aria-label="Image extent"><button aria-pressed={close} onClick={() => setClose(true)}>Close, 2.4 km</button><button aria-pressed={!close} onClick={() => setClose(false)}>Wide, {wKm.toFixed(1)} km</button></div>
          <label className="check"><input type="checkbox" checked={marks} onChange={(e) => setMarks(e.target.checked)} />Show detections</label>
        </div>
        {marks && <div className="legend"><span><i className="k-dot hot" />Thermal pixel, about 375 m</span><span><i className="k-cell" />1 km grid cell</span>{c.geometry?.any_historical_catalog && <span><i className="k-tri teal" />Catalogued flare</span>}</div>}
      </figcaption>
    </figure>
  )
}
