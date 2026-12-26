"""Download bounded scientific rasters from Sentinel Hub; retain masks and request provenance."""
from pathlib import Path
import csv, json, urllib.request, urllib.parse, urllib.error, datetime, sys, time
ROOT=Path(__file__).resolve().parents[1]
import argparse
parser=argparse.ArgumentParser();parser.add_argument('--region',required=True);parser.add_argument('--day',type=datetime.date.fromisoformat,required=True);parser.add_argument('--lon',type=float,required=True);parser.add_argument('--lat',type=float,required=True)
parser.add_argument('--s2-day',type=datetime.date.fromisoformat,help='Request one exact acquisition day instead of the most recent scene in the last 7 days')
parser.add_argument('--only',choices=['s2','gas']);parser.add_argument('--out',type=Path)
args=parser.parse_args()
cfg=json.loads((ROOT/'scripts/global_regions.json').read_text());regions={'permian':{'bbox':[-104,31,-102,33]},**cfg['train'],**cfg['fresh_holdout']}
region=regions[args.region]['bbox'];lat,lon=args.lat,args.lon
if not (region[0]<=lon<=region[2] and region[1]<=lat<=region[3]):raise SystemExit('Selected point outside bounded region')
OUT=args.out or ROOT/'data/raw/copernicus/region_context'/args.region/str(args.day)/f'{lon:.4f}_{lat:.4f}';OUT.mkdir(parents=True,exist_ok=True)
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
crop=[lon-.035,lat-.035,lon+.035,lat+.035]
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
        for attempt in range(4):
            try:
                with urllib.request.urlopen(q,timeout=90) as r: raw=r.read()
                break
            except urllib.error.HTTPError as e:
                # Copernicus asks clients to slow down with 429. Wait as told, a few times, then give up.
                if e.code not in (429,502,503) or attempt==3: raise
                wait=e.headers.get('Retry-After','');time.sleep(min(60,int(wait)) if wait.isdigit() and int(wait)<=60 else 5*2**attempt)
        if raw[:4] not in (b'II*\x00',b'MM\x00*'): raise ValueError('Not TIFF')
        p.write_bytes(raw); meta.write_text(json.dumps({'source_url':PROCESS,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'collection':collection,'bbox':bbox,'request_time_range':df['timeRange'],'bands':bands,'units':units,'qa_min_percent':qa,'request':req,'note':'Service-mosaicked observation over request interval; atmospheric raster grid resamples coarser native pixels. dataMask=0 is missing, never zero concentration.'},indent=2)+'\n')
        print('Downloaded',p.name,len(raw),'bytes',flush=True);return True
    except urllib.error.HTTPError as e:
        print('Failed',name,e.code,flush=True);return False
    except Exception as e:print('Failed',name,type(e).__name__,flush=True);return False
results={}
day=str(args.day);start=str(args.s2_day or args.day-datetime.timedelta(days=7));last=str(args.s2_day or args.day)
if args.only!='gas':results['S2']=download('s2','sentinel-2-l2a',crop,start+'T00:00:00Z',last+'T23:59:59Z',['B02','B03','B04','B08','B11','B12','SCL','dataMask'],512,512,['reflectance']*6+['scene_classification','mask'])
for gas,unit,qa in [('CH4','ppb',50),('NO2','mol/m2',75),('CO','mol/m2',50),('SO2','mol/m2',50)]:
 if args.only!='s2':results[gas]=download('s5p_'+gas.lower(),'sentinel-5p-l2',region,day+'T00:00:00Z',day+'T23:59:59Z',[gas,'dataMask'],48,48,[unit,'mask'],qa)
(OUT/'status.json').write_text(json.dumps({'region':args.region,'day':day,'point':[lon,lat],'results':results,'warning':'Download success is not valid pixel coverage; inspect data masks. S5P regional columns are not site emissions.'},indent=2))
print('Context requests completed:',results,flush=True)
