"""Download an independent, same-day SNPP channel using the same boxes and dates.
This is never an outcome or a substitute for missing NOAA data.
"""
import acquire
from pathlib import Path
import csv, io
from datetime import date,timedelta
from acquire import ROOT, HERE, CFG, REQUIRED

def check(raw,job):
    _,_,sensor,start,n=job
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not REQUIRED.issubset(reader.fieldnames or []):
        raise ValueError('bad schema')
    end=str(date.fromisoformat(start)+timedelta(days=n))
    for row in reader:
        if not (start<=row['acq_date']<end and row['satellite'] in ['N','SNPP','S-NPP']):
            raise ValueError('window/satellite mismatch')

def auxiliary_jobs():
    for job in acquire.windows():
        if job[2]=='VIIRS_NOAA20_SP':
            yield (job[0],job[1],'VIIRS_SNPP_SP',job[3],job[4])

if __name__=='__main__':
    acquire.SENSORS=('VIIRS_SNPP_SP',)
    acquire.OUT=ROOT/'data/raw/risk_v2_aux'
    acquire.REPORT=ROOT/'reports/risk_v2/aux'
    acquire.validate=check
    acquire.main()
