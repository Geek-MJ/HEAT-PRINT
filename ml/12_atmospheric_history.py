"""Audit downloaded regional atmospheric observations/context and issue-time forecast features."""
from pathlib import Path
import pandas as pd,numpy as np,xarray as xr,zipfile,tempfile,json
ROOT=Path(__file__).resolve().parents[1];RAW=ROOT/'data/raw';P=ROOT/'data/processed';R=ROOT/'reports'
rows=[];errors=[]
for source,folder in [('S5P',RAW/'copernicus/history'),('S2',RAW/'copernicus/s2_history')]:
 for p in sorted(folder.glob('*.json')):
  try:
   obj=json.loads(p.read_text()); output='gas' if source=='S5P' else 'indices'
   for item in obj['result']['data']:
    for b,x in item.get('outputs',{}).get(output,{}).get('bands',{}).items():
     s=x.get('stats',{});n=int(s.get('sampleCount',0));bad=int(s.get('noDataCount',n));valid=max(0,n-bad)
     species=p.name.split('_')[0].upper() if source=='S5P' else {'B0':'NDVI','B1':'NDBI'}.get(b,b)
     value=s.get('mean') if valid else None
     rows.append({'source':source,'variable':species,'start':item['interval']['from'],'end':item['interval']['to'],'mean':value,'valid_count':valid,'sample_count':n,'units':obj.get('units','unitless'),'source_file':p.name})
  except Exception as e:errors.append({'file':p.name,'error':type(e).__name__})
ctx=pd.DataFrame(rows)
if len(ctx):
 ctx['start']=pd.to_datetime(ctx.start,utc=True);ctx['end']=pd.to_datetime(ctx.end,utc=True);ctx=ctx.sort_values(['source','variable','start','valid_count']).drop_duplicates(['source','variable','start','end'],keep='last')
 ctx.to_parquet(P/'copernicus_historical_context.parquet',index=False)
cams=[]
for kind,folder in [('reanalysis',RAW/'cams/reanalysis'),('issued_forecast',RAW/'cams/issued_history')]:
 for p in sorted(folder.glob('*.zip')):
  try:
   with tempfile.TemporaryDirectory() as t:
    with zipfile.ZipFile(p) as z:
     for member in z.namelist():
      if not member.endswith('.nc'):continue
      # Read without unsafe ZIP extraction.
      dest=Path(t)/Path(member).name;dest.write_bytes(z.read(member))
      with xr.open_dataset(dest) as ds:
       dims=[x for x in ('latitude','longitude') if x in ds.dims]
       for v in ds.data_vars:
        da=ds[v];df=da.mean(dim=dims,skipna=True).to_dataframe(name='regional_mean').reset_index();df['variable']=v;df['units']=da.attrs.get('units','unknown');df['kind']=kind;df['source_file']=p.name;cams.append(df)
  except Exception as e:errors.append({'file':p.name,'error':type(e).__name__})
if cams:
 c=pd.concat(cams,ignore_index=True);c.to_parquet(P/'cams_historical_regional.parquet',index=False)
else:c=pd.DataFrame()
report={'copernicus_rows':len(ctx),'copernicus_valid_rows':int(ctx.valid_count.gt(0).sum()) if len(ctx) else 0,'copernicus_by_source':ctx.source.value_counts().to_dict() if len(ctx) else {},'cams_rows':len(c),'cams_by_kind':c.kind.value_counts().to_dict() if len(c) else {},'errors':errors,'note':'No units mixed. Reanalysis retrospective; forecast initialization and lead times must be checked before joining. S5P retrieval publication latency must be respected before operational forecasting. Regional averages do not identify individual facilities.'}
(R/'atmospheric-history-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
