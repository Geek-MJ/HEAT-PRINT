import { useEffect, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import { type ExpressionSpecification, type GeoJSONSource, type Map as MLMap, type StyleSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { PRIORITY, coord, day, mw, picture, sceneDate } from '../lib/format'
import { squareRing } from '../lib/geo'
import type { CaseFile, Lead, Region } from '../lib/types'
import { WorldPlot } from './WorldPlot'

export type Basemap = 'map' | 'satellite'
export type LayerKey = 'cases' | 'regions' | 'fields' | 'flares' | 'relief'
export interface Fly { lat: number; lon: number; z?: number; bbox?: [number, number, number, number]; key: string; /** Restore this exact view, without leaving room for the panel. */ exact?: boolean }
export type RegistryStats = Record<string, { total: number; error?: boolean }>
export interface MapProps {
  leads: Lead[]; regions?: Region[]; layers: LayerKey[]; label: string; className?: string
  selected?: string | null; onSelect?: (id: string) => void; onRegion?: (id: string) => void; onPin?: (lat: number, lon: number) => void; pin?: { lat: number; lon: number } | null
  start?: { lat: number; lng: number; z: number } | null; onMove?: (v: { lat: number; lng: number; z: number }) => void; fly?: Fly | null
  /** Pixels, cell and nearest records of one location. */
  detail?: CaseFile | null; imagery?: string | null
  /** A map inside a scrolling page. It never traps the scroll. */
  inline?: boolean; /** The page has its own background control. */ bare?: boolean; basemap?: Basemap; onBasemapChange?: (mode: Basemap) => void; onRegistry?: (s: RegistryStats) => void
}

maplibregl.setWorkerUrl(workerUrl)
const SANS = ['Heatprint Sans'], MONO = ['IBM Plex Mono']
const INK = '#14151B', HEAT = '#F4512C', TEAL = '#087B79', LAND = '#FCFBF7', SEA = '#D9E4EE', SUN = '#FFD43D'
const empty = { type: 'FeatureCollection' as const, features: [] }
const fc = (features: GeoJSON.Feature[]) => ({ type: 'FeatureCollection' as const, features })
const src = (name: string) => ({ type: 'geojson' as const, data: `/basemap/${name}.json` })
const zoomed = (...stops: number[]): ExpressionSpecification => ['interpolate', ['linear'], ['zoom'], ...stops] as unknown as ExpressionSpecification
const reliefTileUrl = location.origin + '/api/ink/{z}/{x}/{y}.webp'
const style = (): StyleSpecification => ({
  version: 8,
  sources: {
    land: src('land'), lakes: src('lakes'), borders: src('borders'), rivers: src('rivers'), roads: src('roads_regional'), rivers2: src('rivers_regional'), places: src('places'), countries: src('countries'),
    satellite: { type: 'raster', tiles: ['https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/g/{z}/{y}/{x}.jpg'], tileSize: 256, minzoom: 0, maxzoom: 14 },
    ink: { type: 'raster', tiles: [reliefTileUrl], tileSize: 128, minzoom: 1, maxzoom: 5 },
    ink2: { type: 'raster', tiles: [reliefTileUrl], tileSize: 128, minzoom: 7, maxzoom: 10 },
    regions: { type: 'geojson', data: empty }, fields: { type: 'geojson', data: empty }, flares: { type: 'geojson', data: empty }, detail: { type: 'geojson', data: empty },
    cases: { type: 'geojson', data: empty, cluster: true, clusterRadius: 27, clusterMaxZoom: 6 },
  },
  layers: [
    { id: 'sea', type: 'background', paint: { 'background-color': SEA } },
    { id: 'land', type: 'fill', source: 'land', paint: { 'fill-color': LAND } },
    { id: 'ink', type: 'raster', source: 'ink', layout: { visibility: 'none' }, paint: { 'raster-opacity': zoomed(0, 0.6, 5.2, 0.6, 6.3, 0), 'raster-fade-duration': 150 } },
    { id: 'ink2', type: 'raster', source: 'ink2', minzoom: 5.2, layout: { visibility: 'none' }, paint: { 'raster-opacity': zoomed(5.2, 0, 6.2, 0.6, 11, 0.55, 13, 0.3), 'raster-fade-duration': 150 } },
    { id: 'lakes', type: 'fill', source: 'lakes', paint: { 'fill-color': SEA } },
    { id: 'rivers', type: 'line', source: 'rivers', minzoom: 3, maxzoom: 5.5, paint: { 'line-color': '#B4C9DC', 'line-width': 0.9 } },
    { id: 'rivers2', type: 'line', source: 'rivers2', minzoom: 5.5, paint: { 'line-color': '#A9C2D8', 'line-width': 1.4 } },
    { id: 'roads', type: 'line', source: 'roads', minzoom: 5, paint: { 'line-color': '#CFC8B8', 'line-width': zoomed(5, 0.6, 10, 2.4) } },
    { id: 'coast', type: 'line', source: 'land', paint: { 'line-color': '#8A97A3', 'line-width': 0.8 } },
    { id: 'borders', type: 'line', source: 'borders', paint: { 'line-color': '#A7A296', 'line-width': 0.9 } },
    { id: 'satellite', type: 'raster', source: 'satellite', layout: { visibility: 'none' }, paint: { 'raster-fade-duration': 120 } },
    { id: 'region-fill', type: 'fill', source: 'regions', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': ['case', ['get', 'empty'], '#8A867C', '#245BFF'], 'fill-opacity': 0.055 } },
    { id: 'region-line', type: 'line', source: 'regions', filter: ['all', ['==', ['geometry-type'], 'Polygon'], ['!', ['get', 'empty']]], paint: { 'line-color': '#245BFF', 'line-width': zoomed(1, 1.4, 6, 2.2) } },
    { id: 'region-dash', type: 'line', source: 'regions', filter: ['all', ['==', ['geometry-type'], 'Polygon'], ['get', 'empty']], paint: { 'line-color': '#57534A', 'line-width': 2, 'line-dasharray': [2.4, 1.8] } },
    { id: 'countries', type: 'symbol', source: 'countries', minzoom: 1.6, maxzoom: 6, layout: { 'text-field': ['get', 'name'], 'text-font': SANS, 'text-size': 12, 'symbol-sort-key': ['get', 'rank'], 'text-max-width': 7 }, paint: { 'text-color': '#7A766C', 'text-halo-color': LAND, 'text-halo-width': 1.4 } },
    { id: 'places', type: 'symbol', source: 'places', minzoom: 4.8, layout: { 'text-field': ['get', 'name'], 'text-font': SANS, 'text-size': 13, 'symbol-sort-key': ['get', 'rank'] }, paint: { 'text-color': '#4B483F', 'text-halo-color': LAND, 'text-halo-width': 1.8 } },
    { id: 'fields', type: 'circle', source: 'fields', paint: { 'circle-radius': ['case', ['>', ['get', 'count'], 1], ['interpolate', ['linear'], ['sqrt', ['get', 'count']], 1, 8, 20, 19], 5.5], 'circle-color': ['case', ['>', ['get', 'count'], 1], '#CFE7E3', TEAL], 'circle-stroke-color': ['case', ['>', ['get', 'count'], 1], TEAL, '#FFFFFF'], 'circle-stroke-width': ['case', ['>', ['get', 'count'], 1], 1.6, 2] } },
    { id: 'fields-n', type: 'symbol', source: 'fields', filter: ['>', ['get', 'count'], 1], layout: { 'text-field': ['to-string', ['get', 'count']], 'text-font': MONO, 'text-size': 11 }, paint: { 'text-color': '#04524F' } },
    { id: 'flares', type: 'symbol', source: 'flares', layout: { 'icon-image': 'flare', 'icon-size': ['case', ['>', ['get', 'count'], 1], 0.72, 0.62], 'icon-allow-overlap': true, 'text-field': ['case', ['>', ['get', 'count'], 1], ['to-string', ['get', 'count']], ''], 'text-font': MONO, 'text-size': 11, 'text-offset': [0, 1.05], 'text-optional': true }, paint: { 'icon-opacity': 0.72, 'text-color': '#4B483F', 'text-halo-color': '#fff', 'text-halo-width': 1.8 } },
    { id: 'detail-fill', type: 'fill', source: 'detail', filter: ['==', ['get', 'k'], 'cell'], paint: { 'fill-color': SUN, 'fill-opacity': 0.16 } },
    { id: 'detail-cell', type: 'line', source: 'detail', filter: ['==', ['get', 'k'], 'cell'], paint: { 'line-color': INK, 'line-width': 2.2, 'line-dasharray': [3, 1.5] } },
    { id: 'detail-line-h', type: 'line', source: 'detail', filter: ['==', ['get', 'k'], 'link'], paint: { 'line-color': '#fff', 'line-width': 6 } },
    { id: 'detail-line', type: 'line', source: 'detail', filter: ['==', ['get', 'k'], 'link'], paint: { 'line-color': INK, 'line-width': 2.2 } },
    { id: 'detail-foot-h', type: 'line', source: 'detail', filter: ['==', ['get', 'k'], 'foot'], minzoom: 10, paint: { 'line-color': '#fff', 'line-width': 5 } },
    { id: 'detail-foot', type: 'line', source: 'detail', filter: ['==', ['get', 'k'], 'foot'], minzoom: 10, paint: { 'line-color': HEAT, 'line-width': 2.5 } },
    { id: 'region-label', type: 'symbol', source: 'regions', maxzoom: 4.6, filter: ['all', ['==', ['geometry-type'], 'Point'], ['!', ['has', 'top']]], layout: { 'text-field': ['get', 'label'], 'text-font': SANS, 'text-size': zoomed(0.6, 12, 4, 14), 'text-variable-anchor': ['left', 'right', 'bottom', 'top'], 'text-radial-offset': 1.6, 'text-justify': 'auto', 'text-max-width': 11 }, paint: { 'text-color': INK, 'text-halo-color': '#fff', 'text-halo-width': 2.2 } },
    { id: 'halo', type: 'circle', source: 'cases', filter: ['has', 'point_count'], paint: { 'circle-radius': ['+', ['interpolate', ['linear'], ['sqrt', ['get', 'point_count']], 1, 12, 10, 21], 4], 'circle-color': INK, 'circle-opacity': 0.34 } },
    { id: 'clusters', type: 'circle', source: 'cases', filter: ['has', 'point_count'], paint: { 'circle-radius': ['interpolate', ['linear'], ['sqrt', ['get', 'point_count']], 1, 12, 10, 21], 'circle-color': HEAT, 'circle-stroke-color': '#fff', 'circle-stroke-width': 3 } },
    { id: 'cluster-n', type: 'symbol', source: 'cases', filter: ['has', 'point_count'], layout: { 'text-field': ['to-string', ['get', 'point_count']], 'text-font': SANS, 'text-size': 15, 'text-allow-overlap': true, 'text-padding': 11 }, paint: { 'text-color': INK, 'text-halo-color': INK, 'text-halo-width': 0.35 } },
    { id: 'cases', type: 'symbol', source: 'cases', filter: ['!', ['has', 'point_count']], layout: { 'icon-image': ['get', 'priority'], 'icon-size': zoomed(2, 0.9, 6, 1.1, 9, 1.25, 12, 1.35), 'icon-allow-overlap': true, 'icon-ignore-placement': true, 'symbol-sort-key': ['-', 0, ['get', 'queue_rank']] } },
    { id: 'case-mw', type: 'symbol', source: 'cases', minzoom: 10.1, filter: ['!', ['has', 'point_count']], layout: { 'text-field': ['get', 'mw'], 'text-font': SANS, 'text-size': 13, 'text-variable-anchor': ['left', 'right', 'top', 'bottom'], 'text-radial-offset': 1, 'symbol-sort-key': ['get', 'queue_rank'] }, paint: { 'text-color': '#8E260C', 'text-halo-color': '#fff', 'text-halo-width': 2.2 } },
    { id: 'detail-rec', type: 'symbol', source: 'detail', filter: ['in', ['get', 'k'], ['literal', ['catalog', 'field']]], minzoom: 8, layout: { 'icon-image': ['get', 'k'], 'icon-allow-overlap': true, 'text-field': ['get', 'label'], 'text-font': SANS, 'text-size': 13, 'text-variable-anchor': ['left', 'right', 'top', 'bottom'], 'text-radial-offset': 1.1, 'text-justify': 'auto', 'text-max-width': 14, 'text-optional': true }, paint: { 'text-color': ['match', ['get', 'k'], 'field', '#04524F', INK], 'text-halo-color': '#fff', 'text-halo-width': 2.4 } },
    { id: 'detail-px', type: 'circle', source: 'detail', filter: ['==', ['get', 'k'], 'pixel'], minzoom: 10, paint: { 'circle-radius': 5.5, 'circle-color': HEAT, 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } },
    { id: 'region-dot', type: 'symbol', source: 'regions', maxzoom: 4.6, filter: ['all', ['==', ['geometry-type'], 'Point'], ['!', ['has', 'top']], ['get', 'empty']], layout: { 'icon-image': 'none', 'icon-allow-overlap': true } },
    { id: 'region-title', type: 'symbol', source: 'regions', minzoom: 4.6, filter: ['has', 'top'], layout: { 'text-field': ['get', 'title'], 'text-font': SANS, 'text-size': 14, 'text-anchor': 'bottom', 'text-offset': [0, -0.35], 'text-max-width': 40, 'text-allow-overlap': true }, paint: { 'text-color': ['case', ['get', 'empty'], '#3E3B34', '#1740C4'], 'text-halo-color': '#fff', 'text-halo-width': 2.4 } },
  ],
})

function icon(draw: (g: CanvasRenderingContext2D) => void, size: number) {
  const c = document.createElement('canvas'); c.width = c.height = size * 2
  const g = c.getContext('2d')!; g.scale(2, 2); draw(g)
  return g.getImageData(0, 0, size * 2, size * 2)
}
/** Every mark is a filled shape, a white outline, then a thin ink edge, so it reads on land, sea, relief and imagery. */
function addIcons(m: MLMap) {
  const add = (n: string, s: number, path: (g: CanvasRenderingContext2D, grow: number) => void, fill: string, mid = '#fff', core?: string) => m.addImage(n, icon((g) => {
    g.lineJoin = 'miter'
    for (const [grow, col] of [[3, INK], [2.2, mid], [0, fill]] as const) { g.beginPath(); path(g, grow); g.closePath(); g.fillStyle = col; g.fill() }
    if (core) { g.beginPath(); path(g, -2.6); g.closePath(); g.fillStyle = core; g.fill() }
  }, s), { pixelRatio: 2 })
  const poly = (g: CanvasRenderingContext2D, p: number[][]) => p.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)))
  add('review_first', 24, (g, w) => g.rect(5.5 - w, 5.5 - w, 13 + 2 * w, 13 + 2 * w), HEAT)
  add('watch', 26, (g, w) => { const r = 7.6 + w * 1.4; poly(g, [[13, 13 - r], [13 + r, 13], [13, 13 + r], [13 - r, 13]]) }, HEAT)
  add('routine_observed', 18, (g, w) => g.arc(9, 9, 4.8 + w, 0, 7), HEAT)
  add('insufficient_history', 18, (g, w) => g.arc(9, 9, 5 + w, 0, 7), HEAT, '#fff', '#fff')
  const tri = (g: CanvasRenderingContext2D, w: number) => poly(g, [[12, 4.5 - w * 1.7], [19 + w * 1.6, 17 + w], [5 - w * 1.6, 17 + w]])
  add('flare', 24, tri, INK); add('catalog', 24, tri, INK)
  add('field', 20, (g, w) => g.arc(10, 10, 5.6 + w, 0, 7), TEAL)
  m.addImage('none', icon((g) => { g.beginPath(); g.arc(12, 12, 8, 0, 7); g.fillStyle = '#fff'; g.fill(); g.strokeStyle = '#57534A'; g.lineWidth = 2; g.setLineDash([3.4, 2.6]); g.stroke() }, 24), { pixelRatio: 2 })
}

