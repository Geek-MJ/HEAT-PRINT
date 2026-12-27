# System architecture

[Open HEATPRINT](https://heatprint.onrender.com/) · [Evaluation](evaluation.md) · [Setup](setup.md)

HEATPRINT prepares the cases offline. The public website reads a dated snapshot, so opening the map never triggers model training or a new forecast.

![VIIRS satellite readings feed detection and forecasting. Investigation rules combine heat history, flare records and model rank. FastAPI serves a checked snapshot for the map, evidence and reports.](images/architecture.svg)

## How the three engines work

| Engine | Question | How it works |
| --- | --- | --- |
| [Detect](../ml/ranked_investigation.py) | Is today's heat unusual here? | Group NASA FIRMS VIIRS readings into 1 km cells. Compare daily median fire radiative power with the median of up to seven previous observed days. An increase must reach both 2× the baseline and 1 MW above it. |
| [Forecast](../ml/active_risk.py) | If the satellite detects heat tomorrow, how likely is it to be elevated? | Rank eligible cells within each region and sensor family. A separate estimate gives expected power in MW. A day without a detection has an unknown outcome. |
| [Investigate](../ml/ranked_investigation.py) | Which cases should an analyst review first? | Fixed rules combine persistence, distance to catalogued flares, corroborating observations and the forecast rank. The case file shows evidence for and against follow-up. |

## Which model runs where?

The [24 December 2026 snapshot](../demo/snapshots/2026-12-24_20261225T055011Z/export/summary.json) contains 282 locations. These are the [model routes used in that release](../demo/snapshots/2026-12-24_20261225T055011Z/export/model_version.json).

| Location group | Next-day risk rank | Power estimate | Locations |
| --- | --- | --- | ---: |
| Regional NOAA observations | [Four equally weighted models](../reports/risk_v3/noaa.json) · two CatBoost and two XGBoost | [Rolling median](../reports/global-engine-benchmark.json) | 186 |
| Permian Basin pilot | [CatBoost](../ml/live_intelligence.py) | [Temporal convolutional network with attention and XGBoost](../ml/snpp_inference.py) | 28 |
| Fewer than five earlier observed days | No rank | No estimate | 68 |

The [regional router](../ml/active_risk.py) can use a separate blend when recent Suomi NPP observations are available. The [regional benchmark](evaluation.md) evaluates the NOAA-only risk ranking. It measures neither the accuracy of the MW estimate nor the value of a field inspection.

## Two ways to reach “Investigate first”

- **Persistent heat · [Abadan, Iran](https://heatprint.onrender.com/cases/kuwait__815_3362).** Heat appeared on 10 of 30 days. The nearest catalogued flare was 6.3 km away. The rule requires at least seven days and every recent detection more than 1 km from a listed flare. That alone qualified this case. A catalogue gap cannot establish the source.
- **Corroborated rise · [Eastern Province, Saudi Arabia](https://heatprint.onrender.com/cases/saudi_east__331_2785).** The reading rose from a 1.09 MW baseline to 3.75 MW. A second pass supported the increase and the model ranked it first of 34. This route requires both corroboration and a top 10% rank in a group of at least ten. An earlier elevated day can also corroborate a rise.

## From scores to a published case

1. **Check the evidence.** World Bank flare records provide distances. Global Energy Monitor field records, Sentinel-2 imagery, Sentinel-5P observations and CAMS forecasts provide context where available. [Sources and coverage](../demo/ATTRIBUTION.md)
2. **Validate the snapshot.** The pipeline runs [20 integrity checks](../demo/snapshots/2026-12-24_20261225T055011Z/export/validation.json) before activation. A failed refresh leaves the previous snapshot in place. [Next-day observations](../scripts/check_outcomes.py) let analysts check a past forecast.
3. **Serve the results.** FastAPI on Render serves stored cases to the React and MapLibre interface. Analysts can compare imagery, inspect the history and export the same evidence as PDF or Markdown.

## Components

| Path | Purpose |
|---|---|
| `server/snapshot.py`, `validate.py` | Load a dataset only if every check passes |
| `server/main.py` | JSON API and static files. No page request runs a model or calls another site |
| `server/evidence.py` | Starts an imagery request and reports its state |
| `server/wording.py` | Presents exported sentences in clear wording. The exports and their numbers are unchanged |
| `server/brief.py` | The plain-language summary of a case. The page and every report format read it, so they cannot disagree |
| `server/report.py` | One source for the report page, the PDF and the Markdown file |
| `web/src` | React, TypeScript, MapLibre. Filters, map position, selected case and open tab are kept in the page address, so links and the browser's Back button restore them |
| `scripts/refresh_snapshot.py` | Retrieve, score, validate and activate |
| `scripts/fetch_evidence.py` | Most recent clear Sentinel-2 image and same-day Sentinel-5P for one case or the first N |
| `scripts/evaluate.py` | One command that rebuilds the evaluation of the frozen model and writes `reports/evaluation/` |
| `scripts/check_outcomes.py` | Compares a past forecast with what was observed the next day |
| `scripts/build_demo.py` | Copies redistributable data into `demo/` |
| `ml/`, `experiments/` | Research pipeline and evaluations |

## Safety

- Keys stay in `.env` on the server and are removed from the environment of the scoring steps. Error text never holds a request address.
- Refresh and imagery requests work only from the same machine, need a custom header, and run one at a time. A refresh waits 30 minutes after a success.
- With `HEATPRINT_PUBLIC=1` nothing can be retrieved and nothing is stored about visitors.
- The only third-party request a page makes is the optional Satellite background (EOxCloudless). Everything else is local.
