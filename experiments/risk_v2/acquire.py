"""Acquire public FIRMS data through the project key. Reuse verified local bytes."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import csv, io, json, hashlib, time, urllib.request, os

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'data/raw/risk_v2'
REPORT = ROOT / 'reports/risk_v2'
CFG = json.loads((HERE/'protocol.json').read_text())
SENSORS = ('VIIRS_NOAA20_SP','VIIRS_NOAA21_SP')
HOST = 'https://firms.modaps.eosdis.nasa.gov'
REQUIRED = {'latitude','longitude','frp','satellite','acq_date','acq_time','scan','track','daynight','bright_ti4','bright_ti5','confidence'}

def windows():
    for region,(role,box,epsg,start,end) in CFG['downloads'].items():
        d,last = date.fromisoformat(start),date.fromisoformat(end)
        while d<=last:
            n=min(5,(last-d).days+1)
            for sensor in SENSORS:
                yield region,box,sensor,str(d),n
            d+=timedelta(days=n)

def path(job):
    name,_,sensor,start,n=job
    return OUT/name/f'{sensor}_{start}_{n}d.csv'

def validate(raw,job):
    name,box,sensor,start,n=job
    rows=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not REQUIRED.issubset(rows.fieldnames or []):
        raise ValueError('bad schema')
    end=str(date.fromisoformat(start)+timedelta(days=n))
    for row in rows:
        if not (start<=row['acq_date']<end and row['satellite']=='N'+sensor[10:12]):
            raise ValueError('window/satellite mismatch')

def main():
    key=os.environ.get('FIRMS_MAP_KEY') or next(line.split('=',1)[1].strip().strip('"').strip("'") for line in (ROOT/'.env').read_text().splitlines() if line.startswith('FIRMS_MAP_KEY='))
    def quota():
        try:
            with urllib.request.urlopen(HOST+'/mapserver/mapkey_status/?MAP_KEY='+key,timeout=12) as res:
                q=json.load(res)
            return int(q['transaction_limit'])-int(q['current_transactions'])
        except Exception:
            return 0
    def get(job):
        name,box,sensor,start,n=job
        f=path(job)
        f.parent.mkdir(parents=True,exist_ok=True)
        for t in range(3):
            try:
                if f.exists():
                    b=f.read_bytes()
                else:
                    url=f'{HOST}/api/area/csv/{key}/{sensor}/{",".join(map(str,box))}/{n}/{start}'
                    with urllib.request.urlopen(url,timeout=35) as res:
                        b=res.read()
                validate(b,job)
                if not f.exists():
                    tmp=f.with_suffix('.part')
                    tmp.write_bytes(b)
                    tmp.replace(f)
                return dict(path=str(f.relative_to(ROOT)),sha256=hashlib.sha256(b).hexdigest())
            except Exception as e:
                reason=type(e).__name__
                if isinstance(e, ValueError) and str(e) in ['bad schema','window/satellite mismatch']:
                    reason=str(e)
                time.sleep(t+1)
        return dict(path=str(f.relative_to(ROOT)),error=reason)
    jobs=list(windows())
    REPORT.mkdir(exist_ok=True,parents=True)
    records=[]
    print('FIRMS standard-product windows',len(jobs),flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i in range(0,len(jobs),15):
            for _ in range(16):
                if all(path(j).exists() for j in jobs[i:i+15]) or quota()>=600:
                    break
                print('Pausing for FIRMS quota',flush=True)
                time.sleep(45)
            else:
                raise SystemExit('FIRMS quota unavailable. Run acquire.py to resume.')
            records.extend(pool.map(get,jobs[i:i+15]))
            failures=[x for x in records if 'error' in x]
            data=dict(checked_at=datetime.now(timezone.utc).isoformat(),expected=len(jobs),processed=len(records),
                      failures=failures,files=records,provider=HOST,protocol_sha256=hashlib.sha256((HERE/'protocol.json').read_bytes()).hexdigest())
            temp=REPORT/'manifest.tmp'
            temp.write_text(json.dumps(data,indent=2)+'\n')
            temp.replace(REPORT/'manifest.json')
            print(len(records),'/',len(jobs), 'failures',len(failures), failures[:1],flush=True)
            if len(failures)>=8:
                raise SystemExit('Source validation failed, stopping early')
    if failures:
        raise SystemExit('Incomplete source windows. Retry acquisition before evaluation.')

if __name__=='__main__':
    main()
