# Evaluation

**Elevated** means that the next day's median fire radiative power is at least twice the median of the previous seven observed days and at least 1 MW higher. A location not detected the next day has an unobserved outcome. It is excluded, never counted as normal.

## Does the model beat simple rules?

One command rebuilds everything in this section from the raw NASA files and the frozen model, and writes `reports/evaluation/evaluation.json` and two charts:

    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/evaluate.py

It needs the raw files and the model weights, which are not in the repository. The app and the README read the same JSON.

The test covers six regions excluded from training: 333 grid cells at 124 separate sites, from July to September 2026. There are 9,563 pairs of consecutive observed days, of which 797 (8.3%) were elevated. Each method selects its top 957. Intervals are 95% and come from resampling whole sites.

| Ranking method | Elevated among 957 | Rate (95% interval) | AUROC | Average precision |
|---|---:|---|---:|---:|
| **Frozen model** | **296** | **30.9% (25.8 to 35.4)** | 0.788 | 0.300 |
| Logistic regression, five features | 215 | 22.5% (16.9 to 26.5) | 0.623 | 0.190 |
| Ratio to own median | 201 | 21.0% (15.6 to 26.4) | 0.583 | 0.179 |
| Priority order in the app | 112 | 11.7% (7.5 to 17.1) | 0.694 | 0.161 |
| Current thermal power | 99 | 10.3% (6.7 to 14.1) | 0.500 | 0.095 |
| Days detected in 30 | 62 | 6.5% (3.0 to 9.7) | 0.425 | 0.070 |

The model leads the logistic regression by 8.5 percentage points (95% interval 6.3 to 11.7). About seven in ten of its top picks were still not elevated. In Brazil, the smallest top tenth (16), logistic regression found 6 and the model 5.

![Share of each method's top tenth that was elevated the next day](../reports/evaluation/top-tenth.png)

**The model and the priority order answer different questions.** The model ranks next-day rises. The priority order is a set of fixed rules that also looks for steady heat with no catalogued flare nearby. That heat is rarely followed by a rise: 7.2% of 1,565 such observations, compared with 39.9% of 263 corroborated rises with a high model rank. The order has not been checked against real investigation outcomes, so its value for investigators is not measured.

**This is not a new blind test.** These outcomes were first opened on 24 December 2026, after the model was locked. This run reproduces all 13,480 stored scores exactly and adds baselines. Nothing was tuned on the result.

`experiments/ranking_comparison/` holds an earlier comparison of the same observations. Its counts are identical. Its intervals are narrower because it resampled weeks, not sites.

### Why the app shows ranks, not percentages

Over all six regions the stated probabilities are close to what happened: 8.5% predicted, 8.3% observed. By region they are not. The ratio of predicted to observed runs from 0.67 in central Mexico to 1.68 in Upper Mesopotamia. A percentage for one location would look more certain than it is, so the app shows the rank within the region.

![Calibration by predicted probability](../reports/evaluation/calibration.png)

### Leakage checks

The run stops if a check fails. Features are identical when all later data is removed. The 30-day count ends on the origin day. Training ends on 31 August 2025 and model choice on 31 March 2026, before the first test day. No test region was used for training or choice. The model file still matches the checksum locked before the test. The flare catalogue ends in 2025.

## Other results

| Test | Result | Interpretation |
|---|---|---|
| Permian ranking, later dates, 2,547 pairs | 93 of 255 elevated, best simple rule 88 | Higher, not statistically conclusive |
| Three held-out countries, earlier V1 model | Argentina 11 of 25 (rule 12), Libya 11 of 46 (rule 15), Saudi Arabia 15 of 33 (rule 14) | A simple rule performed best in two of three |
| Permian conditional thermal power | Mean absolute error 0.874 MW compared with 0.910 MW, 4.0% lower (95% CI of the difference 0.011 to 0.062 MW) | Small improvement |
| Permian nominal 90% interval | Contained the observed value 85.8% of the time | Slightly too narrow |
| Conditional thermal power elsewhere | The trained model did not outperform a rolling median | The rolling median is used |
| 95% accuracy goal | Not achieved. 91.75%, while predicting "not elevated" for every observation scores 91.67% | Accuracy is not informative for uncommon events |

## Not tested

- Whether prioritised locations are flares, unlicensed activity or violations.
- Whether the priority order reduces analysts' review time.
- Whether near-real-time observations behave like the later standard product in every region.
