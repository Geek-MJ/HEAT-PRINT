"""Contract checks on every real case; not a model accuracy evaluation."""
from pathlib import Path
import json,numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed/investigation_export';R=ROOT/'reports'
leads=json.loads((P/'leads.json').read_text());summary=json.loads((P/'summary.json').read_text());cases=[json.loads((P/'cases'/f"{r['case_id']}.json").read_text()) for r in leads]
checks={}
def check(name,condition):
 checks[name]=bool(condition)
 if not condition:raise AssertionError(name)
check('all observed records exported',len(cases)==len(pd.read_parquet(ROOT/'data/processed/global_live_forecasts.parquet'))==summary['cases'])
check('unique case ids',len({c['case_id'] for c in cases})==len(cases))
check('queue ranks contiguous',[x['queue_rank'] for x in leads]==list(range(1,len(cases)+1)))
check('latest pixel median matches observation',all(c['today_pixel_count']==len(c['latest_pixels']) and c['today_pixel_count']>0 and np.isclose(np.median([p['frp_mw'] for p in c['latest_pixels']]),c['latest_observed_mw']) for c in cases))
check('timeline excludes future readings',all(all(t['date']<=c['observation_date'] for t in c['timeline']) for c in cases))
check('prior-only rolling reference',all(c['prior_observation_days']==0 or np.isclose(np.median([t['observed_median_mw'] for t in c['timeline'] if t['date']<c['observation_date']][-7:]),c['prior_7_observed_median_mw']) for c in cases))
check('probabilities bounded',all(c['risk_probability_conditional'] is None or 0<=c['risk_probability_conditional']<=1 for c in cases))
check('no forecast with insufficient history',all(c['prior_observation_days']>=5 or c['forecast']['value_mw'] is None for c in cases))
check('valid intervals and target date',all(c['forecast']['value_mw'] is None or (0<=c['forecast']['interval_low_mw']<=c['forecast']['value_mw']<=c['forecast']['interval_high_mw'] and (pd.Timestamp(c['forecast']['target_date'])-pd.Timestamp(c['observation_date'])).days==1) for c in cases))
check('review-first has persistent or corroborated evidence',all(c['priority']!='review_first' or c['strong_persistent_catalog_unmatched'] or (c['observed_escalation'] and (c['today_approx_pass_count']>=2 or c['earlier_escalated_days_30d']>=1) and c['risk_rank_within_region_sensor'] is not None and c['risk_eligible_count']>=10 and c['risk_rank_within_region_sensor']<=int(np.ceil(.1*c['risk_eligible_count']))) for c in cases))
check('unmatched review uses conservative 1km sensitivity',all(not c['strong_persistent_catalog_unmatched'] or (c['recent_distinct_observed_days']>=7 and c['any_historical_catalog']['distance_m']>1000) for c in cases))
check('map includes all observed cases',len(json.loads((P/'map.geojson').read_text())['features'])==len(cases))
check('caveats present',all(len(c['limits'])>=4 for c in cases))
demo=json.loads((P/'demo_cases.json').read_text());by={x['case_id']:x for x in cases}
check('downgraded single-pixel catalog case',by[demo['downgraded']]['priority']=='watch' and by[demo['downgraded']]['today_pixel_count']==1 and by[demo['downgraded']]['catalog_status']=='near_catalog')
check('persistent demo robust to 1km catalog screen',by[demo['persistent']]['strong_persistent_catalog_unmatched'])
check('corroborated demo has multiple passes',by[demo['corroborated_escalation']]['today_approx_pass_count']>=2 and by[demo['corroborated_escalation']]['priority']=='review_first')
check('demo context verified',all(by[n]['satellite_context']['status']=='cached' and 's2' in by[n]['satellite_context']['validated_pixel_coverage'] for n in demo.values()))
result={'checks_passed':sum(checks.values()),'checks_total':len(checks),'cases_validated':len(cases),'checks':checks,'interpretation':'Contract/integrity checks, not scientific accuracy or evidence of violations.'}
(R/'investigation-validation.json').write_text(json.dumps(result,indent=2));(P/'validation.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
# Printable plain-language evidence files with explicit human verdict.
(P/'reports').mkdir(exist_ok=True)
for category,cid in demo.items():
 c=by[cid];lines=[f"# HEATPRINT investigation {cid}",f"Observation date: {c['observation_date']}; generated: {c['generated_utc']}",f"**Priority:** {c['priority']} — {c['reason']}",f"Location (cell center): {c['latitude']:.5f}, {c['longitude']:.5f}",f"Observed median thermal power: {c['latest_observed_mw']} MW; prior 7-observation median: {c['prior_7_observed_median_mw']} MW.",f"Detected on {c['recent_distinct_observed_days']} distinct recent days; today {c['today_pixel_count']} pixels, {c['today_approx_pass_count']} approximate independent passes.",'## Evidence supporting review',*[f'- {s}' for s in c['supports']],'## Reasons for caution',*[f'- {s}' for s in c['cautions']],f"## Next step\n{c['next_step']}",'## Forecast and model',f"Conditional next-day observed median: {c['forecast']['value_mw']} MW; risk: {c['risk_probability_conditional']}; generated during target day, not a historically issued forecast.",f"Model: {c['forecast']['model']}",'## Human verdict\nNot yet reviewed.','## Limits',*[f'- {s}' for s in c['limits']],'## Source metadata',f"Satellite scene context: {c['satellite_context'].get('metadata_path','unavailable')}",f"Raw observation source files: {', '.join(sorted(set(p['source_file'] for p in c['latest_pixels'])))}"]
 (P/'reports'/f'{cid}.md').write_text('\n\n'.join(lines)+'\n')
