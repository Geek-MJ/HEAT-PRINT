# HEATPRINT scientific model card — 24 December 2026
## Scope
Permian pilot (-104,31,-102,33), 1 km UTM cells (not facility boundaries). NASA FIRMS VIIRS NOAA-20/21 observation power is FRP in MW, not gas volume or emissions. Global GEM and World Bank records are context, not ground-truth labels; Gemini-style explanations or LLMs must not invent attribution. Copernicus gases and CAMS regional forecasts remain separate contextual layers; no aligned history justifies their use as regressors yet.

## Data and validation
Frozen initial audit: 20,297 valid unique thermal detections (19,052 in 2025), 469 DBSCAN clusters, 29 persistent largely unmatched cluster leads. Candidate association means proximity only. World Bank duplicate site-year groups: 448, zero conflicts in checked numeric measurements, collapsed for numeric comparisons; no duplicate groups inside pilot. Clean measurements retain repeat flag and exclude metadata ambiguity.

Forecast target: median observed cell FRP next calendar day, only pairs with detections on both days. Split by target date: Jan-Aug 2025 train 1,903; Sep-Oct validation 834; Nov-Dec held-out 970. No future registry info used as model inputs. Sequence features cover seven observed days, with time gaps and missing masks.

| Method | Validation MAE MW | 2025 test MAE MW | Independent 2026 NRT MAE MW |
|---|---:|---:|---:|
| Persistence | 0.799 | 0.741 | 0.638 |
| Rolling median (7 observations) | 0.726 | 0.636 | 0.557 |
| Ridge | 0.839 | 0.658 | 0.507 |
| HistGradientBoosting | 0.750 | 0.664 | 0.478 |
| Random Forest | 0.717 | 0.639 | 0.468 |
| Temporal Fusion GRU | 0.721 | 0.637 | 0.483 |
| Temporal Fusion LSTM (exploratory) | 0.741 | 0.642 | 0.491 |

RF validation winner. 2025 test difference vs rolling median not conclusive (date-block bootstrap 95% CI -0.031 to +0.027 MW improvement). LSTM added after original benchmark; no retrospective model selection. Separate frozen-model NRT check: 392 independent target-date pairs (Oct 28-Dec 23 2026), RF ~15.9% lower MAE than rolling reference. No refitting or selection from this evaluation. Keep baseline and RF side by side as reference and experimental model. More independent regions/periods and uncertainty calibration needed before deployment. LightGBM attempt crashed in native execution; not evaluated or ranked.

Anomaly scoring: historical log-power difference to median of previous 14 observed days, Isolation Forest, denoising bottleneck autoencoder. Synthetic sensitivity test on 1,885 unlabelled original test observations and paired 2x/3x/5x changes. 3x original-vs-perturbed AUROC: 0.924 historical log ratio; 0.752 Isolation Forest; 0.698 autoencoder. Not real-world accuracy, false positive rate or verified anomaly detection. Transparent historical score is primary, ML scores complementary. No illegal-flare claims.

## Live inference
As of 2026-12-24 15:32 UTC: 2,480 unique NRT detections Oct 25-Dec 24 (54 observed dates); Dec 24 incomplete day: 52 detections/33 cells, unscored. Dec 23: 24 detections/15 cells, 7 scored and 8 insufficient history, 0 priority flags. A completed UTC day can still have late-arriving or incomplete satellite coverage. 453 scored cell-days total. Never confuse zero flags with no anomalies or no pollution. Refresh via NASA area API and score; use partial-day label, no data label, and source timestamp. Models trained on standard product, live NRT inference exploratory.
