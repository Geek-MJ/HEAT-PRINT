# HEATPRINT

**Thousands of heat signals. Which one deserves a closer look?** HEATPRINT compares satellite heat detections near oil and gas operations with the history of each place, and shows environmental analysts which to investigate first and why.

**Designed and developed by Mahij Gosai & Preeti Gorial**

ForgeHacks December 2026 · AI for Social Good

[Run locally](#getting-started) · [Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md) · [Data credits](demo/ATTRIBUTION.md)

![Abadan investigation showing a 4.7-fold increase and the natural-colour and shortwave infrared image comparison](docs/images/abadan.jpg)

## A one-minute investigation

Gas flaring wastes fuel and pollutes the air. When teams can check only a handful of locations, the strongest signal can distract them from the most unusual one.

On 24 December 2026, one location registered **19.23 MW** and another **6.31 MW**. The first reading was routine for that location. The second, near Abadan, was **4.7 times its usual level**. HEATPRINT put it first in the investigation queue.

1. Choose **Open an investigation** on the home page and drag the image divider to compare natural colour with shortwave infrared.
2. Open **History and forecast** to check the earlier readings and the recorded next-day outcome.
3. Read **Evidence**, including the reasons for caution, then download the report. The heat signal alone cannot identify its source.

## Getting started

Requirements: Python 3.12, and Node 22 or newer. No account or API key.

    ./start.sh

Open http://127.0.0.1:8000. The first start installs dependencies, builds the interface and downloads the optional World Bank flare layer (47 MB). After that the app runs offline, except for the optional satellite background.

The app opens **stored observations, not live data**: 282 locations observed on 24 December 2026, 46 of them with a dated satellite image. They are read from `demo/` ([contents and credits](demo/ATTRIBUTION.md)). Without that folder or your own data, `start.sh` stops and says so.

## What is trained, what is statistics and what is a rule

| Step | Method | Output |
|---|---|---|
| Detect | **Statistics.** The latest day against the median of the seven earlier observed days, per 1 km cell | How many times the usual level |
| Forecast | **Trained model.** A frozen blend of gradient-boosted trees (CatBoost and XGBoost), with a separate CatBoost model for the Permian Basin | A rank within the region for elevated heat the next day, if heat is detected again |
| Investigate | **Fixed rules.** The increase, its persistence, the distance to catalogued flares and the model rank | Investigate first, Watch, Routine or Insufficient history |

The priority is a heuristic, not a model output. No language model is used in the app.

## Results

Six regions the model had never seen, July to September 2026. Each method picked its top 957 of 9,563 observations. 8.3% of all observations were elevated the next day.

| Ranking method | Elevated the next day | Rate (95% interval) |
|---|---:|---|
| **Frozen model** | **296** | **30.9% (25.8 to 35.4)** |
| Logistic regression | 215 | 22.5% (16.9 to 26.5) |
| Ratio to own median | 201 | 21.0% (15.6 to 26.4) |
| Priority order in the app | 112 | 11.7% (7.5 to 17.1) |
| Current thermal power | 99 | 10.3% (6.7 to 14.1) |
| Days detected in 30 | 62 | 6.5% (3.0 to 9.7) |

- About seven in ten of the model's top picks were not elevated.
- The priority order scores lower because it also looks for steady heat with no catalogued flare nearby. This test does not measure whether a priority leads to a useful investigation, and nothing else has yet.
- It is a retrospective test whose outcomes had been opened before, not a new blind test.
- The app shows ranks because the model's percentages were not equally reliable in every region.

Reproduce it with the raw NASA files and frozen models, which are not in this repository:

    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/evaluate.py

[Evaluation and leakage checks](docs/evaluation.md) · [Regional model selection](docs/active-risk-v2.md) · [Permian pilot model card](docs/model-card.md) · [Results JSON](reports/evaluation/evaluation.json)

## Limitations

- HEATPRINT does not identify the source of heat, and it does not show wrongdoing.
- Fire radiative power, in MW, is not a gas volume or an emission rate.
- No detection means unknown, not zero.
- Flare catalogues are incomplete, and field locations can be approximate.
- Shortwave infrared images give context. They are not temperature measurements.
- Atmospheric data describe the wider area and cannot be attributed to a site.
- Ten regions are monitored. Nothing outside them is analysed.

## Tests

    .venv-app/bin/python scripts/verify_demo.py
    .venv-app/bin/python -m pytest server -q -p no:cacheprovider
    cd web && npm run build

Run these after `./start.sh` has installed dependencies. The [verification workflow](.github/workflows/verify.yml) runs the same checks on pushes to main and on pull requests. One test requires the research environment and is skipped without it.

## Retrieving new observations

This needs the research environment (`requirements.lock`), the frozen model files and the World Bank and GEM source tables. Copy `.env.example` to `.env` and add your own keys.

    .venv/bin/python scripts/refresh_snapshot.py --context 12       # new observations, then imagery for the first 12 cases
    .venv/bin/python scripts/fetch_evidence.py --case CASE_ID       # imagery for one case
    .venv/bin/python scripts/check_outcomes.py                      # what was observed on the forecast day
    .venv/bin/python scripts/refresh_snapshot.py --activate NAME    # return to a stored dataset

A new dataset becomes active only if all 20 integrity checks pass.

## Hosting a public copy

The [Dockerfile](Dockerfile) builds the interface and serves it with FastAPI. [Render](render.yaml) uses the read-only configuration. The build tries to download the optional World Bank map layer. Page requests use precomputed results. The satellite basemap loads from EOX.

    docker build -t heatprint .
    docker run --rm -p 127.0.0.1:10000:10000 heatprint

Check `/api/health` for availability and `/api/status` for the observation date, coverage and validation results.

## Repository structure

| Directory | Purpose |
| --- | --- |
| [web](web) | React, TypeScript, MapLibre and the interface assets |
| [server](server) | FastAPI, evidence summaries, report generation and API tests |
| [demo](demo) | Dated observations, imagery, replay data and checksums |
| [ml](ml) | Python feature engineering, training, scoring and investigation rules |
| [experiments](experiments) | Regional model comparisons and alternative ranking methods |
| [reports](reports) | Evaluation results, selection records and benchmark outputs |
| [scripts](scripts) | Data retrieval, evaluation, snapshot generation and release checks |
| [docs](docs) | Architecture, data provenance, model scope and evaluation design |

## Development and attribution

The public release imports the project from local revision `8a5fa58` into the existing GitHub repository. Raw research archives, credentials and trained weights stay outside this release.

The team used Cursor, Grok Build, ChatGPT and Claude for development, research support, review and documentation. The orbital artwork is an illustration. The [MIT licence](LICENSE) covers the project code. Third-party data, imagery and fonts have their own terms.

## Data and licences

| Source | Used for | Terms |
|---|---|---|
| NASA FIRMS, VIIRS 375 m | Thermal detections | Open, acknowledgement requested |
| Copernicus Sentinel-2 and Sentinel-5P | Dated images, gas columns | Free reuse. Contains modified Copernicus Sentinel data 2026 |
| Copernicus Atmosphere Monitoring Service | Regional background | Free reuse. Contains modified Copernicus Atmosphere Monitoring Service information 2026 |
| Global Energy Monitor, extraction tracker, March 2026 | Oil and gas fields | CC BY 4.0 |
| World Bank Global Flaring and Methane Reduction | Flare catalogue, 2012 to 2025 | No explicit licence on the page. The file is downloaded from the World Bank, not included |
| EOxCloudless by EOX IT Services GmbH | Optional satellite background | Non-commercial use with attribution. Contains modified Copernicus Sentinel data 2025 |
| Natural Earth, AWS Terrain Tiles | Base map, drawn relief | Public domain, attribution |
| Anton, Source Sans 3, IBM Plex Mono | Typefaces | SIL Open Font License |

We acknowledge the use of data from NASA's Fire Information for Resource Management System (FIRMS), part of NASA's Earth Science Data and Information System (ESDIS). Details: [data sources](docs/data-sources.md).
