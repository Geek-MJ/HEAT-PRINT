"""Retrieve bounded CAMS composition forecasts; credentials read from local .env only."""
from pathlib import Path
import argparse, datetime, json, zipfile, sys
import cdsapi
root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(); p.add_argument('--date',type=datetime.date.fromisoformat,required=True); p.add_argument('--cycle',choices=['00:00','12:00'],default='00:00'); a=p.parse_args()
conf=dict(x.split('=',1) for x in (root/'.env').read_text().splitlines() if '=' in x and not x.startswith('#')); token=conf.get('CAMS_ADS_TOKEN','')
if not token:sys.exit('CAMS_ADS_TOKEN absent')
url='https://ads.atmosphere.copernicus.eu/api'; dataset='cams-global-atmospheric-composition-forecasts'
request={'variable':['total_column_methane','total_column_nitrogen_dioxide','total_column_carbon_monoxide','total_column_sulphur_dioxide','10m_u_component_of_wind','10m_v_component_of_wind'],'date':f'{a.date}/{a.date}','time':[a.cycle],'leadtime_hour':['0','24','48','72','96','120'],'type':['forecast'],'data_format':'netcdf_zip','area':[33,-104,31,-102]}
out=root/'data/raw/cams';out.mkdir(parents=True,exist_ok=True); stem=f'cams_forecast_{a.date}_{a.cycle.replace(":","")}_5d'; path=out/(stem+'.zip'); part=out/(stem+'.zip.part')
try:
    client=cdsapi.Client(url=url,key=token,quiet=True,debug=False,timeout=60)
    print('Submitting bounded forecast request:',a.date,a.cycle,'UTC',flush=True)
    client.retrieve(dataset,request,str(part))
    if not zipfile.is_zipfile(part):sys.exit('Downloaded response is not a ZIP; inspect format before using.')
    with zipfile.ZipFile(part) as z:
        names=z.namelist(); print('NetCDF archive entries:',names,flush=True)
        if z.testzip() is not None:sys.exit('ZIP integrity failure')
    part.replace(path)
except Exception as exc:
    message=str(exc).replace(token,'[REDACTED]');print('CAMS request failed:',message[:1500],flush=True);sys.exit(1)
(out/(stem+'.json')).write_text(json.dumps({'source_url':url,'dataset':dataset,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'request':request,'forecast_initialization_utc':str(a.date)+'T'+a.cycle+':00Z','kind':'model_forecast','note':'Regional model output; not measured facility emissions. Preserve units from NetCDF.'},indent=2)+'\n')
print('CAMS forecast archive saved:',path.name,path.stat().st_size,'bytes',flush=True)
