"""Wait for overlapping issue-time CAMS data; train development candidate only if coverage is sufficient."""
from pathlib import Path
import json,sys,time,subprocess
ROOT=Path(__file__).resolve().parents[1];R=ROOT/'reports';status=R/'fusion-model-status.json'
def update(stage,**kw):status.write_text(json.dumps({'stage':stage,**kw},indent=2)+'\n');print(stage,kw,flush=True)
while True:
 p=R/'cams-issued-history-progress.json';r=json.loads(p.read_text()) if p.exists() else {}
 if r.get('state')=='stopped_on_error':update('blocked',reason='Archived forecast service request failed; do not impute unavailable historical forecast');sys.exit(0)
 if r.get('completed',0)>=12:break
 update('waiting_for_archived_forecasts',completed=r.get('completed',0),required_recent_quarters=12);time.sleep(90)
for script in ['ml/atmospheric_history.py','ml/issue_time_features.py']:
 update('validating_alignment',script=script)
 if subprocess.run([sys.executable,'-u',script],cwd=ROOT).returncode: update('blocked',reason='Alignment script failed');sys.exit(0)
r=json.loads((R/'feature_audits'/'cams-issue-time-feature-audit.json').read_text())
if not r['ready_for_matched_development_experiment'] or r['coverage']['reserved_final_dates']['coverage']<.9:update('blocked',reason='Insufficient issue-time coverage in development or reserved date range',coverage=r['coverage']);sys.exit(0)
update('training_fusion_candidate',coverage=r['coverage'])
with (R/'train_cams_fusion.log').open('a') as log:
 p=subprocess.run([sys.executable,'-u','ml/robust_selection.py','--tag','cams_fusion','--dataset','noaa_cams_issued_features.parquet','--train-start','2024-01-01'],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
if p.returncode:update('blocked',reason='Fusion model training failed',returncode=p.returncode);sys.exit(0)
update('complete',report='reports/cams_fusion-benchmark.json')
