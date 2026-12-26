[![HEATPRINT — Satellite heat investigations](docs/images/heatprint.svg)](https://heatprint.onrender.com/)

**[Open HEATPRINT](https://heatprint.onrender.com/) · [Explore the map](https://heatprint.onrender.com/map) · [Try an investigation](https://heatprint.onrender.com/cases/kuwait__815_3362)**

HEATPRINT helps environmental analysts decide which satellite heat signals near oil and gas operations to investigate first. It compares each location with its own history, then shows the evidence for and against following up.

## Why check 6.31 MW before 19.23 MW?

On 24 December 2026, **19.23 MW** was routine at one location. Near Abadan, Iran, **6.31 MW** was nearly five times the usual reading. [Compare both locations](https://heatprint.onrender.com/cases/kuwait__815_3362?tab=history&cmp=kuwait__767_3211).

![Abadan registered 4.7 times its usual heat and ranked first among 73 locations for elevated heat if detected again. Heat persisted on 10 of 30 days, 6.3 km from the nearest listed flare.](docs/images/investigation.svg)

Persistent heat far from listed flares put Abadan first in the queue. The model ranked it first for elevated heat if detected again. The next day, satellites recorded **3.48 MW**, still above twice its usual level. [Check the outcome](https://heatprint.onrender.com/cases/kuwait__815_3362?tab=history) or [read the evidence report](https://heatprint.onrender.com/cases/kuwait__815_3362/report).

The demo uses a **dated snapshot** of 282 locations. Satellite heat alone cannot establish the source or measure emissions.

## How well did the model rank?

We tested the CatBoost and XGBoost ensemble on 9,563 observation pairs from six regions excluded from training. Among its top 957 picks, **296 (30.9%)** showed elevated heat the next day. Ranking by change from the local median found **201 (21.0%)**. This retrospective test only includes locations detected on both days.

[Evaluation and limitations](docs/evaluation.md) · [System diagram](docs/architecture.md) · [Data credits](demo/ATTRIBUTION.md)

## Run locally

Use Python 3.12 and Node.js 22 or newer. No API keys required.

```bash
git clone https://github.com/Geek-MJ/HEAT-PRINT.git
cd HEAT-PRINT
./start.sh
```

Open [localhost:8000](http://127.0.0.1:8000). [Setup, Docker and tests](docs/setup.md)

| Explore | Start here |
| --- | --- |
| App | [React map and pages](web/src) · [FastAPI and reports](server) |
| Research | [Models](ml) · [Experiments](experiments) · [Results](reports) |
| Data | [Snapshot](demo) · [Processing scripts](scripts) · [Documentation](docs) |

**Mahij Gosai & Preeti Gorial** · ForgeHacks December 2026 · AI for Social Good · [MIT](LICENSE)
