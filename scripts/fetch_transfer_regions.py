"""Independent geographical evaluation only. Never include these observations in training."""
from pathlib import Path
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import csv,io,json,urllib.request,time
ROOT=Path(__file__).resolve().parents[1];key=next(x.split('=',1)[1].strip().strip('"').strip("'") for x in (ROOT/'.env').read_text().splitlines() if x.startswith('FIRMS_MAP_KEY='))
regions={'bakken':[-104,47,-102,49],'basra':[46,29,48.5,31.5],'niger_delta':[5,4,7,6]}
jobs=[]
for region,bbox in regions.items():
 for sensor in ['VIIRS_NOAA20_SP','VIIRS_NOAA21_SP']:
  d=date(2026,7,1);end=date(2026,9,30)
  while d<=end:
   n=min(5,(end-d).days+1);jobs.append((region,bbox,sensor,str(d),n));d+=timedelta(days=n)
def fetch(j):
 region,bbox,sensor,d,n=j;folder=ROOT/'data/raw/transfer_regions'/region;folder.mkdir(parents=True,exist_ok=True);p=folder/f'{sensor}_{d}_{n}d.csv'
 if p.exists():return True
 for _ in range(2):
  try:
   with urllib.request.urlopen(f'https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{sensor}/{",".join(map(str,bbox))}/{n}/{d}',timeout=60) as r:raw=r.read()
   reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
   if not {'latitude','longitude','acq_date','acq_time','frp'}.issubset(reader.fieldnames or []):raise ValueError('invalid CSV')
   p.write_bytes(raw);return True
  except Exception:time.sleep(1)
 return False
def quota():
 try:
  with urllib.request.urlopen(f'https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/?MAP_KEY={key}',timeout=15) as r:return int(json.load(r)['current_transactions'])
 except Exception:return None
done=[]
for i in range(0,len(jobs),10):
 while (count:=quota()) is None or count>=4300:print('Waiting for quota',count,flush=True);time.sleep(60)
 with ThreadPoolExecutor(max_workers=3) as pool:
  for j,ok in zip(jobs[i:i+10],pool.map(fetch,jobs[i:i+10])):done.append((j[0],j[2],j[3],ok))
 print(len(done),'/',len(jobs),'successful',sum(x[-1] for x in done),flush=True)
 (ROOT/'reports/transfer-download-progress.json').write_text(json.dumps({'total':len(jobs),'processed':len(done),'success':sum(x[-1] for x in done),'failed':[x for x in done if not x[-1]],'state':'running'},indent=2))
(ROOT/'reports/transfer-download-progress.json').write_text(json.dumps({'total':len(jobs),'processed':len(done),'success':sum(x[-1] for x in done),'failed':[x for x in done if not x[-1]],'state':'complete'},indent=2))
