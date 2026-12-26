"""Fetch the public geographic context used by the HEATPRINT app. Run once; the app itself never needs the network.

Sources
  Natural Earth 1:50m / 1:10m vectors (public domain)  -> web/public/basemap/*.json
  AWS Open Data "Terrain Tiles", terrarium encoding     -> data/processed/app_cache/dem/{z}/{x}/{y}.png
    (compiled from SRTM, GMTED2010, ETOPO1 and others; attribution shown in the app's Method page)

No HEATPRINT observation, model or registry file is read or written here.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, math, sys, time, urllib.request

ROOT = Path(__file__).resolve().parents[1]
DEM = ROOT / 'data/processed/app_cache/dem'
OUT = ROOT / 'web/public/basemap'
NE = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/'
TILES = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/'
CASE_POINTS = [(-103.38952, 31.77387), (-68.83314, -38.74507), (-68.41063, -38.34717)]


def regions():
    cfg = json.loads((ROOT / 'scripts/global_regions.json').read_text())
    return {'permian': [-104, 31, -102, 33], **{k: v['bbox'] for g in ('train', 'fresh_holdout') for k, v in cfg[g].items()}}


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def tile(lon, lat, z):
    n = 2 ** z
    s = math.asinh(math.tan(math.radians(lat)))
    return int((lon + 180) / 360 * n), int((1 - s / math.pi) / 2 * n)


def cover(b, z, pad=1):
    x0, y0 = tile(b[0], b[3], z)
    x1, y1 = tile(b[2], b[1], z)
    return [(z, x, y) for x in range(x0 - pad, x1 + pad + 1) for y in range(y0 - pad, y1 + pad + 1)]


def dem():
    want = {(5, x, y) for x in range(32) for y in range(32)}
    for b in regions().values():
        want |= set(cover(b, 10))
    for lon, lat in CASE_POINTS:
        want |= set(cover([lon - .3, lat - .24, lon + .3, lat + .24], 12, 0))
        want |= set(cover([lon - 19, lat - 11, lon + 19, lat + 11], 7, 0))  # wide opening frame
    todo = [t for t in sorted(want) if not (DEM / f'{t[0]}/{t[1]}/{t[2]}.png').exists()]
    print(f'elevation tiles: {len(want)} needed, {len(todo)} to fetch', flush=True)

    def one(t):
        p = DEM / f'{t[0]}/{t[1]}/{t[2]}.png'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(get(f'{TILES}{t[0]}/{t[1]}/{t[2]}.png'))

    with ThreadPoolExecutor(32) as ex:
        list(ex.map(one, todo))


def rnd(c, n):
    return [round(c[0], n), round(c[1], n)] if isinstance(c[0], (int, float)) else [rnd(x, n) for x in c]


def save(name, feats):
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f'{name}.json'
    p.write_text(json.dumps({'type': 'FeatureCollection', 'features': feats}, separators=(',', ':'), ensure_ascii=False))
    print(f'{name}: {len(feats)} features, {p.stat().st_size // 1024} KB', flush=True)


def coords(g):
    def walk(c):
        if isinstance(c[0], (int, float)):
            yield c
        else:
            for x in c:
                yield from walk(x)
    return walk(g['coordinates'])


def vectors():
    boxes = [[b[0] - 1.5, b[1] - 1.5, b[2] + 1.5, b[3] + 1.5] for b in regions().values()]
    inside = lambda c: any(b[0] <= c[0] <= b[2] and b[1] <= c[1] <= b[3] for b in boxes)
    fetch = lambda n: [f for f in json.loads(get(NE + n + '.geojson'))['features'] if f['geometry'] and f['geometry'].get('coordinates')]
    for name, src, props, n in [
        ('land', 'ne_50m_land', [], 3), ('borders', 'ne_50m_admin_0_boundary_lines_land', [], 3),
        ('lakes', 'ne_50m_lakes', [], 3), ('rivers', 'ne_50m_rivers_lake_centerlines', [], 3),
    ]:
        save(name, [{'type': 'Feature', 'properties': {k: f['properties'].get(k) for k in props},
                     'geometry': {**f['geometry'], 'coordinates': rnd(f['geometry']['coordinates'], n)}} for f in fetch(src)])
    # Roads and rivers at 1:10m only around the monitored regions; whole features, never clipped to look complete.
    for name, src in [('roads_regional', 'ne_10m_roads'), ('rivers_regional', 'ne_10m_rivers_lake_centerlines')]:
        save(name, [{'type': 'Feature', 'properties': {}, 'geometry': {'type': f['geometry']['type'], 'coordinates': rnd(f['geometry']['coordinates'], 4)}}
                    for f in fetch(src) if any(inside(c) for c in coords(f['geometry']))])
    places = []
    for f in fetch('ne_10m_populated_places_simple'):
        p, c = f['properties'], f['geometry']['coordinates']
        near = inside(c)
        if p['scalerank'] <= 3 or near:
            places.append({'type': 'Feature', 'properties': {'name': p['name'], 'rank': p['scalerank'], 'near': near, 'country': p['adm0name']},
                           'geometry': {'type': 'Point', 'coordinates': rnd(c, 4)}})
    save('places', places)
    save('countries', [{'type': 'Feature', 'properties': {'name': f['properties']['NAME'], 'rank': f['properties']['LABELRANK']},
                        'geometry': {'type': 'Point', 'coordinates': [round(f['properties']['LABEL_X'], 3), round(f['properties']['LABEL_Y'], 3)]}}
                       for f in fetch('ne_50m_admin_0_countries')])


def clip(ring, b):
    """Cut one ring to a box, side by side (Sutherland and Hodgman)."""
    for axis, lim, sign in ((0, b[0], 1), (0, b[2], -1), (1, b[1], 1), (1, b[3], -1)):
        out = []
        for p, q in zip(ring, ring[1:] + ring[:1]):
            a, c = (p[axis] - lim) * sign, (q[axis] - lim) * sign
            if a >= 0:
                out.append(p)
            if (a >= 0) != (c >= 0):
                t = a / (a - c); out.append([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])])
        ring = out
        if not ring:
            return []
    return rnd(ring, 5)


def territories():
    """Country outlines (Natural Earth 1:10m, public domain) inside each monitored area, so the server can say which country holds a cell."""
    found = json.loads(get(NE + 'ne_10m_admin_0_countries.geojson'))['features']; out = {}
    for region, b in regions().items():
        b = [b[0] - .1, b[1] - .1, b[2] + .1, b[3] + .1]
        for f in found:
            g = f['geometry']
            for poly in g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]:
                rings = [r for r in (clip([list(c[:2]) for c in ring[:-1]], b) for ring in poly) if len(r) > 2]
                if rings:
                    out.setdefault(region, []).append({'country': f['properties']['ADMIN'], 'rings': rings})
    p = ROOT / 'server/territories.json'
    p.write_text(json.dumps(out, separators=(',', ':'), ensure_ascii=False) + '\n')
    print({k: sorted({x['country'] for x in v}) for k, v in out.items()}, p.stat().st_size // 1024, 'KB')


if __name__ == '__main__':
    if 'territories' in sys.argv or len(sys.argv) == 1:
        territories()
    if 'vectors' in sys.argv or len(sys.argv) == 1:
        vectors()
    if 'dem' in sys.argv or len(sys.argv) == 1:
        dem()
