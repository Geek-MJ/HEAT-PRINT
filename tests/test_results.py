"""Guard against plausible mistakes in the public benchmark reports."""

import pytest

from scripts.verify_results import read, verify


@pytest.fixture
def reports():
    return (read("evaluation/evaluation.json"), read("ranking_comparison/results.json"),
            read("risk_v2/checks.json"), read("risk_v3/noaa.json"))


def test_published_results_agree(reports):
    verify(*reports)


def test_rejects_training_region_in_test(reports):
    result, _, splits, _ = reports
    splits["fit"]["regions"].append(result["cohort"]["regions"][0])
    with pytest.raises(ValueError, match="Region overlap"):
        verify(*reports)


def test_rejects_unequal_budget(reports):
    reports[0]["ranking"]["power"]["selected"] += 1
    with pytest.raises(ValueError, match="Unequal review budget"):
        verify(*reports)


def test_rejects_disagreement_across_reports(reports):
    reports[1]["pooled"]["ml"]["elevated_found"] += 1
    with pytest.raises(ValueError, match="Published counts disagree"):
        verify(*reports)