function detailFeatures(c: CaseFile): GeoJSON.Feature[] {
  const pt = (lon: number, lat: number, p: object): GeoJSON.Feature => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties: p })
  const out: GeoJSON.Feature[] = [], g = c.geometry
  for (const q of c.latest_pixels) out.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: [squareRing(q.latitude, q.longitude, 375)] }, properties: { k: 'foot' } }, pt(q.longitude, q.latitude, { k: 'pixel' }))
  if (!g) return out
  out.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: [g.cell_polygon] }, properties: { k: 'cell' } })
  const cat = g.any_historical_catalog
  if (cat) {
    if (cat.endpoint_pixel != null) { const p = c.latest_pixels[cat.endpoint_pixel]; out.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: [[p.longitude, p.latitude], [cat.longitude, cat.latitude]] }, properties: { k: 'link' } }) }
    out.push(pt(cat.longitude, cat.latitude, { k: 'catalog', label: `Catalogued flare, ${c.any_historical_catalog.year}` }))
  }
  out.push(pt(g.nearest_field.longitude, g.nearest_field.latitude, { k: 'field', label: `Field centroid: ${c.nearest_field.name.replace(/ \(.*$/, '')}` }))
  return out
}

function regionFeatures(regions: Region[], date: string): GeoJSON.Feature[] {
  return regions.filter((r) => r.bbox).flatMap((r): GeoJSON.Feature[] => {
    const [w, s, e, n] = r.bbox!, none = !r.observed_cells, properties = { id: r.id, empty: none, label: none ? `${r.label}\nNo detections` : r.label, title: none ? `${r.label}: no detections${date && ` on ${day(date, false)}`}` : `${r.label} region boundary` }
    return [{ type: 'Feature', geometry: { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] }, properties }, { type: 'Feature', geometry: { type: 'Point', coordinates: [(w + e) / 2, (s + n) / 2] }, properties }, { type: 'Feature', geometry: { type: 'Point', coordinates: [(w + e) / 2, n] }, properties: { ...properties, top: true } }]
  })
}

