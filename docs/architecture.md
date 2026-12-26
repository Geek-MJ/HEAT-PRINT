# Architecture

```mermaid
flowchart LR
  F[NASA FIRMS<br/>observations] --> R[refresh_snapshot.py<br/>240 requests, isolated copy]
  R --> D[1 Detection<br/>historical comparison]
  D --> P[2 Prediction<br/>frozen models]
  P --> I[3 Investigation<br/>rules, records, limitations]
  W[World Bank flares<br/>GEM fields] --> I
  I --> V{20 integrity checks}
  V -- all pass --> S[(Active dataset)]
  V -- any fail --> K[Keep last valid dataset]
  C[Copernicus<br/>Sentinel-2 and 5P] --> E[fetch_evidence.py<br/>dated imagery] --> S
  S --> A[FastAPI] --> U[React app]
  O[check_outcomes.py<br/>next-day result] --> S
  A --> B[Evidence report<br/>page, PDF, Markdown]
```

## Processing stages

| Stage | Input | Output | Limitation |
|---|---|---|---|
| 1. Detection | Daily observations per 1 km grid cell, 35 days | Change relative to the earlier median, observed days, satellite passes | No detection means unknown, not zero |
| 2. Prediction | At least five earlier observed days | Rank by risk of elevated activity, and thermal power, **conditional on a further detection** | Does not predict whether a detection will occur, or its cause |
| 3. Investigation | Stages 1 and 2, flare catalogue, field registry, imagery | Priority, supporting and conflicting evidence, recommended next step | Fixed rules, not a trained model. A model score alone never assigns the highest priority |

A case is listed as Investigate first on one of two grounds:

- **Rule-based priority:** at least 7 observed days in the last 30, with every recent pixel more than 1 km from any catalogued flare. The model is not used.
- **Corroborated increase and model ranking:** at least twice the earlier median and 1 MW higher, supported by a further pass or an earlier elevated day, and ranked in the top 10% of the region by the model.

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
