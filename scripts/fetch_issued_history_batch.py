from pathlib import Path
from datetime import date
import calendar,subprocess,sys,json,time
ROOT=Path(__file__).resolve().parents[1];r=ROOT/'reports/cams-issued-history-progress.json';jobs=[]
for year in range(2026,2014,-1):
 for month in (1,4,7,10):
  start=date(year,month,1);end=date(year,month+2,calendar.monthrange(year,month+2)[1]);end=min(end,date(2026,12,23));jobs.append((start,end))
done=[]
for start,end in jobs:
 target=ROOT/'data/raw/cams/issued_history'/f'issued_{start}_{end}.zip';ok=target.exists() or subprocess.run([sys.executable,str(ROOT/'scripts/fetch_cams_issue_history.py'),'--start',str(start),'--end',str(end)]).returncode==0
 done.append({'start':str(start),'end':str(end),'success':ok});r.write_text(json.dumps({'total':len(jobs),'completed':sum(x['success'] for x in done),'last':done[-1],'state':'running' if ok else 'stopped_on_error'},indent=2)+'\n')
 if not ok:break
 time.sleep(1)
else:r.write_text(json.dumps({'total':len(jobs),'completed':len(done),'state':'complete'},indent=2)+'\n')
