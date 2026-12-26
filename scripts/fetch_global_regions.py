"""Quota-aware acquisition; no invented observations, no keys logged."""
from pathlib import Path
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import csv,io,json,urllib.request,time
ROOT=Path(__file__).resolve().parents[1]
cfg=json.loads((ROOT/'scripts/global_regions.json').read_text())
key=next(x.split('=',1)[1].strip().strip('"').strip("'") for x in (ROOT/'.env').read_text().splitlines() if x.startswith('FIRMS_MAP_KEY='))
jobs=[]
for group,windows in [('train',cfg['train_windows']),('fresh_holdout',cfg['holdout_windows'])]:
 for name,region in cfg[group].items():
  for start,end in windows:
   d=date.fromisoformat(start);last=date.fromisoformat(end)
   while d<=last:
    n=min(5,(last-d).days+1)
    for sensor in cfg['sensors']:jobs.append((group,name,region['bbox'],sensor,str(d),n))
    d+=timedelta(days=n)
def fetch(j):
 group,region,bbox,sensor,d,n=j
 folder=ROOT/'data/raw/global_regions'/group/region;folder.mkdir(parents=True,exist_ok=True)
 p=folder/f'{sensor}_{d}_{n}d.csv'
 if p.exists():return True
 for _ in range(2):
  try:
   with urllib.request.urlopen(f'https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{sensor}/{",".join(map(str,bbox))}/{n}/{d}',timeout=60) as r:raw=r.read()
   reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
   if not {'latitude','longitude','acq_date','acq_time','frp'}.issubset(reader.fieldnames or []):raise ValueError('invalid CSV')
   tmp=p.with_suffix('.tmp');tmp.write_bytes(raw);tmp.replace(p);return True
  except Exception:time.sleep(2)
 return False
def quota():
 try:
  with urllib.request.urlopen(f'https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/?MAP_KEY={key}',timeout=15) as r:return int(json.load(r)['current_transactions'])
 except Exception:return None
def write(state):
 report={'state':state,'total':len(jobs),'processed':len(done),'success':sum(x[-1] for x in done),'by_region':{name:{'successful':sum(x[1]==name and x[-1] for x in done),'expected':sum(j[1]==name for j in jobs)} for name in [*cfg['train'],*cfg['fresh_holdout']]},'failed':[x for x in done if not x[-1]]}
 p=ROOT/'reports/global-region-download.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(report,indent=2));tmp.replace(p)
done=[];write('running')
for i in range(0,len(jobs),10):
 while (count:=quota()) is None or count>=4300:
  print('Waiting for quota',count,flush=True);time.sleep(60)
 with ThreadPoolExecutor(max_workers=3) as pool:
  for j,ok in zip(jobs[i:i+10],pool.map(fetch,jobs[i:i+10])):done.append((j[0],j[1],j[3],j[4],ok))
 write('running');print(len(done),'/',len(jobs),'successful',sum(x[-1] for x in done),flush=True)
write('complete' if all(x[-1] for x in done) else 'incomplete')
