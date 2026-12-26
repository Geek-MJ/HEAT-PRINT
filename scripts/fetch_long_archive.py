"""Fetch all missing standard archive windows for the same two operational sensors. No secrets in logs."""
from pathlib import Path
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import urllib.request, csv, io, json, os, time
ROOT=Path(__file__).resolve().parents[1]; out=ROOT/'data/raw/firms_extension';out.mkdir(exist_ok=True)
key=os.environ.get('FIRMS_MAP_KEY') or next(x.split('=',1)[1].strip().strip('"').strip("'") for x in (ROOT/'.env').read_text().splitlines() if x.startswith('FIRMS_MAP_KEY='))
windows=[]
for sensor,start,end in [('VIIRS_NOAA20_SP',date(2018,4,1),date(2023,12,31)),('VIIRS_NOAA21_SP',date(2023,3,1),date(2023,12,31)),('VIIRS_NOAA20_SP',date(2026,4,1),date(2026,9,30)),('VIIRS_NOAA21_SP',date(2026,4,1),date(2026,9,30)),('VIIRS_SNPP_SP',date(2012,1,20),date(2026,9,30))]:
 while start<=end:
  n=min(5,(end-start).days+1);windows.append((sensor,str(start),n));start+=timedelta(days=n)
def fetch(w):
 sensor,d,n=w; dest=(ROOT/'data/raw/firms_snpp') if sensor.startswith('VIIRS_SNPP') else out;dest.mkdir(exist_ok=True);p=dest/f'{sensor}_{d}_{n}d.csv'
 if p.exists():return (w,True,'cached')
 for i in range(2):
  try:
   url=f'https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{sensor}/-104,31,-102,33/{n}/{d}'
   with urllib.request.urlopen(url,timeout=60) as r:raw=r.read()
   reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
   if not {'latitude','longitude','acq_date','acq_time','frp'}.issubset(reader.fieldnames or []):raise ValueError('invalid CSV header')
   p.write_bytes(raw);return (w,True,'downloaded')
  except Exception as e:
   error=type(e).__name__;time.sleep(1)
 return (w,False,error)
results=[]
# Preserve existing files; quota-aware dispatch. NASA area calls can consume multiple transactions.
def status():
 try:
  with urllib.request.urlopen(f'https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/?MAP_KEY={key}',timeout=30) as r:return int(json.load(r)['current_transactions'])
 except Exception:return None
pending=[]
for w in windows:
 sensor,d,n=w;dest=(ROOT/'data/raw/firms_snpp') if sensor.startswith('VIIRS_SNPP') else out
 if (dest/f'{sensor}_{d}_{n}d.csv').exists():results.append((w,True,'cached'))
 else:pending.append(w)
print('Cached',len(results),'remaining',len(pending),flush=True)
for i in range(0,len(pending),10):
 while True:
  count=status()
  if count is not None and count<4600:break
  print('Waiting for NASA quota reset; current transactions',count,flush=True);time.sleep(60)
 with ThreadPoolExecutor(max_workers=3) as pool:
  batch=list(pool.map(fetch,pending[i:i+10]));results.extend(batch)
 print(len(results),'/',len(windows),'successful',sum(x[1] for x in results),'quota',count,flush=True)
 (ROOT/'reports/long-archive-download-progress.json').write_text(json.dumps({'windows':len(windows),'processed':len(results),'successful':sum(x[1] for x in results),'failed':[w for w in results if not w[1]],'state':'running'},indent=2)+'\n')
(ROOT/'reports/long-archive-download.json').write_text(json.dumps({'windows':len(windows),'successful':sum(x[1] for x in results),'failed':[w for w in results if not w[1]],'sensor_ranges':{'NOAA20':'2018-04-01 through 2026-09-30','NOAA21':'2023-03-01 through 2026-09-30','SNPP':'2012-01-20 through 2026-09-30'},'note':'Existing 2024–Mar 2026 standard NOAA products from earlier collection, Apr–Sep 2026 reserved as final untouched test.'},indent=2)+'\n');print('Download complete',sum(x[1] for x in results),'/',len(windows),flush=True)
