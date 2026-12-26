"""Build display assets for the HEATPRINT app from files already on disk. Offline and deterministic.

Reads (never writes): investigation_export/, data/raw/copernicus/region_context/, data/raw/cams/, registry files.
Writes: data/processed/app_cache/ (private previews, ink tiles, geometry) and web/public/art/ (illustration, relief).

    .venv/bin/python scripts/app_build_assets.py [geometry] [context] [cams] [story] [tiles] [art]
"""
from pathlib import Path
import json, math, re, sys, zipfile
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from scipy.special import erf

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / 'data/processed'
EXPORT = P / 'investigation_export'
CACHE = P / 'app_cache'
DEM = CACHE / 'dem'
ART = ROOT / 'web/public/art'
BASE = ROOT / 'web/public/basemap'
INK, PAPER, COBALT = (20, 21, 27), (247, 241, 229), (36, 91, 255)
SEA = (17, 84, 92)  # The petrol teal of the orbital illustration, so the homepage camera stays on one planet.
R_EARTH = 6371008.8
KM_PER_DEG = R_EARTH * math.pi / 180 / 1000


def dump(p, v):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(v, indent=1, allow_nan=False) + '\n')


def region_cfg():
    c = json.loads((ROOT / 'scripts/global_regions.json').read_text())
    return {'permian': {'bbox': [-104, 31, -102, 33], 'epsg': 32613}, **c['train'], **c['fresh_holdout']}


def haversine(lat1, lon1, lat2, lon2):
    a, b, c, d = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(h))


# --- ink relief -----------------------------------------------------------------------------------------------------
def ink(elev, metres_per_px, exag, length=20, seed=7, gamma=1., floor=-30., contour=None, clean=.1, stroke=.75):
    """Engraving from elevation. Hachures are noise smeared along the smoothed downslope direction, kept where the
    multi-scale hillshade is dark. Optional contour lines are true elevation contours."""
    h, w = elev.shape
    elev = elev.astype('f4')

    def relief(sigma):
        gy, gx = np.gradient(nd.gaussian_filter(elev, sigma), metres_per_px)
        gx, gy = gx * exag, gy * exag
        mag = np.hypot(gx, gy)
        # Light from the north-west, 45 degrees up. Rows increase southwards.
        return gx, gy, mag, np.clip((.7071 - (gx * .5 + gy * .5 + .7071) / np.sqrt(1 + mag ** 2)) / .7071, 0, 1)

    _, _, m1, s1 = relief(1.6)
    gx, gy, m2, s2 = relief(4.5)
    dark = np.clip(.5 * s1 + .75 * s2 + .1 * np.clip(m1, 0, 1), 0, 1) ** gamma
    dark = np.clip((dark - clean) / (1 - clean), 0, .96)
    dark[elev <= floor] = 0
    rng = np.random.default_rng(seed)
    noise = nd.gaussian_filter(rng.standard_normal((h, w), dtype='f4'), stroke, mode='wrap')
    ux, uy = gx / (m2 + 1e-6), gy / (m2 + 1e-6)
    acc = noise.copy()
    yy, xx = np.mgrid[0:h, 0:w].astype('f4')
    for s in (1, -1):
        px, py = xx.copy(), yy.copy()
        for _ in range(length):
            ix = np.clip(px + .5, 0, w - 1).astype('i4'); iy = np.clip(py + .5, 0, h - 1).astype('i4')
            px += s * ux[iy, ix]; py += s * uy[iy, ix]
            acc += noise[np.clip(py + .5, 0, h - 1).astype('i4'), np.clip(px + .5, 0, w - 1).astype('i4')]
    # Fixed scale keeps neighbouring tiles seamless.
    scale = 1 / (2 * math.sqrt(math.pi) * stroke) * math.sqrt((2 * length + 1) * 2 * math.sqrt(math.pi) * stroke)
    u = .5 * (1 + erf(acc / scale / math.sqrt(2)))
    out = np.clip((dark - u) / .1 + .5, 0, 1) * (dark > .012)
    if contour:
        q = nd.gaussian_filter(elev, 2.2) / contour
        gq = np.hypot(*np.gradient(q)) + 1e-6
        line = np.clip(1.05 - np.abs(q - np.round(q)) / gq, 0, 1) * (elev > floor) * np.clip(1.6 - gq * 5, 0, 1) * (gq > .002)
        out = np.maximum(out, line * .5)
    return out


