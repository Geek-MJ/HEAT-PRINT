"""Sequential bounded archive requests. Stop on access/quota error; resume existing files."""
from pathlib import Path
from datetime import date,timedelta
import argparse,calendar,subprocess,sys,json,time
ROOT=Path(__file__).resolve().parents[1];p=argparse.ArgumentParser();p.add_argument('source',choices=['cams','s5p']);a=p.parse_args();jobs=[]
if a.source=='cams':
 # EAC4 official coverage until 2025. Quarterly chunks, newest years first. Reanalysis only.
 for year in range(2025,2011,-1):
  for month in [1,4,7,10]:
   endmonth=month+2;start=date(year,month,1);end=date(year,endmonth,calendar.monthrange(year,endmonth)[1]);jobs.append((start,end,None))
else:
 # S5P daily aggregate per gas; prioritize newest years. Month boundaries, end exclusive.
 for year in range(2026,2017,-1):
  for month in range(1,13):
   start=date(year,month,1);end=date(year+1,1,1) if month==12 else date(year,month+1,1)
   if start>=date(2026,12,24):continue
   end=min(end,date(2026,12,24))
   for gas in ['NO2','CO','SO2','CH4']:jobs.append((start,end,gas))
report=ROOT/'reports'/f'{a.source}-history-progress.json';done=[]
for i,(start,end,gas) in enumerate(jobs):
 if a.source=='cams':
  target=ROOT/'data/raw/cams/reanalysis'/f'eac4_{start}_{end}.zip';cmd=[sys.executable,str(ROOT/'scripts/fetch_cams_reanalysis.py'),'--start',str(start),'--end',str(end)]
 else:
  target=ROOT/'data/raw/copernicus/history'/f'{gas.lower()}_{start}_{end}.json';cmd=[sys.executable,str(ROOT/'scripts/fetch_s5p_stats.py'),'--start',str(start),'--end',str(end),'--gas',gas]
 if target.exists():ok=True
 else:
  print('Request',i+1,'/',len(jobs),a.source,start,end,gas or '',flush=True);ok=subprocess.run(cmd).returncode==0
 done.append({'start':str(start),'end':str(end),'gas':gas,'success':ok})
 report.write_text(json.dumps({'source':a.source,'total':len(jobs),'completed':sum(x['success'] for x in done),'last':done[-1],'state':'running' if ok else 'stopped_on_error'},indent=2)+'\n')
 if not ok:print('Stopped on failed request; inspect and resume rather than repeatedly retry.',flush=True);break
 time.sleep(.5)
else:report.write_text(json.dumps({'source':a.source,'total':len(jobs),'completed':len(jobs),'state':'complete'},indent=2)+'\n')
