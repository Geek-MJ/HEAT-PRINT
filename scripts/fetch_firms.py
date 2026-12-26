"""Fetch real FIRMS CSVs for the pilot region; never log API credentials."""
import argparse, csv, io, os, sys, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--date', help='YYYY-MM-DD; if supplied, use standard archive data')
parser.add_argument('--output-dir', default='data/raw/firms', help='Relative destination for raw files')
parser.add_argument('--near-real-time', action='store_true', help='Use NRT product even when date is supplied')
parser.add_argument('--days', type=int, default=3, choices=range(1,6))
a=parser.parse_args()
key=os.environ.get('FIRMS_MAP_KEY','').strip()
if not key and (ROOT/'.env').exists():
    for line in (ROOT/'.env').read_text().splitlines():
        if line.startswith('FIRMS_MAP_KEY='):
            key=line.split('=',1)[1].strip().strip('"').strip("'")
if not key:
    sys.exit('Set FIRMS_MAP_KEY in the local .env file before running.')
from datetime import date
if a.date:
    try: date.fromisoformat(a.date)
    except ValueError: sys.exit('Invalid date: use YYYY-MM-DD.')
for sensor in ('VIIRS_NOAA20','VIIRS_NOAA21'):
    source=sensor+('_SP' if a.date and not a.near_real_time else '_NRT')
    url=f'https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{source}/-104,31,-102,33/{a.days}' + ('/'+a.date if a.date else '')
    try:
        with urllib.request.urlopen(url,timeout=60) as response: raw=response.read()
        reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        if not {'latitude','longitude','acq_date','acq_time','frp'}.issubset(reader.fieldnames or []):
            sys.exit(f'{source}: response not a valid FIRMS CSV; check key and source availability.')
        rows=list(reader)
    except Exception as e:
        sys.exit(f'{source}: request failed ({type(e).__name__}); check connectivity and access.')
    p=ROOT/a.output_dir/f'{source}_{a.date or date.today().isoformat()}_{a.days}d.csv'; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(raw)
    print(f'{source}: {len(rows)} detection rows; saved {p.relative_to(ROOT)}')