def mosaic(z, x0, x1, y0, y1):
    out = np.zeros(((y1 - y0) * 256, (x1 - x0) * 256), 'f4')
    for x in range(x0, x1):
        for y in range(y0, y1):
            p = DEM / f'{z}/{x}/{y}.png'
            if p.exists():
                a = np.asarray(Image.open(p).convert('RGB'), 'f4')
                out[(y - y0) * 256:(y - y0 + 1) * 256, (x - x0) * 256:(x - x0 + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    return out


def world_px(lon, lat, z):
    n = 256 * 2 ** z
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def tinted(alpha, e, res, exag, z, floor=0.):
    """Ink over cobalt hatching over flat elevation steps, as a transparent tile layer."""
    h, w = e.shape
    out = np.zeros((h, w, 4), 'f4')
    smooth = nd.gaussian_filter(e, 1.6)
    for step, col in ((500, (243, 230, 202)), (1200, (238, 217, 174)), (2200, (231, 200, 143)), (3400, (250, 246, 238))):
        out[smooth > step] = (*col, 255)
    gy, gx = np.gradient(nd.gaussian_filter(e, 2.2), res)
    shade = np.clip((gx + gy) * exag * .8, 0, 1) * (e > floor)
    # 8 divides 256, so the hatch continues across tile edges.
    yy, xx = np.ogrid[0:h, 0:w]
    hatch = ((xx + yy) % 8 < 1 + shade * 7) & (shade > .14)
    out[hatch] = (92, 134, 255, 255)
    a = alpha[..., None]
    base = out[..., 3:] / 255
    al = a + base * (1 - a)
    rgb = (np.array(INK) * a + out[..., :3] * base * (1 - a)) / np.maximum(al, 1e-6)
    return np.concatenate([rgb, al * 255], -1).astype('u1')


def cut(rgba, z, x0, y0):
    n = 0
    for j in range(rgba.shape[0] // 256):
        for i in range(rgba.shape[1] // 256):
            im = np.ascontiguousarray(rgba[j * 256:(j + 1) * 256, i * 256:(i + 1) * 256])
            if im[..., 3].max() < 10:
                continue
            p = CACHE / f'ink/{z}/{x0 + i}/{y0 + j}.webp'
            p.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(im).save(p, quality=70, method=4); n += 1
    return n


def tiles():
    world = mosaic(5, 0, 32, 0, 32)
    for z in range(5, 0, -1):
        f = 2 ** (5 - z)
        e = world if f == 1 else world.reshape(world.shape[0] // f, f, -1, f).mean((1, 3))
        res, ex = 40075016 / (256 * 2 ** z) * .75, {5: 26, 4: 38, 3: 56, 2: 84, 1: 120}[z]
        a = ink(e, res, ex, length=9, floor=0, clean=.24, stroke=.6)
        print('world ink', z, cut(tinted(a, e, res, ex, z), z, 0, 0), flush=True)
    for name, r in region_cfg().items():
        b = r['bbox']
        x0, y0 = [int(v // 256) - 1 for v in world_px(b[0], b[3], 10)]
        x1, y1 = [int(v // 256) + 2 for v in world_px(b[2], b[1], 10)]
        # Align to z6 tile edges so coarser levels cut cleanly; absent elevation stays blank.
        ax0, ay0, ax1, ay1 = x0 // 16 * 16, y0 // 16 * 16, -(-x1 // 16) * 16, -(-y1 // 16) * 16
        full = mosaic(10, ax0, ax1, ay0, ay1)
        mask = np.zeros(full.shape, 'f4'); mask[(y0 - ay0) * 256:(y1 - ay0) * 256, (x0 - ax0) * 256:(x1 - ax0) * 256] = 1
        edge = nd.uniform_filter(mask, 160)
        edge = np.clip((edge - .5) * 2, 0, 1)
        for z in range(10, 6, -1):
            f = 2 ** (10 - z)
            e = full if f == 1 else full.reshape(full.shape[0] // f, f, -1, f).mean((1, 3))
            m = edge if f == 1 else edge.reshape(edge.shape[0] // f, f, -1, f).mean((1, 3))
            res = 40075016 * math.cos(math.radians((b[1] + b[3]) / 2)) / (256 * 2 ** z)
            sd = np.percentile(np.hypot(*np.gradient(nd.gaussian_filter(e, 1.1), res))[m > .9], 95)
            ex = float(np.clip(.7 / max(sd, 1e-4), 1.5, 22))
            t = tinted(ink(e, res, ex, length=16, floor=-29., clean=.2), e, res, ex, z, -29.)
            t[..., 3] = (t[..., 3] * m).astype('u1')
            cut(t, z, ax0 // f, ay0 // f)
        print('region ink', name, flush=True)


# --- true-scale story plates ----------------------------------------------------------------------------------------
def plate(lon, lat, width_km, height_km, z, wpx, exag, ocean=False, contour=None):
    """Resample elevation to a local equirectangular frame centred on the case and engrave it."""
    hpx = round(wpx * height_km / width_km)
    k = math.cos(math.radians(lat))
    dx = (np.arange(wpx) + .5) / wpx * width_km - width_km / 2
    dy = height_km / 2 - (np.arange(hpx) + .5) / hpx * height_km
    lons, lats = lon + dx / KM_PER_DEG / k, lat + dy / KM_PER_DEG
    n = 256 * 2 ** z
    px = (lons + 180) / 360 * n
    py = (1 - np.arcsinh(np.tan(np.radians(lats))) / math.pi) / 2 * n
    x0, x1, y0, y1 = int(px.min() // 256), int(px.max() // 256) + 1, int(py.min() // 256), int(py.max() // 256) + 1
    e = nd.map_coordinates(mosaic(z, x0, x1, y0, y1), np.meshgrid(py - y0 * 256, px - x0 * 256, indexing='ij'), order=1, mode='nearest')
    a = ink(e, width_km * 1000 / wpx, exag, length=9 if ocean else 26, floor=0 if ocean else -29., contour=contour, clean=.2 if ocean else .11, stroke=.6 if ocean else .72)
    img = np.empty((hpx, wpx, 3), 'f4'); img[:] = PAPER
    gy, gx = np.gradient(nd.gaussian_filter(e, 6), width_km * 1000 / wpx)
    tone = np.clip(-(gx + gy) * exag * .9, 0, 1)[..., None]
    img = img * (1 - tone * .5) + np.array([214, 190, 146.]) * tone * .5
    if ocean:  # Printed-atlas tints in flat elevation steps.
        smooth = nd.gaussian_filter(e, 2.2)
        for step, col in ((500, (243, 230, 202)), (1200, (238, 217, 174)), (2200, (231, 200, 143)), (3400, (250, 246, 238))):
            img[smooth > step] = col
    # Cobalt hatching on the shaded side of real slopes.
    gy2, gx2 = np.gradient(nd.gaussian_filter(e, 2.6), width_km * 1000 / wpx)
    shade = np.clip((gx2 + gy2) * exag * (1.1 if ocean else .7), 0, 1)
    yy, xx = np.mgrid[0:hpx, 0:wpx]
    hatch = ((xx + yy) % 6 < 1 + shade * 6) & (shade > .1)
    img[hatch] = img[hatch] * .25 + np.array(SEA) * .75
    if ocean:
        to = lambda c: ((c[0] - lon) * k * KM_PER_DEG / width_km * wpx + wpx / 2, hpx / 2 - (c[1] - lat) * KM_PER_DEG / height_km * hpx)
        m = Image.new('L', (wpx, hpx), 0); d = ImageDraw.Draw(m)
        for f in json.loads((BASE / 'land.json').read_text())['features']:
            g = f['geometry']
            for poly in ([g['coordinates']] if g['type'] == 'Polygon' else g['coordinates']):
                d.polygon([to(c) for c in poly[0]], fill=255)
        land = np.asarray(m) > 0
        a = a * land
        ripple = (np.sin(np.arange(hpx) / hpx * math.pi * 150)[:, None] > .72) * (nd.gaussian_filter(np.random.default_rng(3).random((hpx, wpx)), (1, 26)) > .5)
        img[~land] = SEA; img[~land & ripple] = (9, 58, 66)
        coast = land ^ nd.binary_erosion(land, iterations=2)
        a[coast] = 1
        b = Image.new('L', (wpx, hpx), 0); d = ImageDraw.Draw(b)
        for f in json.loads((BASE / 'borders.json').read_text())['features']:
            g = f['geometry']
            for line in ([g['coordinates']] if g['type'] == 'LineString' else g['coordinates']):
                d.line([to(c) for c in line], fill=255, width=3)
        a = np.maximum(a, (np.asarray(b) > 0) * .85)
    img = img * (1 - a[..., None]) + np.array(INK) * a[..., None]
    return Image.fromarray(img.astype('u1'))


def story():
    ART.mkdir(parents=True, exist_ok=True)
    demo = json.loads((EXPORT / 'demo_cases.json').read_text())
    meta = {}
    for key in ('downgraded', 'persistent'):
        c = json.loads((EXPORT / f'cases/{demo[key]}.json').read_text())
        lon, lat = c['longitude'], c['latitude']
        plates = []
        for tag, w, h, z, exag, oc in [('continent', 3200, 2400, 7, 17, True), ('region', 170, 118, 10, None, False), ('field', 30, 24, 12, None, False)]:
            if exag is None:
                exag = {'permian': {'region': 26, 'field': 30}, 'neuquen': {'region': 11, 'field': 9}}.get(c['region'], {}).get(tag, 8)
            im = plate(lon, lat, w, h, z, 1800, exag, oc, {('permian', 'region'): 40, ('permian', 'field'): 5, ('neuquen', 'region'): 80, ('neuquen', 'field'): 20}.get((c['region'], tag)))
            name = f"{c['case_id']}-{tag}.webp"; im.save(ART / name, quality=62, method=5)
            plates.append({'file': name, 'width_km': w, 'height_km': h, 'kind': 'elevation'})
        meta[c['case_id']] = {'center': [lon, lat], 'plates': plates}
        print('story plates', c['case_id'], flush=True)
    dump(ART / 'plates.json', meta)


# --- case geometry --------------------------------------------------------------------------------------------------
def geometry():
    import pandas as pd
    from pyproj import Transformer
    ann = pd.read_parquet(P / 'annual_flare_estimates.parquet')
    ann['Year'] = pd.to_numeric(ann.Year, errors='coerce')
    pos = {(i, int(y)): (float(a), float(o)) for i, y, a, o in zip(ann.id, ann.Year, pd.to_numeric(ann.lat, errors='coerce'), pd.to_numeric(ann.lon, errors='coerce')) if y == y}
    fld = pd.read_parquet(P / 'industrial_fields.parquet').drop_duplicates('Unit ID').set_index('Unit ID')
    cfg, out, mism = region_cfg(), {}, 0
    for f in sorted((EXPORT / 'cases').glob('*.json')):
        c = json.loads(f.read_text())
        gx, gy = map(int, re.match(r'(-?\d+)_(-?\d+)', c['cell_id']).groups())
        t = Transformer.from_crs(cfg[c['region']]['epsg'], 4326, always_xy=True)
        ring = [[round(v, 6) for v in t.transform(x * 1000, y * 1000)] for x, y in [(gx, gy), (gx + 1, gy), (gx + 1, gy + 1), (gx, gy + 1), (gx, gy)]]
        g = {'cell_polygon': ring}
        for key in ('any_historical_catalog', 'latest_catalog'):
            k = c[key]; ll = pos.get((k['catalog_id'], k['year']))
            rec = None
            if ll:
                rec = {'latitude': ll[0], 'longitude': ll[1], 'endpoint_pixel': None}
                # A line may be drawn only if the exported file really contains the pixel that the distance refers to.
                for i, q in enumerate(c['latest_pixels']):
                    if q['observed_utc'] == k['pixel_observed_utc'] and abs(haversine(q['latitude'], q['longitude'], *ll) - k['distance_m']) < 2:
                        rec['endpoint_pixel'] = i
            else:
                mism += 1
            g[key] = rec
        r = fld.loc[c['nearest_field']['id']]
        g['nearest_field'] = {'latitude': float(r['Latitude']), 'longitude': float(r['Longitude']), 'operator': None if pd.isna(r.get('Operator')) else str(r.get('Operator')), 'status': None if pd.isna(r.get('Status')) else str(r.get('Status'))}
        assert abs(haversine(c['latitude'], c['longitude'], float(r['Latitude']), float(r['Longitude'])) / 1000 - c['nearest_field']['distance_km']) < .02, c['case_id']
        out[c['case_id']] = g
    dump(CACHE / 'geometry.json', out)
    print('geometry', len(out), 'cases; catalog ids without coordinates:', mism)


# --- dated context rasters ------------------------------------------------------------------------------------------
GAS = {'no2': ('NO₂', 'mol/m²', 'Nitrogen dioxide tropospheric column', '5.5 × 3.5 km'), 'so2': ('SO₂', 'mol/m²', 'Sulphur dioxide column', '5.5 × 3.5 km'),
       'co': ('CO', 'mol/m²', 'Carbon monoxide column', '5.5 × 7 km'), 'ch4': ('CH₄', 'ppb', 'Methane dry-air column mixing ratio', '5.5 × 7 km')}


def render(c, src, gas_src, d, cov):
    """Previews, dates and coverage of one place's dated rasters. cov holds the valid and cloud shares of the Sentinel-2 crop."""
    import rasterio
    layers = {}
    d.mkdir(parents=True, exist_ok=True)
    m = json.loads((src / 's2.json').read_text())
    with rasterio.open(src / 's2.tif') as s:
        a = s.read(); b = s.bounds
        ok = a[7] > 0
        rgba = lambda bands: Image.fromarray(np.dstack([*bands, ok * 255]).astype('u1')).resize((1024, 1024), Image.LANCZOS)
        nat = [np.clip((a[i] - np.percentile(a[i][ok], .5)) / (np.percentile(a[i][ok], 99.3) - np.percentile(a[i][ok], .5)), 0, 1) ** .72 * 255 for i in (2, 1, 0)]
        rgba(nat).save(d / 's2_natural.webp', quality=84)
        swir = [np.clip((a[i] - lo) / (hi - lo), 0, 1) ** .85 * 255 for i, lo, hi in ((5, .05, .78), (4, .05, .82), (2, .02, .5))]
        rgba(swir).save(d / 's2_swir.webp', quality=86)
        # Descriptive imagery check. Fixed thresholds, never fed back into ranking.
        hot = (a[5] > .5) & (a[5] > a[4]) & ok
        lab, n = nd.label(nd.binary_dilation(hot)); clusters = []
        for i in range(1, n + 1):
            q = (lab == i) & hot; r_, c_ = np.argwhere(q).mean(0); lon, lat = s.xy(r_, c_)
            dist = min((haversine(lat, lon, p['latitude'], p['longitude']) for p in c['latest_pixels']), default=None)
            clusters.append({'latitude': round(lat, 6), 'longitude': round(lon, 6), 'raster_pixels': int(q.sum()), 'peak_b12_reflectance': round(float(a[5][q].max()), 2),
                             'distance_to_nearest_latest_pixel_m': None if dist is None else round(dist), 'distance_to_cell_center_m': round(haversine(lat, lon, c['latitude'], c['longitude']))})
        near = sorted([q for q in clusters if q['peak_b12_reflectance'] >= 1 and q['distance_to_cell_center_m'] <= 1000], key=lambda q: -q['raster_pixels'])
        rng = m['request_time_range']
    common = {'bounds': [b.left, b.bottom, b.right, b.top], 'window': [rng['from'][:10], rng['to'][:10]], 'retrieved_utc': m['retrieved_utc'], 'valid_fraction': cov['s2']['valid_mask_fraction'],
              'cloud_fraction': cov['s2'].get('cloud_shadow_snow_or_cloud_fraction_of_valid'), 'source': 'Copernicus Sentinel-2 L2A', 'resolution': 'about 15 m per raster pixel as cached (native 10–20 m)'}
    layers['s2_natural'] = {**common, 'label': 'Natural colour', 'bands': 'B04 / B03 / B02', 'note': 'Contrast stretched for display.'}
    layers['s2_swir'] = {**common, 'label': 'Shortwave infrared', 'bands': 'B12 / B11 / B04', 'note': 'Fixed stretch. Very bright orange means high shortwave-infrared signal: hot surfaces do this, and so can some reflective ones.'}
    for g, (sym, unit, desc, native) in GAS.items():
        p = gas_src / f's5p_{g}.tif'
        if not p.exists():
            continue
        gm = json.loads((gas_src / f's5p_{g}.json').read_text())
        with rasterio.open(p) as s:
            v, k = s.read(); b2 = s.bounds
        ok = (k > 0) & np.isfinite(v)
        if ok.any():
            lo, hi = [float(x) for x in np.percentile(v[ok], [2, 98])]
            t = np.clip((v - lo) / (hi - lo + 1e-30), 0, 1)[..., None]
            c0, c1, c2 = np.array([226, 232, 250.]), np.array([90, 128, 240.]), np.array([18, 30, 96.])
            col = np.where(t < .5, c0 + (c1 - c0) * t * 2, c1 + (c2 - c1) * (t - .5) * 2)
            im = np.zeros((*v.shape, 4), 'u1'); im[..., :3] = np.nan_to_num(col); im[..., 3] = ok * 255
            Image.fromarray(im).save(d / f's5p_{g}.png')
            stats = {'min': float(v[ok].min()), 'median': float(np.median(v[ok])), 'max': float(v[ok].max()), 'legend': [lo, (lo + hi) / 2, hi]}
        else:
            stats = None
        layers[f's5p_{g}'] = {'label': sym, 'description': desc, 'units': unit, 'bounds': [b2.left, b2.bottom, b2.right, b2.top], 'window': [gm['request_time_range']['from'][:10], gm['request_time_range']['to'][:10]],
                              'retrieved_utc': gm['retrieved_utc'], 'valid_fraction': float(ok.mean()), 'stats': stats, 'qa_min_percent': gm['qa_min_percent'], 'source': 'Copernicus Sentinel-5P TROPOMI L2',
                              'resolution': f'native footprint about {native}; shown on the cached 48 × 48 grid, nearest neighbour', 'note': 'Regional column above the ground. Not a site measurement or an emission rate.'}
    return {'layers': layers, 'swir_check': {'rule': 'Raster pixels with B12 reflectance above 0.5 and above B11, clustered; reported when the peak is at least 1.0 within 1 km of the cell center.',
                    'clusters_near_cell': near, 'candidates_in_scene': len(clusters),
                    'meaning': 'Descriptive check added by this app on the cached scene. Not part of the exported ranking, not source identification. One scene without a bright spot does not show that heat was absent.'}}


def context():
    out = {}
    for f in sorted((EXPORT / 'cases').glob('*.json')):
        c = json.loads(f.read_text())
        sc = c['satellite_context']
        if sc.get('status') != 'cached':
            continue
        cid, src = c['case_id'], (ROOT / sc['metadata_path']).parent
        out[cid] = render(c, src, src, CACHE / 'context' / cid, sc['validated_pixel_coverage'])
        print('context', cid, {k: round(v['valid_fraction'], 3) for k, v in out[cid]['layers'].items()})
    dump(CACHE / 'context.json', out)


def cams():
    import xarray as xr
    z = sorted((ROOT / 'data/raw/cams').glob('cams_forecast_*.zip'))[-1]
    with zipfile.ZipFile(z) as f:
        name = next(n for n in f.namelist() if n.endswith('.nc'))
        tmp = CACHE / 'cams_tmp.nc'; tmp.write_bytes(f.read(name))
    d = xr.open_dataset(tmp)
    lead = [int(v / np.timedelta64(1, 'h')) for v in d.forecast_period.values]
    out = {'product': 'CAMS global atmospheric composition forecast', 'initialized_utc': str(np.datetime_as_string(d.forecast_reference_time.values.ravel()[0], unit='s')) + 'Z',
           'region': 'permian', 'bbox': [float(d.longitude.min()), float(d.latitude.min()), float(d.longitude.max()), float(d.latitude.max())], 'grid': [int(d.sizes['latitude']), int(d.sizes['longitude'])],
           'lead_hours': lead, 'valid_utc': [str(np.datetime_as_string(v, unit='s')) + 'Z' for v in d.valid_time.values.ravel()], 'variables': {},
           'note': 'Model forecast of regional total columns. Not an observation, not used by the thermal ranking, not a site emission.'}
    for v in ('tc_ch4', 'tcno2', 'tcco', 'tcso2'):
        a = d[v].values.reshape(len(lead), -1)
        out['variables'][v] = {'label': d[v].attrs['long_name'], 'units': 'kg/m²', 'mean': [float(x) for x in a.mean(1)], 'min': [float(x) for x in a.min(1)], 'max': [float(x) for x in a.max(1)]}
    sp = np.hypot(d.u10.values, d.v10.values).reshape(len(lead), -1)
    out['variables']['wind'] = {'label': '10 m wind speed', 'units': 'm/s', 'mean': [float(x) for x in sp.mean(1)], 'min': [float(x) for x in sp.min(1)], 'max': [float(x) for x in sp.max(1)]}
    d.close(); tmp.unlink()
    dump(CACHE / 'cams.json', out); print('cams', out['initialized_utc'], lead)


# --- illustration ---------------------------------------------------------------------------------------------------
def reink(a, low, mid, high, mix=None):
    """Swap the blue printing ink of an illustration for another ink. Line work, paper and texture keep their own values."""
    blue = a[..., 2] - np.maximum(a[..., 0], a[..., 1])
    k = np.clip((blue - 8) / 46, 0, 1)[..., None]
    t = np.clip(a.max(-1) / 205, 0, 1)[..., None]
    ramp = lambda lo, md, hi: np.where(t < .62, np.array(lo) + (np.array(md, 'f4') - lo) * (t / .62), np.array(md) + (np.array(hi, 'f4') - md) * ((t - .62) / .38))
    ink_ = ramp(low, mid, high)
    if mix is not None:
        ink_ = ink_ * (1 - mix[0]) + ramp(*mix[1:]) * mix[0]
    return a * (1 - k) + ink_ * k


def art():
    """Convert original illustration masters (docs/art-masters) to web files: re-ink the blues, key the satellite out of flat green."""
    src = ROOT / 'docs/art-masters'
    for n in ('orbit', 'neuquen', 'permian'):
        im = Image.open(src / f'{n}-raw.jpg').convert('RGB')
        if n == 'orbit':
            a = np.asarray(im, 'f4'); h, w = a.shape[:2]; yy, xx = np.mgrid[0:h, 0:w] / np.array([h, w]).reshape(2, 1, 1)
            # Petrol teal in the open ocean, easing into vintage green around the continent and towards the reader.
            field = np.clip(1.15 - np.hypot((xx - .47) * 1.5, (yy - .72) * 1.25) * 1.75, 0, 1)[..., None]
            grey = (np.clip(1 - np.ptp(a, -1) / 60, 0, 1) * np.clip((a.mean(-1) - 40) / 60, 0, 1) * np.clip((215 - a.mean(-1)) / 60, 0, 1) * (yy > .34))[..., None]
            a = reink(a, (4, 20, 27), (17, 84, 92), (44, 134, 132), (field, (6, 24, 26), (40, 107, 91), (104, 163, 130)))
            a = a * (1 - grey) + a * np.array([1.1, .97, .75]) * grey  # The land and cloud shading print in warm sand instead of grey.
            im = Image.fromarray(np.clip(a, 0, 255).astype('u1'))
        im.resize((2400, round(im.height * 2400 / im.width)), Image.LANCZOS).save(ART / f'{n}.webp', quality=78, method=5)
    a = np.asarray(Image.open(src / 'satellite-raw.jpg').convert('RGB'), 'f4')
    green = a[..., 1] - np.maximum(a[..., 0], a[..., 2])
    alpha = np.clip(1 - (green - 18) / 70, 0, 1)
    lab, n = nd.label(alpha > .5); keep = np.argmax(nd.sum(alpha > .5, lab, range(1, n + 1))) + 1
    alpha *= nd.binary_dilation(lab == keep, iterations=2)
    rgb = a.copy(); rgb[..., 1] = np.minimum(a[..., 1], np.maximum(a[..., 0], a[..., 2]))
    # Solar panels in muted bronze over graphite, so the spacecraft never blends into the sea.
    rgb = np.clip(reink(rgb, (32, 27, 25), (124, 91, 58), (186, 146, 96)), 0, 255)
    im = Image.fromarray(np.dstack([rgb, alpha * 255]).astype('u1')); im = im.crop(im.getbbox())
    im.save(ART / 'satellite.webp', quality=88, method=5); print('art', im.size)


if __name__ == '__main__':
    steps = sys.argv[1:] or ['geometry', 'context', 'cams', 'story', 'art', 'tiles']
    for s in steps:
        {'geometry': geometry, 'context': context, 'cams': cams, 'story': story, 'tiles': tiles, 'art': art}[s]()
