"""Download bounded scientific rasters from Sentinel Hub; retain masks and request provenance."""
from pathlib import Path
import csv, json, urllib.request, urllib.parse, urllib.error, datetime, sys
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data/raw/copernicus/rasters'; OUT.mkdir(parents=True,exist_ok=True)
conf=dict(x.split('=',1) for x in (ROOT/'.env').read_text().splitlines() if '=' in x and not x.startswith('#'))
required=('CDSE_CLIENT_ID','CDSE_CLIENT_SECRET')
if not all(conf.get(k) for k in required): sys.exit('Copernicus OAuth credentials missing')
TOKEN_URL='https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token'
PROCESS='https://sh.dataspace.copernicus.eu/api/v1/process'
body=urllib.parse.urlencode(dict(grant_type='client_credentials',client_id=conf[required[0]],client_secret=conf[required[1]])).encode()
try:
    with urllib.request.urlopen(urllib.request.Request(TOKEN_URL,data=body),timeout=30) as resp: token=json.load(resp)['access_token']
except Exception as e: sys.exit('OAuth failure: '+type(e).__name__)
print('OAuth token obtained (not logged)',flush=True)
# Select a crop centred on an actually observed recent thermal detection; this is not attribution to a facility.
rows=[]
for p in (ROOT/'data/raw/firms').glob('*_NRT_*.csv'):
    with p.open() as f: rows.extend(csv.DictReader(f))
row=max(rows,key=lambda r:float(r['frp'] or 0)); lat,lon=float(row['latitude']),float(row['longitude'])
crop=[lon-.035,lat-.035,lon+.035,lat+.035]
region=[-104,31,-102,33]
def download(name,collection,bbox,start,end,bands,width,height,units,qa=None):
    p=OUT/(name+'.tif'); meta=OUT/(name+'.json')
    if p.exists() and meta.exists(): print('Exists:',p.name,flush=True);return True
    script='//VERSION=3\nfunction setup(){return {input:[{bands:'+json.dumps(bands)+'}],output:{bands:'+str(len(bands))+',sampleType:"FLOAT32"}};}\nfunction evaluatePixel(s){return ['+','.join('s.'+b for b in bands)+'];}'
    df={'timeRange':{'from':start,'to':end},'mosaickingOrder':'mostRecent'}
    d={'type':collection,'dataFilter':df}
    if collection=='sentinel-2-l2a':df['maxCloudCoverage']=30
    else:d['processing']={'minQa':qa,'upsampling':'NEAREST'}
    req={'input':{'bounds':{'bbox':bbox,'properties':{'crs':'http://www.opengis.net/def/crs/OGC/1.3/CRS84'}},'data':[d]},'output':{'width':width,'height':height,'responses':[{'identifier':'default','format':{'type':'image/tiff'}}]},'evalscript':script}
    try:
        q=urllib.request.Request(PROCESS,data=json.dumps(req).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','Accept':'image/tiff'})
        with urllib.request.urlopen(q,timeout=90) as r: raw=r.read()
        if raw[:4] not in (b'II*\x00',b'MM\x00*'): raise ValueError('Not TIFF')
        p.write_bytes(raw); meta.write_text(json.dumps({'source_url':PROCESS,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'collection':collection,'bbox':bbox,'request_time_range':df['timeRange'],'bands':bands,'units':units,'qa_min_percent':qa,'request':req,'note':'Service-mosaicked observation over request interval; atmospheric raster grid resamples coarser native pixels. dataMask=0 is missing, never zero concentration.'},indent=2)+'\n')
        print('Downloaded',p.name,len(raw),'bytes',flush=True);return True
    except urllib.error.HTTPError as e:
        message=e.read().decode(errors='replace')[:300]; print('Failed',name,e.code,message,flush=True);return False
    except Exception as e:print('Failed',name,type(e).__name__,flush=True);return False
results=[]
for name,start,end in [('recent','2026-12-17T00:00:00Z','2026-12-24T23:59:59Z'),('historical','2024-12-17T00:00:00Z','2024-12-24T23:59:59Z')]:
    results.append(download('s2_'+name,'sentinel-2-l2a',crop,start,end,['B02','B03','B04','B08','B11','B12','SCL','dataMask'],512,512,['reflectance']*6+['scene_classification','mask']))
for day in ['2026-12-23','2024-12-24']:
    for gas,unit,qa in [('CH4','ppb',50),('NO2','mol/m2',75),('CO','mol/m2',50),('SO2','mol/m2',50)]:
        results.append(download('s5p_'+gas.lower()+'_'+day,'sentinel-5p-l2',region,day+'T00:00:00Z',day+'T23:59:59Z',[gas,'dataMask'],48,48,[unit,'mask'],qa))
print('Raster requests successful:',sum(results),'of',len(results),flush=True)