export default function MapView(p: MapProps) {
  const host = useRef<HTMLDivElement>(null), map = useRef<MLMap | null>(null), latest = useRef(p), sync = useRef(() => {})
  latest.current = p
  const [ready, setReady] = useState(false), [failed, setFailed] = useState(false), [localBase, setLocalBase] = useState<Basemap>('map'), [tileError, setTileError] = useState(false)
  const basemap = p.basemap ?? localBase
  const dated = p.imagery ? p.detail?.context.layers?.[p.imagery] : null
  const changeBase = (mode: Basemap) => { setTileError(false); if (p.onBasemapChange) p.onBasemapChange(mode); else setLocalBase(mode) }
  const quiet = () => matchMedia('(prefers-reduced-motion: reduce)').matches
  const frame = (animate: boolean) => {
    const b = new maplibregl.LngLatBounds(), { regions, leads } = latest.current
    regions?.forEach((r) => r.bbox && b.extend([r.bbox[0], r.bbox[1]]).extend([r.bbox[2], r.bbox[3]])); if (b.isEmpty()) leads.forEach((l) => b.extend([l.longitude, l.latitude]))
    if (!b.isEmpty()) map.current!.fitBounds(b, { padding: { top: 50, bottom: 50, left: Math.min(host.current!.clientWidth * 0.17, 130), right: Math.min(host.current!.clientWidth * 0.19, 140) }, animate, duration: 900, maxZoom: 9 })
  }

  useEffect(() => {
    let m: MLMap
    const s = latest.current.start
    try {
      m = new maplibregl.Map({ container: host.current!, style: style(), center: s ? [s.lng, s.lat] : [0, 22], zoom: s?.z ?? 1.1, minZoom: -0.6, maxZoom: 16.5, attributionControl: false, dragRotate: false, pitchWithRotate: false, touchPitch: false, renderWorldCopies: true, cooperativeGestures: !!latest.current.inline })
    } catch { setFailed(true); return }
    map.current = m
    m.touchZoomRotate.disableRotation()
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    m.addControl(new maplibregl.ScaleControl({ unit: 'metric', maxWidth: 110 }), 'bottom-left')
    m.getCanvas().setAttribute('aria-label', latest.current.label)
    // Tile problems leave the vector basemap and real data on screen, so they are not fatal.
    m.on('error', (event) => { if ((event as unknown as { sourceId?: string }).sourceId === 'satellite') setTileError(true) })
    m.on('load', () => { addIcons(m); setReady(true) })
    let t = 0
    const stats: RegistryStats = {}
    const records = () => {
      const b = m.getBounds(), z = m.getZoom()
      for (const k of ['fields', 'flares'] as const) {
        const sr = m.getSource(k) as GeoJSONSource | undefined
        if (!sr) continue
        if (!latest.current.layers.includes(k)) { sr.setData(empty); continue }
        const w = b.getEast() - b.getWest() >= 360 ? '-180,-90,180,90' : [b.getWest(), Math.max(b.getSouth(), -90), b.getEast(), Math.min(b.getNorth(), 90)].map((v) => v.toFixed(4)).join(',')
        fetch(`/api/registry/${k}?bbox=${w}&zoom=${z.toFixed(1)}`).then((r) => { if (!r.ok) throw 0; return r.json() }).then((d) => { if (!latest.current.layers.includes(k)) return; sr.setData(d); stats[k] = { total: d.total }; latest.current.onRegistry?.({ ...stats }) }, () => { stats[k] = { total: 0, error: true }; latest.current.onRegistry?.({ ...stats }) })
      }
    }
    m.on('moveend', () => { clearTimeout(t); t = window.setTimeout(() => { const c = m.getCenter().wrap(); latest.current.onMove?.({ lat: c.lat, lng: c.lng, z: m.getZoom() }); records() }, 180) })
    sync.current = records
    m.on('click', (e) => {
      if (!m.getLayer('cases')) return
      const f = m.queryRenderedFeatures([[e.point.x - 8, e.point.y - 8], [e.point.x + 8, e.point.y + 8]], { layers: ['cases', 'clusters', 'region-dot', 'region-label'] })
      const near = f.filter((x) => x.layer.id === 'cases').sort((a, b) => { const d = (q: typeof a) => { const s = m.project((q.geometry as GeoJSON.Point).coordinates as [number, number]); return Math.hypot(s.x - e.point.x, s.y - e.point.y) }; return d(a) - d(b) })
      const many = f.find((x) => x.layer.id === 'clusters'), area = f.find((x) => x.layer.id.startsWith('region'))
      if (near[0]) latest.current.onSelect?.(near[0].properties.case_id)
      else if (many) void (m.getSource('cases') as GeoJSONSource).getClusterExpansionZoom(many.properties.cluster_id).then((z) => m.easeTo({ center: (many.geometry as GeoJSON.Point).coordinates as [number, number], zoom: Math.max(z + 0.3, m.getZoom() + 1.5), animate: !quiet() }))
      else if (area && latest.current.onRegion) latest.current.onRegion(area.properties.id)
      else { const c = e.lngLat.wrap(); latest.current.onPin?.(c.lat, c.lng) }
    })
    const pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 16, className: 'map-tip' })
    m.on('mousemove', (e) => {
      if (!m.getLayer('cases')) return
      const f = m.queryRenderedFeatures(e.point, { layers: ['cases', 'clusters', 'region-dot', 'fields', 'flares'] })[0]
      m.getCanvas().style.cursor = f && !['fields', 'flares'].includes(f.layer.id) ? 'pointer' : ''
      if (!f) { pop.remove(); return }
      const q = f.properties, el = document.createElement('div'), k = f.layer.id, at = f.geometry.type === 'Point' ? (f.geometry.coordinates as [number, number]) : [0, 0]
      el.textContent = k === 'cases' ? `${PRIORITY[q.priority as Lead['priority']].label}: ${mw(q.latest_observed_mw)} at ${coord(at[1], at[0], 2)}` : k === 'clusters' ? `${q.point_count} observed grid cells. Select to zoom in.` : k === 'region-dot' ? `${q.title}. Select for details.`
        : q.count > 1 ? `${q.count} ${k === 'fields' ? 'oil and gas fields' : 'catalogued flares'}` : k === 'fields' ? `${q.name}, field centroid (${q.accuracy ?? 'unknown'} location)` : `Catalogued flare, ${q.year}: ${q.volume_million_m3 == null ? 'annual volume not given' : `${Number(q.volume_million_m3).toFixed(1)} million m³, annual estimate`}`
      pop.setLngLat(e.lngLat).setDOMContent(el).addTo(m)
    })
    m.on('mouseout', () => pop.remove())
    const ro = new ResizeObserver(() => m.resize()); ro.observe(host.current!)
    return () => { clearTimeout(t); ro.disconnect(); m.remove(); map.current = null }
  }, [])

  const has = (k: LayerKey) => p.layers.includes(k), put = (k: string, d: GeoJSON.FeatureCollection) => (map.current!.getSource(k) as GeoJSONSource).setData(d)
  useEffect(() => { if (ready) put('cases', has('cases') ? fc(p.leads.map((l) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [l.longitude, l.latitude] }, properties: { case_id: l.case_id, priority: l.priority, queue_rank: l.queue_rank, latest_observed_mw: l.latest_observed_mw, mw: mw(l.latest_observed_mw) } }))) : empty) }, [ready, p.leads, has('cases')]) // eslint-disable-line
  useEffect(() => { if (ready) put('regions', has('regions') && p.regions ? fc(regionFeatures(p.regions, p.leads[0]?.observation_date ?? '')) : empty) }, [ready, p.regions, has('regions'), p.leads[0]?.observation_date]) // eslint-disable-line
  useEffect(() => { if (ready) for (const k of ['ink', 'ink2']) map.current!.setLayoutProperty(k, 'visibility', has('relief') ? 'visible' : 'none') }, [ready, has('relief')]) // eslint-disable-line
  useEffect(() => { if (ready) sync.current() }, [ready, has('fields'), has('flares')]) // eslint-disable-line
  useEffect(() => { if (ready) put('detail', p.detail ? fc(detailFeatures(p.detail)) : empty) }, [ready, p.detail]) // eslint-disable-line

  // Keep the vector map underneath the raster as a fallback; labels and evidence remain above it.
  useEffect(() => {
    if (!ready) return
    const m = map.current!, satellite = basemap === 'satellite'
    m.setLayoutProperty('satellite', 'visibility', satellite ? 'visible' : 'none')
    for (const k of ['countries', 'places']) {
      m.setPaintProperty(k, 'text-color', satellite ? '#FFFFFF' : k === 'countries' ? '#7A766C' : '#4B483F')
      m.setPaintProperty(k, 'text-halo-color', satellite ? '#14151B' : LAND)
    }
  }, [ready, basemap])

  // Dated imagery sits under every mark.
  useEffect(() => {
    if (!ready) return
    const m = map.current!, L = p.imagery ? p.detail?.context.layers?.[p.imagery] : null
    if (!L || !p.detail) return
    const [w, s, e, n] = L.bounds, gas = p.imagery!.startsWith('s5p')
    m.addSource('scene', { type: 'image', url: location.origin + picture(p.detail, p.imagery!), coordinates: [[w, n], [e, n], [e, s], [w, s]] })
    m.addLayer({ id: 'scene', type: 'raster', source: 'scene', paint: { 'raster-opacity': gas ? 0.82 : 1, 'raster-resampling': gas ? 'nearest' : 'linear', 'raster-fade-duration': 0 } }, 'region-fill')
    return () => { if (map.current) { if (m.getLayer('scene')) m.removeLayer('scene'); if (m.getSource('scene')) m.removeSource('scene') } }
  }, [ready, p.imagery, p.detail])

  // With no saved view, show every monitored area.
  useEffect(() => { if (ready && !latest.current.start && !latest.current.fly) frame(false) }, [ready, p.leads.length > 0]) // eslint-disable-line
  const sel = p.leads.find((l) => l.case_id === p.selected)
  useEffect(() => {
    if (!ready || !sel) return
    const el = document.createElement('div'); el.className = 'locator'
    const k = new maplibregl.Marker({ element: el }).setLngLat([sel.longitude, sel.latitude]).addTo(map.current!)
    return () => { k.remove() }
  }, [ready, sel?.case_id]) // eslint-disable-line
  useEffect(() => {
    if (!ready || !p.pin) return
    const el = document.createElement('div'); el.className = 'pin'
    const k = new maplibregl.Marker({ element: el, anchor: 'bottom' }).setLngLat([p.pin.lon, p.pin.lat]).addTo(map.current!)
    return () => { k.remove() }
  }, [ready, p.pin?.lat, p.pin?.lon])
  useEffect(() => {
    if (!ready || !p.fly) return
    const m = map.current!, o = { animate: !quiet(), duration: 1100 }, H = host.current!.clientHeight, low = innerWidth < 900, side = !p.inline && !low ? 390 : 0, under = !p.inline && low ? H * 0.58 : 0
    if (p.fly.exact) m.easeTo({ center: [p.fly.lon, p.fly.lat], zoom: p.fly.z, animate: !quiet(), duration: 600 })
    else if (p.fly.key.startsWith('world')) frame(!quiet())
    else if (p.fly.bbox) m.fitBounds(p.fly.bbox, { ...o, padding: { top: 46, left: 34, right: 34 + side, bottom: 34 + under } })
    else m.flyTo({ center: [p.fly.lon, p.fly.lat], zoom: p.fly.z ?? Math.max(m.getZoom(), 9), offset: [-side / 2, -under / 2], ...o })
  }, [ready, p.fly?.key]) // eslint-disable-line

  if (failed) return <div className={`map map-fallback ${p.className ?? ''}`}><p className="note">The interactive map is not supported by this browser. Observed positions are plotted below.</p><WorldPlot leads={p.leads} selected={p.selected} onSelect={p.onSelect} /></div>
  return <div className={`map ${p.className ?? ''}`} role="region" aria-label={p.label} data-ready={ready}>
    <div ref={host} className="map-canvas" />
    <div className="base-ui">
      {!p.bare && <div className="base-switch" role="group" aria-label="Map background">
        <button type="button" aria-pressed={basemap === 'map' && !p.imagery} onClick={() => changeBase('map')}><span className="base-map-icon" aria-hidden="true" />Map</button>
        <button type="button" aria-pressed={basemap === 'satellite' && !p.imagery} onClick={() => changeBase('satellite')}><span className="base-sat-icon" aria-hidden="true" />Satellite</button>
      </div>}
      {basemap === 'satellite' && <div className="base-credit"><a href="https://cloudless.eox.at/" target="_blank" rel="noreferrer">EOxCloudless by EOX IT Services GmbH</a><br/>Contains modified Copernicus Sentinel data 2025<br /><b>Background only: 2025 mosaic, not dated case evidence</b></div>}
      {dated && <div className="base-credit"><b>Dated imagery · {dated.label}</b><br />{sceneDate(dated)} · {dated.source}</div>}
      {basemap === 'satellite' && tileError && <p className="base-credit" role="status">Some imagery tiles are unavailable. The base map remains visible.</p>}
    </div>
  </div>
}
