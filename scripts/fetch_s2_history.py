from pathlib import Path
import subprocess,sys,json,datetime
ROOT=Path(__file__).resolve().parents[1];r=ROOT/'reports/s2-history-progress.json';done=[]
for year in range(2026,2016,-1):
 start=f'{year}-01-01';end=f'{year+1}-01-01' if year<2026 else '2026-12-01';p=ROOT/'data/raw/copernicus/s2_history'/f's2_monthly_{start}_{end}.json'
 ok=p.exists() or subprocess.run([sys.executable,str(ROOT/'scripts/fetch_s2_monthly_context.py'),'--start',start,'--end',end]).returncode==0
 done.append({'year':year,'success':ok});r.write_text(json.dumps({'total':10,'completed':sum(x['success'] for x in done),'last':done[-1],'state':'running' if ok else 'stopped_on_error'},indent=2)+'\n')
 if not ok:break
else:r.write_text(json.dumps({'total':10,'completed':len(done),'state':'complete'},indent=2)+'\n')
