"""Validate forecasts without extracting arbitrary archive paths or fabricating timestamps."""
from pathlib import Path
import json, zipfile, tempfile, xarray as xr, numpy as np
root=Path(__file__).resolve().parents[1]; out=[]
for p in sorted((root/'data/raw/cams').glob('*.zip')):
    with zipfile.ZipFile(p) as z:
        for item in z.infolist():
            if not item.filename.lower().endswith('.nc'):continue
            with tempfile.TemporaryDirectory() as td:
                safe=Path(td)/'forecast.nc'; safe.write_bytes(z.read(item))
                with xr.open_dataset(safe) as ds:
                    rec={'archive':p.name,'member':item.filename,'dimensions':dict(ds.sizes),'variables':{},'time_coordinates':{}}
                    for k,v in ds.data_vars.items():
                        rec['variables'][k]={'units':v.attrs.get('units','unknown'),'long_name':v.attrs.get('long_name',k),'shape':list(v.shape),'finite_values':int(np.isfinite(v.values).sum()) if np.issubdtype(v.dtype,np.number) else None}
                    for k,v in ds.coords.items():
                        if 'time' in k.lower() or k.lower() in ('step','forecast_period'):
                            rec['time_coordinates'][k]={'dtype':str(v.dtype),'values':[str(x) for x in np.asarray(v.values).reshape(-1)[:30]]}
                    out.append(rec);print(json.dumps(rec),flush=True)
if not out: raise SystemExit('No validated NetCDF forecast archives available yet.')
(root/'reports/cams-forecast-validation.json').write_text(json.dumps(out,indent=2)+'\n');print('Validated NetCDF members:',len(out))
