"""Regression tests for the individual-reader metrics detail page."""

from __future__ import annotations

import pytest

from scripts import plot_expert_metric_details as figure_module


def test_load_metric_details_keeps_each_expert_and_thyropada_separate() -> None:
    """The detail table must expose four individual readers plus ThyroPADA."""
    rows = figure_module.load_metric_details()
    by_label = {row.label: row for row in rows}

    assert tuple(row.label for row in rows) == (
        "AUC",
        "Accuracy",
        "Sensitivity",
        "Specificity",
        "PPV",
        "NPV",
        "Uncertain rate",
    )
    assert by_label["AUC"].expert_values == pytest.approx(
        (0.9009707217, 0.9003148849, 0.8934362244, 0.8912246816)
    )
    assert by_label["AUC"].thyropada_value == pytest.approx(0.9223963417)
    assert by_label["Uncertain rate"].expert_values == pytest.approx(
        (0.1165, 0.1175, 0.099, 0.1135)
    )
