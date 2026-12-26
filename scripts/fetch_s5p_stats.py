"""Regional historical S5P daily aggregate, not a local stack measurement; quality mask explicit."""
from pathlib import Path
import urllib.request,urllib.parse,urllib.error,json,sys,argparse
ROOT=Path(__file__).resolve().parents[1];p=argparse.ArgumentParser();p.add_argument('--start',required=True);p.add_argument('--end',required=True);p.add_argument('--gas',choices=['CH4','NO2','CO','SO2'],required=True);a=p.parse_args();out=ROOT/'data/raw/copernicus/history';out.mkdir(exist_ok=True)
conf=dict(x.split('=',1) for x in (ROOT/'.env').read_text().splitlines() if '=' in x and not x.startswith('#'));body=urllib.parse.urlencode(dict(grant_type='client_credentials',client_id=conf['CDSE_CLIENT_ID'],client_secret=conf['CDSE_CLIENT_SECRET'])).encode()
with urllib.request.urlopen(urllib.request.Request('https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token',data=body),timeout=30) as resp:token=json.load(resp)['access_token']
qa=75 if a.gas=='NO2' else 50
script='//VERSION=3\nfunction setup(){return {input:[{bands:["'+a.gas+'","dataMask"]}],output:[{id:"gas",bands:1,sampleType:"FLOAT32"},{id:"dataMask",bands:1}]};}\nfunction evaluatePixel(s){return {gas:[s.'+a.gas+'],dataMask:[s.dataMask]};}'
req={'input':{'bounds':{'bbox':[-104,31,-102,33],'properties':{'crs':'http://www.opengis.net/def/crs/OGC/1.3/CRS84'}},'data':[{'type':'sentinel-5p-l2','dataFilter':{'mosaickingOrder':'mostRecent'},'processing':{'minQa':qa,'upsampling':'NEAREST'}}]},'aggregation':{'timeRange':{'from':a.start+'T00:00:00Z','to':a.end+'T00:00:00Z'},'aggregationInterval':{'of':'P1D'},'width':48,'height':48,'evalscript':script}}
try:
 q=urllib.request.Request('https://sh.dataspace.copernicus.eu/api/v1/statistics',data=json.dumps(req).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
 with urllib.request.urlopen(q,timeout=120) as r:result=json.load(r)
 if 'data' not in result:raise ValueError('Missing data')
 path=out/f'{a.gas.lower()}_{a.start}_{a.end}.json';path.write_text(json.dumps({'request':req,'result':result,'units':'ppb' if a.gas=='CH4' else 'mol/m2','note':'Regional retrieval statistics, missing pixels excluded; not source emissions; time range end exclusive.'},indent=2)+'\n');print('Saved',path.name,'intervals',len(result['data']),flush=True)
except urllib.error.HTTPError as e: print('S5P statistics failed',e.code,e.read().decode(errors='replace')[:300],flush=True);sys.exit(1)
except Exception as e:print('S5P statistics failed',type(e).__name__,flush=True);sys.exit(1)
