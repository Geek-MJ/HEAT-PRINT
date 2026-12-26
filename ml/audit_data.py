"""Read raw datasets without mutating them. Audit provenance, duplicates, bounds and coverage."""
from pathlib import Path
import pandas as pd, numpy as np, json, time
ROOT=Path(__file__).resolve().parents[1]; RAW=ROOT/'data/raw'; OUT=ROOT/'data/processed'; REPORT=ROOT/'reports'; OUT.mkdir(exist_ok=True); REPORT.mkdir(exist_ok=True)
B=(-104,31,-102,33)
def native(o):
 if isinstance(o,np.generic):return o.item()
 if isinstance(o,pd.Timestamp):return o.isoformat()
 raise TypeError(type(o).__name__)
def save(x,p):p.write_text(json.dumps(x,indent=2,default=native)+'\n')
def pilot(x,lat,lon):return x[lat].between(B[1],B[3]) & x[lon].between(B[0],B[2])
report={}; print('Auditing FIRMS files...',flush=True)
frames=[]
def normalize_objects(df):
 for c in df.select_dtypes(include=['object']).columns: df[c]=df[c].astype('string')
 return df
for p in sorted((RAW/'firms').glob('*.csv')):
 d=pd.read_csv(p,dtype={'acq_time':'string'}); d['source_file']=p.name; d['quality_product']='standard' if '_SP_' in p.name else 'near_real_time'; frames.append(d)
f=pd.concat(frames,ignore_index=True); print('Raw thermal rows:',len(f),flush=True)
keys=['satellite','acq_date','acq_time','latitude','longitude']; f['acq_time']=f.acq_time.str.zfill(4); f['observed_utc']=pd.to_datetime(f.acq_date+' '+f.acq_time,format='%Y-%m-%d %H%M',utc=True,errors='coerce'); f['frp']=pd.to_numeric(f.frp,errors='coerce'); f['latitude']=pd.to_numeric(f.latitude,errors='coerce'); f['longitude']=pd.to_numeric(f.longitude,errors='coerce')
invalid=(~pilot(f,'latitude','longitude'))|f.observed_utc.isna()|f.frp.isna()|(f.frp<0)
# Standard science-quality records supersede equivalent NRT records; preserve original source listing in raw files.
clean=f.loc[~invalid].sort_values(['quality_product','source_file'],ascending=[False,True]).drop_duplicates(keys).sort_values('observed_utc').reset_index(drop=True)
report['firms']={'raw_rows':len(f),'invalid_rows':int(invalid.sum()),'duplicate_or_overlap_rows':len(f)-int(invalid.sum())-len(clean),'unique_valid_rows':len(clean),'by_product':clean.quality_product.value_counts().to_dict(),'year_counts':clean.observed_utc.dt.year.value_counts().to_dict(),'year2025_days_with_detections':int(clean.loc[clean.observed_utc.dt.year.eq(2025),'acq_date'].nunique()),'frp_mw_quantiles':clean.frp.quantile([0,.25,.5,.75,.9,.95,.99,1]).to_dict(),'confidence':clean.confidence.value_counts(dropna=False).to_dict(),'daynight':clean.daynight.value_counts(dropna=False).to_dict(),'coverage_note':'Detection-only archive: no detection does not prove zero activity.'}
normalize_objects(clean).to_parquet(OUT/'thermal_observations.parquet',index=False); print('FIRMS:',json.dumps(report['firms'],default=native),flush=True)
print('Auditing GEM registry...',flush=True)
gem=pd.read_excel(next((RAW/'gem').glob('*.xlsx')),sheet_name='Field-level main data'); gem['Latitude']=pd.to_numeric(gem.Latitude,errors='coerce'); gem['Longitude']=pd.to_numeric(gem.Longitude,errors='coerce'); valid=gem.Latitude.between(-90,90)&gem.Longitude.between(-180,180); g=gem.loc[valid].copy();
report['gem']={'rows':len(gem),'valid_coordinate_rows':len(g),'unique_unit_ids':gem['Unit ID'].nunique(),'pilot_rows':int(pilot(g,'Latitude','Longitude').sum()),'location_accuracy':g['Location accuracy'].value_counts(dropna=False).astype(str).to_dict(),'note':'Registry field records may be centroids or approximate, not individual flare stacks.'}
normalize_objects(g).to_parquet(OUT/'industrial_fields.parquet',index=False); print('GEM:',json.dumps(report['gem'],default=native),flush=True)
print('Auditing World Bank annual site records (large workbook)...',flush=True)
w=pd.read_excel(next((RAW/'worldbank').glob('*.xlsx')),sheet_name='Dashboard_file'); w['lat']=pd.to_numeric(w.lat,errors='coerce'); w['lon']=pd.to_numeric(w.lon,errors='coerce');w['Year']=pd.to_numeric(w.Year,errors='coerce'); w['BCM']=pd.to_numeric(w.BCM,errors='coerce'); valid=w.lat.between(-90,90)&w.lon.between(-180,180)&w.Year.between(2012,2025); wgood=w.loc[valid].copy(); wp=wgood.loc[pilot(wgood,'lat','lon')]; historical=wp.loc[(wp.Year<=2024)&(wp.BCM>0)];
report['worldbank']={'raw_rows':len(w),'valid_coordinate_year_rows':len(wgood),'unique_sites':wgood.id.nunique(),'pilot_unique_sites':wp.id.nunique(),'pilot_positive_sites_known_before_2025':historical.id.nunique(),'annual_volume_missing':int(wgood.BCM.isna().sum()),'annual_volume_zero':int(wgood.BCM.eq(0).sum()),'annual_volume_negative':int(wgood.BCM.lt(0).sum()),'duplicate_site_year':int(wgood.duplicated(['id','Year']).sum()),'years':sorted(wgood.Year.dropna().unique().tolist())}
normalize_objects(wgood).to_parquet(OUT/'annual_flare_estimates.parquet',index=False); print('World Bank:',json.dumps(report['worldbank'],default=native),flush=True)
report['atmospheric']={'copernicus_report':'reports/copernicus-raster-validation.json','cams_report':'reports/cams-forecast-validation.json','note':'Limited snapshots; not appropriate as temporal training features. Used for contextual evidence and separate regional forecast layers.'};save(report,REPORT/'data-audit.json');print('Audit complete; processed Parquet datasets and reports/data-audit.json saved.',flush=True)
