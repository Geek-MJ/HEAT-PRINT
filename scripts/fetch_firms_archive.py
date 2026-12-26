"""Resume bounded, standard-quality FIRMS archive requests; no secrets in output."""
from datetime import date,timedelta
from pathlib import Path
import argparse, csv, subprocess, sys, time
root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(); p.add_argument('--start',required=True,type=date.fromisoformat); p.add_argument('--end',required=True,type=date.fromisoformat); args=p.parse_args()
if args.end < args.start: p.error('end precedes start')
current=args.start; done=0; total=((args.end-args.start).days+5)//5
while current<=args.end:
    n=min(5,(args.end-current).days+1)
    files=[root/'data/raw/firms'/f'VIIRS_NOAA{sat}_SP_{current}_{n}d.csv' for sat in (20,21)]
    if not all(f.exists() for f in files):
        proc=subprocess.run([sys.executable,str(root/'scripts/fetch_firms.py'),'--date',str(current),'--days',str(n)],cwd=root,capture_output=True,text=True)
        if proc.returncode:
            print(f'Batch starting {current} failed; resume after checking access. {proc.stderr.strip()}',flush=True); sys.exit(proc.returncode)
    for f in files:
        with f.open() as stream:
            rd=csv.DictReader(stream)
            if not {'latitude','longitude','acq_date','frp'}.issubset(rd.fieldnames or []): sys.exit(f'Invalid CSV: {f.name}')
    done+=1
    if done%5==0 or done==total: print(f'{done}/{total} batches validated through {current+timedelta(days=n-1)}',flush=True)
    current+=timedelta(days=n); time.sleep(.15)
print('Archive acquisition complete for requested date range',flush=True)
