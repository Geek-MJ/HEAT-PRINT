# Evaluation results

The [evaluation guide](../docs/evaluation.md) explains the target, geographic splits, confidence intervals and limitations.

| Output | How to use it |
| --- | --- |
| [Evaluation](evaluation/evaluation.json) | Current ranking metrics, uncertainty and calibration shown on the site |
| [Ranking comparison](ranking_comparison/results.json) | Earlier comparison on the same observations, with a different resampling method |
| [Regional selection](risk_v2/selection.json) · [Holdout](risk_v2/holdout.json) | Development choices and results for the regional model |
| [NOAA configuration](risk_v3/lock.json) · [Verification](risk_v3/verified.json) | Locked configuration and validation for the NOAA-only path |
| [Training and calibration splits](risk_v2/checks.json) · [Ensemble weights](risk_v3/noaa.json) | Region names, date ranges, pair counts and model selection |
| [Feature audits](feature_audits) · [Training histories](training_history) | Input checks and learning curves from earlier experiments |

Run `python3 scripts/verify_results.py` from the repository root to compare the saved counts, model identifiers and region splits without installing dependencies.

The other files record earlier experiments and data checks. Some research scripts read them at these paths. For the public demo, start with [evaluation.json](evaluation/evaluation.json).
