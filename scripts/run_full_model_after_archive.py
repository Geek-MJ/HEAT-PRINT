"""Wait for complete thermal archive, build and compare three training strategies, lock final test."""
from pathlib import Path
import json,time,sys,subprocess
ROOT=Path(__file__).resolve().parents[1];R=ROOT/'reports';state=R/'full-model-workflow-status.json'
def update(stage,**kw):
 state.write_text(json.dumps({'stage':stage,**kw},indent=2)+'\n');print(stage,kw,flush=True)
steps=[('build_noaa_features',['ml/08_long_features.py','--tag','noaa_full']),('train_full_noaa',['ml/10_robust_selection.py','--tag','noaa_full','--dataset','noaa_full_daily_features.parquet','--train-start','2018-04-01']),('train_recent_noaa',['ml/10_robust_selection.py','--tag','noaa_recent','--dataset','noaa_full_daily_features.parquet','--train-start','2024-01-01']),('wait_for_snpp',[]),('build_snpp_aux_features',['ml/08_long_features.py','--tag','snpp_aux_full','--snpp-aux']),('train_snpp_aux',['ml/10_robust_selection.py','--tag','snpp_aux_full','--dataset','snpp_aux_full_daily_features.parquet','--train-start','2012-01-20']),('lock_and_evaluate_final',['ml/11_final_holdout.py'])]
for stage,cmd in steps:
 if stage=='wait_for_snpp':
  while True:
   p=R/'long-archive-download.json'
   if p.exists():
    r=json.loads(p.read_text())
    if r['successful']==r['windows']:break
    update('blocked_incomplete_archive',successful=r['successful'],windows=r['windows']);sys.exit(1)
   update('waiting_for_quota_managed_archive');time.sleep(60)
  continue
 update(stage)
 with (R/(stage+'.log')).open('a') as log:
  result=subprocess.run([sys.executable,'-u',*cmd],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
 if result.returncode: update('error',failed_stage=stage,returncode=result.returncode);sys.exit(result.returncode)
update('complete',report='reports/final-holdout-benchmark.json')
