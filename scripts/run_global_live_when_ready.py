from pathlib import Path
import json,sys,time,subprocess
ROOT=Path(__file__).resolve().parents[1];R=ROOT/'reports'
cfg=json.loads((ROOT/'scripts/global_regions.json').read_text())
while True:
 p=R/'global-live-download.json';d=json.loads(p.read_text()) if p.exists() else {}
 q=R/'global-workflow-status.json';s=json.loads(q.read_text()) if q.exists() else {}
 if d.get('state')=='complete' and s.get('stage')=='complete':break
 if d.get('state')=='incomplete' or s.get('stage','').startswith('blocked'):raise SystemExit('Blocked by incomplete acquisition')
 time.sleep(60)
for name in ['permian',*cfg['train'],*cfg['fresh_holdout']]:
 subprocess.run([sys.executable,'ml/23_global_features.py','--group','live','--region',name],cwd=ROOT,check=True)
subprocess.run([sys.executable,'ml/26_global_live.py'],cwd=ROOT,check=True)
