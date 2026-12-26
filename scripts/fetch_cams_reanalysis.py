"""Bounded historical CAMS EAC4 regional reanalysis; retrospective context, not as-of forecasts."""
from pathlib import Path
import argparse, datetime,json,sys,zipfile,cdsapi
ROOT=Path(__file__).resolve().parents[1];p=argparse.ArgumentParser();p.add_argument('--start',required=True);p.add_argument('--end',required=True);a=p.parse_args()
conf=dict(x.split('=',1) for x in (ROOT/'.env').read_text().splitlines() if '=' in x and not x.startswith('#'));token=conf['CAMS_ADS_TOKEN'];dataset='cams-global-reanalysis-eac4';out=ROOT/'data/raw/cams/reanalysis';out.mkdir(parents=True,exist_ok=True)
req={'variable':['10m_u_component_of_wind','10m_v_component_of_wind','2m_temperature','2m_dewpoint_temperature','total_column_carbon_monoxide','total_column_nitrogen_dioxide','total_column_sulphur_dioxide','total_column_methane'],'date':f'{a.start}/{a.end}','time':['00:00','12:00'],'data_format':'netcdf_zip','area':[33,-104,31,-102]}
p=out/f'eac4_{a.start}_{a.end}.zip';part=p.with_suffix('.part')
if p.exists():sys.exit(0)
try:
 print('Submitting EAC4 regional history',a.start,a.end,flush=True)
 cdsapi.Client(url='https://ads.atmosphere.copernicus.eu/api',key=token,quiet=True,debug=False,timeout=60).retrieve(dataset,req,str(part))
 if not zipfile.is_zipfile(part):raise ValueError('Not ZIP')
 with zipfile.ZipFile(part) as z:
  if z.testzip():raise ValueError('ZIP integrity failure')
  print('Archive entries',z.namelist(),flush=True)
 part.replace(p);p.with_suffix('.json').write_text(json.dumps({'dataset':dataset,'request':req,'kind':'retrospective_reanalysis','retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'note':'Regional reanalysis not issue-time forecast; not a validated operational predictor.'},indent=2)+'\n');print('Saved',p.name,p.stat().st_size,flush=True)
except Exception as e:print('Request error:',str(e).replace(token,'[REDACTED]')[:1200],flush=True);sys.exit(1)
