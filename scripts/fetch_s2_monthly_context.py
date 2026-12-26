"""Regional monthly Sentinel-2 L2A spectral indices, contextual only; no fabricated facility inference."""
from pathlib import Path
import urllib.request,urllib.parse,urllib.error,json,sys,argparse
ROOT=Path(__file__).resolve().parents[1];p=argparse.ArgumentParser();p.add_argument('--start',required=True);p.add_argument('--end',required=True);a=p.parse_args();out=ROOT/'data/raw/copernicus/s2_history';out.mkdir(exist_ok=True)
conf=dict(x.split('=',1) for x in (ROOT/'.env').read_text().splitlines() if '=' in x and not x.startswith('#'));body=urllib.parse.urlencode(dict(grant_type='client_credentials',client_id=conf['CDSE_CLIENT_ID'],client_secret=conf['CDSE_CLIENT_SECRET'])).encode()
with urllib.request.urlopen(urllib.request.Request('https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token',data=body),timeout=30) as resp:token=json.load(resp)['access_token']
script='''//VERSION=3
function setup(){return {input:[{bands:["B04","B08","B11","SCL","dataMask"]}],output:[{id:"indices",bands:2,sampleType:"FLOAT32"},{id:"dataMask",bands:1}]};}
function evaluatePixel(s){let ok=s.dataMask && [4,5,6].includes(s.SCL) && (s.B08+s.B04)>0 && (s.B11+s.B08)>0;return {indices:[ok?(s.B08-s.B04)/(s.B08+s.B04):0,ok?(s.B11-s.B08)/(s.B11+s.B08):0],dataMask:[ok?1:0]};}'''
req={'input':{'bounds':{'bbox':[-104,31,-102,33],'properties':{'crs':'http://www.opengis.net/def/crs/OGC/1.3/CRS84'}},'data':[{'type':'sentinel-2-l2a','dataFilter':{'mosaickingOrder':'leastCC','maxCloudCoverage':30}}]},'aggregation':{'timeRange':{'from':a.start+'T00:00:00Z','to':a.end+'T00:00:00Z'},'aggregationInterval':{'of':'P1M'},'width':192,'height':192,'evalscript':script}}
try:
 q=urllib.request.Request('https://sh.dataspace.copernicus.eu/api/v1/statistics',data=json.dumps(req).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
 with urllib.request.urlopen(q,timeout=180) as r:result=json.load(r)
 if 'data' not in result:raise ValueError('Missing data')
 path=out/f's2_monthly_{a.start}_{a.end}.json';path.write_text(json.dumps({'request':req,'result':result,'bands':['NDVI','NDBI'],'note':'Regional monthly image mosaics; masks exclude cloudy or invalid pixels. Not a facility emission measure. Completed month only.'},indent=2)+'\n');print('Saved',path.name,'intervals',len(result['data']),flush=True)
except urllib.error.HTTPError as e: print('S2 statistics failed',e.code,e.read().decode(errors='replace')[:300],flush=True);sys.exit(1)
except Exception as e:print('S2 statistics failed',type(e).__name__,flush=True);sys.exit(1)
