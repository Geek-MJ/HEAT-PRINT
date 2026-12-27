[![HEATPRINT — Satellite heat investigations](docs/images/heatprint.svg)](https://heatprint.onrender.com/)

**[Open HEATPRINT](https://heatprint.onrender.com/) · [Watch the demo (2:46)](https://youtu.be/6WF5NScTi00) · [Explore the map](https://heatprint.onrender.com/map) · [See the architecture](docs/architecture.md)**

HEATPRINT helps environmental analysts decide which satellite heat signals near oil and gas operations to investigate first. It compares each location with its own history and shows what could explain a change.

## Why check 6.31 MW before 19.23 MW?

On 24 December 2026, **19.23 MW** was routine at one site. Near Abadan, Iran, **6.31 MW** was **4.7 times** the usual reading.

[![Abadan registered 4.7 times its usual heat and ranked first among 73 locations for elevated heat if detected again. Heat appeared on 10 of 30 days, 6.3 km from the nearest listed flare.](docs/images/investigation.svg)](https://heatprint.onrender.com/cases/kuwait__815_3362)

### Try the investigation in one minute

1. [Compare the two sites](https://heatprint.onrender.com/cases/kuwait__815_3362?tab=history&cmp=kuwait__767_3211). Check each reading against that site's usual range.
2. [Drag the satellite image divider](https://heatprint.onrender.com/cases/kuwait__815_3362) between natural colour and shortwave infrared. Open **Evidence** to see why the source is uncertain.
3. [Check the next day](https://heatprint.onrender.com/cases/kuwait__815_3362?tab=history). The reading fell to **3.48 MW** but stayed above twice the local baseline. [Open the report](https://heatprint.onrender.com/cases/kuwait__815_3362/report).

<details>
<summary>Preview the investigation screen</summary>

[![Abadan investigation with the Sentinel-2 comparison slider, historical readings and forecast](docs/images/abadan.jpg)](https://heatprint.onrender.com/cases/kuwait__815_3362)

</details>

The demo uses a **dated snapshot of 282 locations**. Heat alone cannot identify a source or measure emissions.

## How HEATPRINT works

[![VIIRS satellite readings feed detection and forecasting. Investigation rules combine heat history, flare records and model rank. FastAPI serves a checked snapshot for the map, evidence and reports.](docs/images/architecture.svg)](docs/architecture.md)

[Which model runs where?](docs/architecture.md#which-model-runs-where) · [See a case where the model changed the priority](https://heatprint.onrender.com/cases/saudi_east__331_2785)

## How well did the forecast rank next-day heat?

We trained a four-model CatBoost and XGBoost ensemble on [30,970 observation pairs from eight regions](reports/risk_v2/checks.json) and used 9,712 separate pairs for calibration.

We tested on 9,563 historical observation pairs from **six regions excluded from training**. Only 8.3% met the next-day threshold of at least twice the local median and at least 1 MW above it. Each method picked its top 957.

| Ranking method | Elevated among 957 picks | Precision |
| --- | ---: | ---: |
| **HEATPRINT forecast model** | **296** | **30.9%** |
| Logistic regression | 215 | 22.5% |
| Heat relative to the site's median | 201 | 21.0% |
| Investigation queue | 112 | 11.7% |
| Current thermal power | 99 | 10.3% |

The forecast found **nearly 3× as many** elevated readings as sorting by heat alone. The test only covers locations detected on both days. The queue also flags persistent heat far from catalogued flares. Its usefulness in field investigations remains untested.

[All six methods and limitations](docs/evaluation.md) · [Published results](reports/evaluation/evaluation.json) · [Data sources](docs/data-sources.md)

## Run locally

Use Python 3.12 and Node.js 22 or newer. No API keys required.

```bash
git clone https://github.com/Geek-MJ/HEAT-PRINT.git
cd HEAT-PRINT
python3 scripts/verify_results.py
./start.sh
```

The Python command cross-checks saved results without model weights. Open [localhost:8000](http://127.0.0.1:8000) after startup. [Setup, Docker and tests](docs/setup.md)

| Explore | Start here |
| --- | --- |
| Application | [React map and pages](web/src) · [FastAPI and reports](server) · [Snapshot](demo/ATTRIBUTION.md) |
| Research | [Models](ml) · [Experiments](experiments) · [Results](reports) |
| Verification | [Tests](tests) · [Benchmark check](scripts/verify_results.py) · [Documentation](docs) |

**Mahij Gosai & Preeti Gorial** · ForgeHacks December 2026 · AI for Social Good · [MIT](LICENSE)
