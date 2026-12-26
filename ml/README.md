# Models and experiments

The public site reads previously computed forecasts and rankings. You can trace the model choices here without installing the research stack.

| Question | Entry point |
| --- | --- |
| Which model scores a location? | [Routing logic](active_risk.py) · [Regional selection](../docs/research/active-risk-v2.md) |
| Which data trained the regional model? | [Training and calibration splits](../reports/risk_v2/checks.json) · [Selected ensemble](../reports/risk_v3/noaa.json) |
| What did the pilot test? | [Permian model card](../docs/research/model-card.md) |
| How are changes detected? | [Anomaly analysis](anomaly.py) · [Investigation rules](investigation_engine.py) |
| How does a case reach the site? | [Investigation export](ranked_investigation.py) · [Snapshot refresh](../scripts/refresh_snapshot.py) |
| How was the ranking measured? | [Evaluation code](../scripts/evaluate.py) · [Results and limitations](../docs/evaluation.md) |

These scripts cover separate experiments. The app reads their saved outputs. The regional ranker combines CatBoost and XGBoost. The Permian pilot uses its own CatBoost ranker. A rules engine assigns investigation priority using persistence, nearby records, change and, for one decision path, model rank.

The [research requirements](requirements.txt) and [resolved dependencies](requirements.lock) are separate from the [web service dependencies](../server/requirements.lock). Retraining and fresh scoring also require data and model artifacts outside this repository.

The [original release](https://github.com/Geek-MJ/HEAT-PRINT/tree/9605f551aa320fdc88a661116a83a53bb7866c6ae74db4a43cecb6f7aabff7e7/ml) preserves the filenames recorded in the historical snapshot and experiment protocols.
