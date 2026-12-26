# Forecast experiments

Start with the [six-region evaluation](../docs/evaluation.md) for results, uncertainty and limitations.

| Question | Protocol | Saved evidence |
| --- | --- | --- |
| How was the regional model selected? | [Regional training](risk_v2/protocol.json) | [Training and calibration splits](../reports/risk_v2/checks.json) |
| Which models were tested on new regions? | [External evaluation](risk_v3/protocol.json) | [NOAA ensemble](../reports/risk_v3/noaa.json) |
| What did each method find at the same review budget? | [Ranking comparison](ranking_comparison/protocol.json) | [Counts by method](../reports/ranking_comparison/results.json) |

Run `python3 scripts/verify_results.py` from the repository root to cross-check the saved reports. Full experiments require the [research environment](../docs/setup.md), raw observations and trained weights.
