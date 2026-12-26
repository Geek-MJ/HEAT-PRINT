# HEATPRINT regional risk selection, 24 December 2026

The default local investigation pipeline uses V2 for eligible regional NOAA rows outside Permian. Model development has stopped. The saved V1 artifacts, archived predictions and historical replay retain their original meaning.

## Run and inspect

Run `.venv/bin/python scripts/run_investigation.py --context-max 0` from the repository root to regenerate the cached investigation. Use `data/processed/investigation_export/` as the application input. Each case and lead carries `risk_model_version`. The output contains `summary.json`, `model_version.json` and `benchmark.json`. The underlying `global_live_forecasts.parquet` remains the V1 input. The original snapshot is backed up under `data/processed/risk_v2/before_activation/`. Raw files and trained weights stay local. Keep both risk_v2 and risk_v3 report locks.

## Model routing

- For non-Permian NOAA-20/21 cells with at least five earlier observed days, the default is the V2 XGBoost and CatBoost ensemble. Use `models/risk_v2/selected.joblib` if that region has Suomi NPP data in the last seven UTC days. With no recent NPP observations, use `selected_noaa.joblib`, the four-member NOAA-only blend. Inference uses raw pixels through the origin day. It checks matching cells, past counts, daily median and artifact hashes.
- Permian keeps the local CatBoost risk model and 75/25 neural network and XGBoost intensity estimate. The S-NPP-only path retains the V1 regional ranker. Other intensity estimates and evidence rules remain unchanged.
- The December 23 cached run had 153 NOAA-only V2 scores, 12 Permian CatBoost scores and 29 unavailable scores. All 17 snapshot checks passed. The application ranks within each region and sensor family. Investigators retain responsibility for the final verdict.

## Evaluation

The outcome requires a next-day NOAA detection. The next day's median FRP must be at least double the current seven-observation median and at least 1 MW higher. Missing outcomes are unknown. All scores below are retrospective archive results. Near-real-time feeds can be incomplete or revised.

V2 used 30,970 fitting pairs, 9,712 probability calibration cases, and 3,866 development pairs. The first experiment compared 30 fitted models and 18 blends. V3 compared 12 further models and 16 blends. It did not improve accuracy over V2 on the independent six-region cohort. Model selection and thresholds used development data. The tests use July–September 2026 targets and June history in new locations.

| Cohort | Model | Pairs | Accuracy | AUROC | Spikes among top 10% of scored pairs |
|---|---|---:|---:|---:|---:|
| Four regions | V1 global | 12,218 | 86.86% | 0.717 | 439 / 1,222 |
| Four regions | V2 combined | 12,218 | 86.95% | 0.770 | 521 / 1,222 |
| Six new regions | V1 global | 9,563 | 91.75% | 0.746 | 271 / 957 |
| Six new regions | V2 NOAA only | 9,563 | 91.75% | 0.788 | 296 / 957 |
| Six new regions | V2 combined | 9,563 | 91.87% | 0.794 | 302 / 957 |
| Six new regions | V3 combined | 9,563 | 91.83% | 0.798 | 299 / 957 |

The 95% goal was missed. On the six-region cohort, always predicting normal scored 91.67%. The NOAA-only accuracy cutoff found 91 of 797 events, with 83 false alarms. Use the ranking for human review. The decile table is a retrospective ranking among labelled pairs. The separate daily queue audit selects from all origins before matching outcomes and retains unobserved follow-ups.

See `reports/risk_v2/holdout.json`, `reports/risk_v3/holdout.json`, `reports/risk_v3/verified.json` and `reports/risk_v2/active-routing.json`. The selection locks and both opened external cohorts are final. Use a fresh cohort for a future model selection cycle. No automatic deployment or refresh is scheduled.
