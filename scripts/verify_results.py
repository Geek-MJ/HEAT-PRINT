"""Cross-check published HEATPRINT aggregates without raw satellite files or model weights."""

import json
from pathlib import Path

REPORTS = Path(__file__).resolve().parents[1] / "reports"
OVERLAP = {"model": "ml", "ratio": "anomaly", "power": "intensity", "queue": "heatprint"}


def read(name):
    return json.loads((REPORTS / name).read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(result, previous, splits, model):
    cohort = result["cohort"]
    regions = set(cohort["regions"])
    for split in ("fit", "cal", "dev"):
        require(regions.isdisjoint(splits[split]["regions"]), f"Region overlap with {split}")
    require(result["model"]["sha256"] == previous["model_sha256"] == model["sha"],
            "Reports refer to different model artifacts")
    require(regions == set(previous["cohort"]["region_names"]) == set(result["by_region"]),
            "Evaluation regions disagree")
    for field in ("pairs", "elevated", "not_seen_again", "target_days"):
        require(cohort[field] == previous["cohort"][field], f"Cohorts disagree on {field}")
    for field in ("pairs", "elevated"):
        total = sum(region[field] for region in result["by_region"].values())
        require(total == cohort[field], f"Regional {field} do not sum to the cohort")

    budget = (cohort["pairs"] + 9) // 10
    for name, row in result["ranking"].items():
        hits = row["elevated_in_top_tenth"]
        require(row["selected"] == budget, f"Unequal review budget for {name}")
        require(0 <= hits <= min(budget, cohort["elevated"]), f"Invalid count for {name}")
        require(round(hits / budget, 4) == row["rate"], f"Incorrect rate for {name}")
        if name in OVERLAP:
            old = previous["pooled"][OVERLAP[name]]
            require((old["reviewed"], old["elevated_found"]) == (budget, hits),
                    f"Published counts disagree for {name}")


def main():
    result = read("evaluation/evaluation.json")
    splits = read("risk_v2/checks.json")
    verify(result, read("ranking_comparison/results.json"), splits, read("risk_v3/noaa.json"))
    for name, label in (("fit", "Training"), ("cal", "Calibration")):
        print(f"{label}: {splits[name]['pairs']:,} pairs in {len(splits[name]['regions'])} regions")
    cohort = result["cohort"]
    print(f"Test: {cohort['elevated']:,} elevated in {cohort['pairs']:,} pairs "
          f"across {len(cohort['regions'])} held-out regions")
    for row in result["ranking"].values():
        print(f"{row['label']:<36} {row['elevated_in_top_tenth']:>3}/{row['selected']} "
              f"({row['rate']:.1%})")
    print("Stored aggregates agree. No predictions were rerun.")


if __name__ == "__main__":
    main()
