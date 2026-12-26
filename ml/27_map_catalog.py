"""Private map cache; check source licensing before public redistribution."""
from pathlib import Path
import pandas as pd,json
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports'
def export(t,lat,lon,cols,name):
 t=t.copy();t[lat]=pd.to_numeric(t[lat],errors='coerce');t[lon]=pd.to_numeric(t[lon],errors='coerce');t=t[t[lat].between(-90,90)&t[lon].between(-180,180)]
 features=[]
 for row in json.loads(t[[lat,lon]+cols].to_json(orient='records')):
  x=row.pop(lon);y=row.pop(lat);features.append({'type':'Feature','geometry':{'type':'Point','coordinates':[x,y]},'properties':row})
 (P/name).write_text(json.dumps({'type':'FeatureCollection','features':features},separators=(',',':')))
 return len(features)
a=pd.read_parquet(P/'industrial_fields.parquet');n=export(a,'Latitude','Longitude',['Unit ID','Unit Name','Fuel type','Country/Area','Status','Location accuracy','Operator'],'map_industrial_fields.geojson')
b=pd.read_parquet(P/'annual_flare_estimates.parquet');y=int(pd.to_numeric(b.Year,errors='coerce').max());n2=export(b[pd.to_numeric(b.Year,errors='coerce').eq(y)],'lat','lon',['id','Year','Country','Flaring Vol (million m3)'],'map_annual_flare_latest.geojson')
status={'mapped_field_centroids':n,'registry_rows':len(a),'annual_flare_latest_year':y,'mapped_annual_estimates':n2,'warning':'Field centroids are not exact facility coordinates; annual gas volume estimates are not live observations; review licensing before public redistribution.'}
(R/'map_catalog_summary.json').write_text(json.dumps(status,indent=2));print(json.dumps(status,indent=2))
