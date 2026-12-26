"""Get the World Bank annual flare map layer that the demo copy leaves out. Standard library only.

The per-flare workbook has no explicit licence on its page, so it is downloaded from the World Bank by each user
instead of being redistributed here. Without it the app still runs: the map layer and the world dots are simply absent.

    python3 scripts/fetch_flare_layer.py                 download, then build the layer
    python3 scripts/fetch_flare_layer.py --file X.xlsx   build it from a workbook you already have
"""
from pathlib import Path
import argparse, json, re, sys, tempfile, urllib.request, zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
URL = 'https://thedocs.worldbank.org/en/doc/b34e0c054bb3fe3695e70154c28eef3f-0400072026/related/Flare-Volume-Estimates-by-individual-Flare-Location-2012-2025.xlsx'
SHEET, COLUMNS = 'Dashboard_file', ('id', 'Year', 'Country', 'Flaring Vol (million m3)', 'lat', 'lon')
N = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
RID = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'


def rows(path):
    with zipfile.ZipFile(path) as z:
        rid = next(s.get(RID) for s in ET.fromstring(z.read('xl/workbook.xml')).iter(N + 'sheet') if s.get('name') == SHEET)
        target = next(r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')) if r.get('Id') == rid)
        strings = [''.join(t.text or '' for t in si.iter(N + 't')) for si in ET.fromstring(z.read('xl/sharedStrings.xml'))] if 'xl/sharedStrings.xml' in z.namelist() else []
        with z.open('xl/' + target.lstrip('/').removeprefix('xl/')) as f:
            for _, el in ET.iterparse(f):
                if el.tag != N + 'row':
                    continue
                out = {}
                for c in el:
                    v = c.find(N + 'v')
                    text = ''.join(t.text or '' for t in c.iter(N + 't')) if c.get('t') == 'inlineStr' else None if v is None else v.text
                    out[re.match('[A-Z]+', c.get('r'))[0]] = strings[int(text)] if c.get('t') == 's' and text is not None else text
                el.clear()
                yield out


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def layer(path):
    it = rows(path)
    head = {v: k for k, v in next(it).items()}
    missing = [c for c in COLUMNS if c not in head]
    if missing:
        raise SystemExit('The workbook has changed. Missing columns: ' + ', '.join(missing))
    got = [[r.get(head[c]) for c in COLUMNS] for r in it]
    year = max(y for y in (number(r[1]) for r in got) if y)
    feats = []
    for i, y, country, vol, lat, lon in got:
        lat, lon = number(lat), number(lon)
        if number(y) == year and lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180:
            feats.append({'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [round(lon, 8), round(lat, 8)]}, 'properties': {'id': i, 'Year': int(year), 'Country': country, 'Flaring Vol (million m3)': number(vol)}})
    return {'type': 'FeatureCollection', 'features': feats}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--file', type=Path); a.add_argument('--out', type=Path)
    a = a.parse_args()
    if a.out is None:
        from server.snapshot import PROCESSED
        a.out = PROCESSED / 'map_annual_flare_latest.geojson'
        if a.out.exists():
            return print('The flare layer is already here.')
    with tempfile.TemporaryDirectory() as d:
        src = a.file
        if src is None:
            src = Path(d) / 'flares.xlsx'
            print('Downloading the World Bank flare workbook', flush=True)
            with urllib.request.urlopen(urllib.request.Request(URL, headers={'User-Agent': 'HEATPRINT'}), timeout=60) as r, src.open('wb') as f:
                while b := r.read(1 << 20):
                    f.write(b)
        g = layer(src)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.out.with_suffix('.part'); tmp.write_text(json.dumps(g, separators=(',', ':'))); tmp.replace(a.out)
    print(f"{len(g['features']):,} flare records written")


if __name__ == '__main__':
    main()
