"""Copy the small, redistributable part of this machine's real data into demo/, so a fresh clone runs without credentials.

Nothing is generated or edited here. Files are copied byte for byte. The two summaries (coverage, retrieval) replace source files that stay private.
Left out: raw NASA files, raw Copernicus arrays, model weights, and the World Bank bulk layer (scripts/fetch_flare_layer.py gets it).

    .venv-app/bin/python scripts/build_demo.py
"""
from pathlib import Path
from zipfile import ZipFile, ZipInfo
import hashlib, json, os, re, shutil, sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if os.environ.get('HEATPRINT_DATA') == 'demo':
    sys.exit('Run this against the working data, not the demo copy.')
from server import snapshot as S
from server.validate import coverage

NAME, OUT = S.active_name(), ROOT / 'demo.part'


def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst) if src.is_dir() else shutil.copyfile(src, dst)


def dump(p, d):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d, indent=1) + '\n')


def pack_tiles(source, archive):
    """Store deterministic paths and timestamps. WebP is already compressed."""
    with ZipFile(archive, "x") as tiles:
        for tile in sorted(source.glob("*/*/*.webp")):
            name = tile.relative_to(source).as_posix()
            tiles.writestr(ZipInfo(name), tile.read_bytes())
        if not tiles.namelist():
            raise ValueError("No map tiles found")


def main():
    if S.IS_DEMO:
        sys.exit('There is no working data on this machine to copy.')
    if OUT.exists():
        sys.exit('demo.part is left over from an interrupted run. Remove it and try again.')
    snap = S.load(NAME)  # Refuses an export that fails validation.
    boxes = {k: v['bbox'] for k, v in snap.regions.items()}
    P = OUT / 'processed'
    copy(S.EXPORT, P / 'investigation_export')
    for n in ('context', 'context.json', 'geometry.json', 'cams.json'):
        copy(S.CACHE / n, P / 'app_cache' / n)
    pack_tiles(S.CACHE / 'ink', P / 'app_cache/ink.zip')
    copy(S.PROCESSED / 'map_industrial_fields.geojson', P / 'map_industrial_fields.geojson')
    dump(P / 'app_cache/coverage.json', coverage(S.BUNDLED_RAW, boxes))
    dump(P / 'app_cache/retrieval.json', {'retrieved_utc': S.load('bundled').retrieval['retrieved_utc']})
    if NAME != 'bundled':
        export, cache, raw = S.places(NAME); d = OUT / 'snapshots' / NAME
        copy(export, d / 'export'); copy(cache, d / 'cache'); copy(export.parent / 'manifest.json', d / 'manifest.json')
        dump(d / 'cache/coverage.json', coverage(raw, boxes))
        for p in sorted((S.APP / 'evidence' / NAME).glob('*/result.json')):
            if json.loads(p.read_text()).get('status') == 'available':
                copy(p.parent, OUT / 'evidence' / NAME / p.parent.name)
    dump(OUT / 'active.json', {'name': NAME})
    files = sorted(p for p in OUT.rglob('*') if p.is_file() and p.name != '.DS_Store')
    for p in files:
        if p.suffix in ('.json', '.geojson', '.md') and re.search(r'/Users/|/home/|MAP_KEY=|client_secret', p.read_text(), re.I):
            sys.exit(f'Private text found in {p.relative_to(OUT)}. Nothing was replaced.')
    dump(OUT / 'files.json', {'snapshot': NAME, 'observed': snap.summary['origin_date'], 'retrieved_utc': snap.retrieval['retrieved_utc'], 'sha256': {str(p.relative_to(OUT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}})
    demo = ROOT / 'demo'
    if (demo / 'ATTRIBUTION.md').exists():
        shutil.copyfile(demo / 'ATTRIBUTION.md', OUT / 'ATTRIBUTION.md')
    if demo.exists():
        shutil.rmtree(demo)
    OUT.rename(demo)
    print(f"demo/: {len(files):,} files, {sum(p.stat().st_size for p in demo.rglob('*') if p.is_file()) / 1e6:.1f} MB, snapshot {NAME}")


if __name__ == '__main__':
    main()
