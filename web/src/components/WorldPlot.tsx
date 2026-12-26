import { useMemo } from 'react'
import { useApi } from '../lib/api'
import type { Lead } from '../lib/types'

const W = 1400, H = 620, TOP = 74, BOT = -56
const X = (lon: number) => ((lon + 180) / 360) * W, Y = (lat: number) => ((TOP - lat) / (TOP - BOT)) * H

/** Plain equirectangular plot of observed positions. Works without WebGL or tiles. */
export function WorldPlot({ leads, selected, onSelect, marks = [], label }: { label?: string; leads: Lead[]; selected?: string | null; onSelect?: (id: string) => void; marks?: string[] }) {
  const { data } = useApi<GeoJSON.FeatureCollection<GeoJSON.Polygon | GeoJSON.MultiPolygon>>('/basemap/land.json')
  const land = useMemo(() => {
    let d = ''
    for (const f of data?.features ?? []) for (const poly of f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates) {
      let px = 1e9, py = 1e9, s = '', n = 0
      for (const [lon, lat] of poly[0]) { const x = Math.round(X(lon)), y = Math.round(Y(lat)); if (Math.abs(x - px) + Math.abs(y - py) < 2) continue; s += `${n++ ? 'L' : 'M'}${x} ${y}`; px = x; py = y }
      if (n > 2) d += s + 'Z'
    }
    return d
  }, [data])
  const order = [...leads].sort((a, b) => b.queue_rank - a.queue_rank)
  return (
    <svg className="worldplot" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label ?? `World map of ${leads.length} observed grid cells`}>
      {[-120, -60, 0, 60, 120].map((v) => <line key={v} x1={X(v)} x2={X(v)} y1={0} y2={H} className="grat" />)}
      {[-30, 0, 30, 60].map((v) => <line key={v} x1={0} x2={W} y1={Y(v)} y2={Y(v)} className="grat" />)}
      <path d={land} className="wp-land" />
      {order.map((l) => { const x = X(l.longitude), y = Y(l.latitude), first = l.priority === 'review_first', hit = onSelect && (() => onSelect(l.case_id)); return first ? <rect key={l.case_id} className="wp-hit" x={x - 7} y={y - 7} width="14" height="14" onClick={hit} /> : <circle key={l.case_id} className="wp-hit" cx={x} cy={y} r="6.4" onClick={hit} /> })}
      {order.filter((l) => marks.includes(l.case_id) || l.case_id === selected).map((l) => { const x = X(l.longitude), y = Y(l.latitude), r = 20, k = 8; return <path key={'m' + l.case_id} className="wp-mark" d={[[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => `M${x + a * r} ${y + b * (r - k)}V${y + b * r}H${x + a * (r - k)}`).join('')} /> })}
    </svg>
  )
}
