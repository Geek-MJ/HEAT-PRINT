"""Fetch pre-specified expansion and novel independent test period; no model fit here."""
from pathlib import Path
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import subprocess,sys,json
ROOT=Path(__file__).resolve().parents[1]; out=ROOT/'data/raw/firms_extension';out.mkdir(exist_ok=True)
windows=[]
for start,end in [(date(2024,1,1),date(2024,11,30)),(date(2026,1,1),date(2026,3,31))]:
 while start<=end:
  days=min(5,(end-start).days+1);windows.append((str(start),days));start+=timedelta(days=days)
def fetch(w):
 d,n=w;existing=[out/f'{sensor}_SP_{d}_{n}d.csv' for sensor in ['VIIRS_NOAA20','VIIRS_NOAA21']]
 if all(p.exists() for p in existing):return (d,n,True)
 for i in range(2):
  p=subprocess.run([sys.executable,str(ROOT/'scripts/fetch_firms.py'),'--date',d,'--days',str(n),'--output-dir','data/raw/firms_extension'],capture_output=True,text=True)
  if p.returncode==0:return (d,n,True)
 return (d,n,False)
results=[]
with ThreadPoolExecutor(max_workers=3) as pool:
 for w in pool.map(fetch,windows):
  results.append(w)
  if len(results)%10==0 or not w[2]: print(len(results),'/',len(windows),'complete',sum(x[2] for x in results),'successful; latest',w,flush=True)
(ROOT/'reports/model-extension-download.json').write_text(json.dumps({'windows':len(windows),'successful':sum(x[2] for x in results),'failed':[w for w in results if not w[2]],'ranges':['2024-01-01 to 2024-11-30','2026-01-01 to 2026-03-31']},indent=2)+'\n')
print('Download complete:',sum(x[2] for x in results),'/',len(windows),flush=True)
