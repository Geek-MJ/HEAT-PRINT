from pathlib import Path
import sys,time,json,subprocess
ROOT=Path(__file__).resolve().parents[1];R=ROOT/'reports';cfg=json.loads((ROOT/'scripts/global_regions.json').read_text())
def update(stage,**kw):
 (R/'global-workflow-status.json').write_text(json.dumps({'stage':stage,**kw},indent=2));print(stage,kw,flush=True)
while True:
 p=R/'global-region-download.json';d=json.loads(p.read_text()) if p.exists() else {}
 if d.get('state')=='complete':break
 if d.get('state')=='incomplete':update('blocked_incomplete_download');sys.exit(1)
 update('waiting_for_archive',success=d.get('success',0),total=d.get('total'));time.sleep(60)
for group in ['train','fresh_holdout']:
 for name in cfg[group]:
  update('building_features',region=name)
  subprocess.run([sys.executable,'ml/23_global_features.py','--group',group,'--region',name],cwd=ROOT,check=True)
update('training_and_locked_evaluation')
subprocess.run([sys.executable,'ml/24_global_model.py'],cwd=ROOT,check=True)
update('complete')
