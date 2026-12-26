"""Archived forecast initialization and +24h lead; avoid using later observations as prediction features."""
from pathlib import Path
import argparse,json,datetime,zipfile,cdsapi,sys
ROOT=Path(__file__).resolve().parents[1];p=argparse.ArgumentParser();p.add_argument('--start',required=True);p.add_argument('--end',required=True);a=p.parse_args();conf=dict(x.split('=',1) for x in (ROOT/'.env').read_text().splitlines() if '=' in x and not x.startswith('#'));token=conf['CAMS_ADS_TOKEN'];out=ROOT/'data/raw/cams/issued_history';out.mkdir(exist_ok=True)
req={'variable':['total_column_nitrogen_dioxide','total_column_carbon_monoxide','total_column_sulphur_dioxide','total_column_methane','10m_u_component_of_wind','10m_v_component_of_wind'],'date':f'{a.start}/{a.end}','time':['12:00'],'leadtime_hour':['0','24'],'type':['forecast'],'data_format':'netcdf_zip','area':[33,-104,31,-102]}
dataset='cams-global-atmospheric-composition-forecasts';dest=out/f'issued_{a.start}_{a.end}.zip';part=dest.with_suffix('.part')
if dest.exists():sys.exit(0)
try:
 print('Archived forecast request',a.start,a.end,flush=True);cdsapi.Client(url='https://ads.atmosphere.copernicus.eu/api',key=token,quiet=True,debug=False,timeout=60).retrieve(dataset,req,str(part))
 if not zipfile.is_zipfile(part):raise ValueError('Not ZIP')
 with zipfile.ZipFile(part) as z:
  if z.testzip():raise ValueError('ZIP corruption')
  print('Archive entries',z.namelist(),flush=True)
 part.replace(dest);dest.with_suffix('.json').write_text(json.dumps({'dataset':dataset,'request':req,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'kind':'archived_issued_forecast','note':'Use only 12UTC origin day initialization and +24h lead; no later forecast runs.'},indent=2)+'\n');print('Saved',dest.name,dest.stat().st_size,flush=True)
except Exception as e:print('Request error',str(e).replace(token,'[REDACTED]')[:1200],flush=True);sys.exit(1)
