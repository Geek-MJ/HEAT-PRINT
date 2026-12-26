# System architecture

[Open HEATPRINT](https://heatprint.onrender.com/) · [Evaluation](evaluation.md) · [Setup](setup.md)

The research pipeline produces a dated set of cases. The public website serves that set through FastAPI. Opening a page does not retrain the models or refresh the observations.

```mermaid
flowchart TB
  subgraph local["Research environment"]
    direction TB
    A["NASA FIRMS · VIIRS heat readings"] --> B["Detect changes against local history"]
    B --> C["Forecast next-day heat and rank risk"]
    B --> D["Apply priority rules"]
    C --> D
    E["Flare catalogue and oil field records"] --> D
    D --> F{"20 integrity checks pass?"}
    F -->|No| G["Retain the previous snapshot"]
  end
  F -->|Yes| H[("Validated case snapshot")]
  I["Sentinel imagery and atmospheric context"] --> H
  J["Next-day observations"] --> H
  subgraph publicSite["Public demo on Render"]
    K["FastAPI · read-only service"]
    K --> L["React and MapLibre · explore and investigate"]
    K --> M["Report · PDF and Markdown"]
  end
  H -->|Packaged with the release| K
  classDef detect fill:#FFDCCF,stroke:#14151B,color:#14151B
  classDef forecast fill:#E2D8F7,stroke:#14151B,color:#14151B
  classDef investigate fill:#FFD43D,stroke:#14151B,color:#14151B
  classDef base fill:#FFFDF7,stroke:#14151B,color:#14151B
  classDef stored fill:#C7ECE3,stroke:#14151B,color:#14151B
  style local fill:#F7F1E5,stroke:#14151B,color:#14151B
  style publicSite fill:#F7F1E5,stroke:#14151B,color:#14151B
  class A,E,G,I,J,K,L,M base
  class H,F stored
  class B detect
  class C forecast
  class D investigate
```

## Why Abadan appeared first

In the [Abadan case](https://heatprint.onrender.com/cases/kuwait__815_3362), satellites recorded heat on 10 of the previous 30 days including the observation date. The nearest catalogued flare was 6.3 km away. The persistence rule alone qualified the case for **Investigate first**. Its rank of 1 in 73 describes a different question, the chance of elevated heat if detected the next day.

## Processing stages

| Stage | Input | Output | Limitation |
|---|---|---|---|
| 1. Detection | Daily observations per 1 km grid cell, 35 days | Change relative to the earlier median, observed days, satellite passes | No detection means unknown, not zero |
| 2. Prediction | At least five earlier observed days | Rank by risk of elevated activity, and thermal power, **conditional on a further detection** | Does not predict whether a detection will occur, or its cause |
| 3. Investigation | Stages 1 and 2, flare catalogue, field registry, imagery | Priority, supporting and conflicting evidence, recommended next step | Fixed rules, not a trained model. A model score alone never assigns the highest priority |

Two rules can assign the highest priority.

- **Persistence.** At least seven observed days in the last 30, with every recent pixel more than 1 km from any catalogued flare. The model is not used.
- **Corroborated increase and model ranking.** At least twice the earlier median and 1 MW higher, supported by a further pass or an earlier elevated day, and ranked in the top 10% of the region by the model.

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
