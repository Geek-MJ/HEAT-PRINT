export const KM_PER_DEG = 111.195
export const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v))
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t
/** Square ring around a point; VIIRS 375 m pixels grow away from nadir, so this is a nominal footprint. */
export function squareRing(lat: number, lon: number, sizeM: number): [number, number][] {
  const dy = sizeM / 2000 / KM_PER_DEG, dx = dy / Math.cos((lat * Math.PI) / 180)
  return [[lon - dx, lat - dy], [lon + dx, lat - dy], [lon + dx, lat + dy], [lon - dx, lat + dy], [lon - dx, lat - dy]]
}
