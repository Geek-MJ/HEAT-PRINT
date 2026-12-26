"""One-command offline orchestration; optionally refresh satellite snapshots, then retrieve bounded context."""
from pathlib import Path
import argparse,json,subprocess,sys
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'data/processed/investigation_export'
p=argparse.ArgumentParser();p.add_argument('--refresh',action='store_true');p.add_argument('--context-max',type=int,choices=range(4),default=3);a=p.parse_args()
def run(*args,check=True):
 return subprocess.run([sys.executable,*args],cwd=ROOT,check=check)
if a.refresh:
 # Existing acquisition scripts are quota-aware for global snapshots. Abort on source errors rather than silently fabricating data.
 run('scripts/fetch_global_live.py')
 run('scripts/run_global_live_when_ready.py')
 run('scripts/fetch_firms.py','--days','3')
 run('ml/21_live_feature_build.py','--tag','live_intelligence')
 run('ml/22_live_intelligence.py')
run('ml/32_ranked_investigation.py')
leads=json.loads((OUT/'leads.json').read_text())
selected=[]
for item in leads:
 if item['priority']=='review_first' and len(selected)<a.context_max:
  case=json.loads((OUT/'cases'/f"{item['case_id']}.json").read_text())
  if case['satellite_context']['status']=='not_requested':selected.append(case)
for c in selected:
 print('Retrieving bounded context for',c['case_id'],flush=True)
 run('scripts/fetch_region_context.py','--region',c['region'],'--day',c['observation_date'],'--lon',str(c['longitude']),'--lat',str(c['latitude']),check=False)
if selected:run('ml/32_ranked_investigation.py')
# This validator includes three specific Dec 23 historical demonstration cases.
if json.loads((OUT/'summary.json').read_text())['origin_date']=='2026-12-23':
 run('ml/30_validate_investigation.py')
print('Map, ranked queue and case files:',OUT)
