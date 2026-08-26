"""Regression tests for the four-expert versus ThyroPADA figure."""

from __future__ import annotations

import matplotlib.pyplot as plt

from scripts import plot_expert_stacking_vs_thyropada as figure_module


def test_draw_roc_uses_the_expert_blue_from_direct_comparison() -> None:
    """Individual expert ROC curves and their legend must share the expert blue."""
    scores = figure_module.load_scores()
    comparison = figure_module.Comparison(
        0.922, 0.896, (0.9, 0.94), (0.88, 0.91), 0.026, (0.01, 0.04)
    )
    figure, axis = plt.subplots()

    figure_module.draw_roc(axis, scores, comparison)

    assert [line.get_color() for line in axis.lines[:4]] == ["#4878B7"] * 4
    assert axis.get_legend_handles_labels()[0][1].get_color() == "#4878B7"
    plt.close(figure)
