"""Regression tests for the expert-average operating-metrics figure."""

from __future__ import annotations

import pytest

from scripts import plot_expert_average_metrics as figure_module


def test_load_comparison_metrics_averages_four_individual_readers() -> None:
    """The expert comparator must be the arithmetic mean, never a stacked reader."""
    comparison = figure_module.load_comparison_metrics()

    assert comparison.expert["AUC"] == pytest.approx(0.8964866286)
    assert comparison.expert["Accuracy"] == pytest.approx(0.828)
    assert comparison.expert["Uncertain rate"] == pytest.approx(0.111625)
    assert comparison.thyropada["AUC"] == pytest.approx(0.9223963417)
    assert comparison.thyropada["Uncertain rate"] == pytest.approx(0.0)
