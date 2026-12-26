# HEATPRINT documentation

[Open the site](https://heatprint.onrender.com/) · [Back to the project](../README.md)

| What do you want to check? | Read |
| --- | --- |
| Run a copy or verify the release | [Setup, tests and Docker](setup.md) |
| Follow a signal through the application | [Architecture and priority rules](architecture.md) |
| Check the headline result | [Evaluation](evaluation.md) · [Machine-readable results](../reports/evaluation/evaluation.json) |
| Understand which models ran | [Regional ranking](research/active-risk-v2.md) · [Permian pilot](research/model-card.md) |
| Trace the observations | [Source notes](data-sources.md) · [Snapshot credits](../demo/ATTRIBUTION.md) · [Checksums](../demo/files.json) |

## What a case looks like

[![Near Abadan, the investigator can compare natural colour and shortwave infrared imagery, review the historical baseline and check the forecast.](images/abadan.jpg)](https://heatprint.onrender.com/cases/kuwait__815_3362)

Drag the divider to compare two views of the same Sentinel-2 scene. The square marks the grid cell. Select **History and forecast** to check the outcome, then **Evidence** to see reasons for caution. The [report](https://heatprint.onrender.com/cases/kuwait__815_3362/report) exports the same findings.

## Credits and scope

Mahij Gosai and Preeti Gorial built HEATPRINT for ForgeHacks December 2026. Development and review tools included Cursor, Grok Build, ChatGPT and Claude. The public release imports local revision `8a5fa58`. The orbital artwork is illustrative. The banner uses Natural Earth outlines and the project's Anton and Source Sans 3 lettering.

The [MIT licence](../LICENSE) covers the project code. [Data sources and usage terms](data-sources.md), [Anton](../server/fonts/OFL-Anton.txt) and [Source Sans 3](../server/fonts/OFL-SourceSans3.txt) have separate notices.
