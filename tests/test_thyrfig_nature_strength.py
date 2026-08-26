"""Contracts for Expert Team versus ThyroPADA Nature-strength figures."""

from __future__ import annotations

import csv
from pathlib import Path
from unittest.mock import patch

import matplotlib.pyplot as plt
import pytest
from matplotlib.axes import Axes

from scripts import thyrfig_nature_strength as figure_module
from scripts.nature_strength.common import add_panel_label
from scripts.nature_strength.figure1 import _metric_bar_chart, _operating_tradeoff
from scripts.nature_strength.figure2 import _difficulty_panel, render_figure2_hard_uncertainty
from scripts.nature_strength.render import _write_difficulty_accuracy_csv


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    """Write a deterministic CSV fixture."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _team_score_rows() -> list[dict[str, str]]:
    """Return a cohort with every class represented in each difficulty tercile."""
    truths = (0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1)
    team_scores = (0.3, 0.7, 0.3, 0.7, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0)
    ai_scores = (0.1, 0.9, 0.8, 0.6, 0.1, 0.9, 0.8, 0.6, 0.1, 0.9, 0.1, 0.6)
    return [
        {
            "question_id": f"{index:02d}",
            "truth": str(truth),
            "ai_bal_p1": str(ai_score),
            "expert_stack_oof": str(team_score),
            "fold": "0",
        }
        for index, (truth, team_score, ai_score) in enumerate(
            zip(truths, team_scores, ai_scores, strict=True),
            start=1,
        )
    ]


def _raw_score_rows() -> list[dict[str, str]]:
    """Return matching four-reader inputs used only to derive difficulty strata."""
    truths = (0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1)
    scores = (0.3, 0.7, 0.3, 0.7, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0)
    return [
        {
            "question_id": f"{index:02d}",
            "truth": str(truth),
            "s_赵华": str(score),
            "s_霍媛媛": str(score),
            "s_袁莉": str(score),
            "s_范萍": str(score),
        }
        for index, (truth, score) in enumerate(zip(truths, scores, strict=True), start=1)
    ]


def test_build_expert_team_figure_data_uses_one_team_and_all_requested_metrics(
    tmp_path: Path,
) -> None:
    """Given paired scores, expose only Expert Team and ThyroPADA with PPV and NPV."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())

    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)

    assert data.method_labels == ("Expert Team", "ThyroPADA")
    assert data.metric_labels == (
        "Accuracy",
        "AUC",
        "Sensitivity",
        "Specificity",
        "PPV",
        "NPV",
    )
    assert data.metrics["Expert Team"].ppv == pytest.approx(1.0)
    assert data.metrics["ThyroPADA"].ppv == pytest.approx(0.75)
    assert data.metrics["ThyroPADA"].npv == pytest.approx(1.0)
    assert data.roc.ai_auc == pytest.approx(data.metrics["ThyroPADA"].auc)
    assert data.roc.team_auc == pytest.approx(data.metrics["Expert Team"].auc)
    assert data.roc.delta_auc == pytest.approx(data.roc.ai_auc - data.roc.team_auc)
    assert 0.0 <= data.roc.delong_p <= 1.0
    assert data.roc.team_fpr[0] == pytest.approx(0.0)
    assert data.roc.ai_fpr[0] == pytest.approx(0.0)


def test_difficulty_data_reports_accuracy_for_both_methods(
    tmp_path: Path,
) -> None:
    """Difficulty strata expose strict accuracy rather than discordant-only shares."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())

    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)

    assert tuple(item.label for item in data.difficulty) == ("Easy", "Medium", "Hard")
    assert tuple(item.team_accuracy_pct for item in data.difficulty) == (100.0, 100.0, 100.0)
    assert tuple(item.ai_accuracy_pct for item in data.difficulty) == (100.0, 75.0, 75.0)


def test_render_figure1_performance_uses_team_label_and_requested_metric_labels(
    tmp_path: Path,
) -> None:
    """Given team data, export editable figure text without individual-reader labels."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())
    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)

    figure_module.render_figure1_performance(data, tmp_path)

    svg = (tmp_path / "figure1_sensitivity_malignant_rescue.svg").read_text(encoding="utf-8")
    assert "Expert Team" in svg
    assert "ThyroPADA" in svg
    assert "PPV" in svg
    assert "NPV" in svg
    assert "Zhao" not in svg
    assert "Huo" not in svg
    assert "Yuan" not in svg
    assert "Fan" not in svg
    assert "majority" not in svg.lower()


def test_metric_panel_uses_grouped_bars_for_the_two_methods(
    tmp_path: Path,
) -> None:
    """The six-metric comparison panel must use two method bar series."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())
    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)
    figure, axis = plt.subplots()
    try:
        with (
            patch.object(Axes, "bar", autospec=True) as bar_mock,
            patch.object(Axes, "scatter", autospec=True) as scatter_mock,
            patch.object(Axes, "legend", autospec=True),
            patch.object(Axes, "grid", autospec=True) as grid_mock,
        ):
            _metric_bar_chart(axis, data)

        assert bar_mock.call_count == 2
        scatter_mock.assert_not_called()
        grid_mock.assert_not_called()
    finally:
        plt.close(figure)


def test_metric_panel_keeps_category_labels_horizontal(tmp_path: Path) -> None:
    """Panel starts with AUC, places Accuracy second, and keeps labels upright."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())
    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)
    figure, axis = plt.subplots()
    try:
        _metric_bar_chart(axis, data)

        labels = axis.get_xticklabels()
        assert [label.get_text() for label in labels] == [
            "AUC",
            "Accuracy",
            "Sensitivity",
            "Specificity",
            "PPV",
            "NPV",
        ]
        assert [label.get_rotation() for label in labels] == [0.0] * 6
    finally:
        plt.close(figure)


def test_metric_panel_centers_value_labels_over_each_bar(tmp_path: Path) -> None:
    """Bar values use one centered alignment instead of opposing text anchors."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())
    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)
    figure, axis = plt.subplots()
    try:
        _metric_bar_chart(axis, data)

        assert {label.get_horizontalalignment() for label in axis.texts[1:]} == {"center"}
    finally:
        plt.close(figure)


def test_panel_typography_uses_one_baseline_and_supported_weights(tmp_path: Path) -> None:
    """Panel letters align with titles and point labels avoid unsupported medium weight."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())
    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)
    figure, axis = plt.subplots()
    try:
        axis.set_title("Panel title", loc="left")
        add_panel_label(axis, "a")
        panel_label = axis.texts[-1]
        title = axis._left_title
        panel_baseline = panel_label.get_transform().transform(panel_label.get_position())[1]
        title_baseline = title.get_transform().transform(title.get_position())[1]
        assert panel_baseline == pytest.approx(title_baseline)
        assert panel_label.get_verticalalignment() == "baseline"

        axis.clear()
        _operating_tradeoff(axis, data)
        assert {label.get_fontweight() for label in axis.texts[1:]} == {"normal"}
    finally:
        plt.close(figure)


def test_difficulty_panel_uses_accuracy_labels(
    tmp_path: Path,
) -> None:
    """The difficulty panel describes strict accuracy for each method."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())
    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)

    render_figure2_hard_uncertainty(data, tmp_path)

    svg = (tmp_path / "figure2_hard_uncertain_rescue.svg").read_text(encoding="utf-8")
    assert "Accuracy by difficulty" in svg
    assert "Strict accuracy (%)" in svg
    assert "Paired ROC" in svg
    assert "False-positive rate" in svg
    assert "True-positive rate" in svg
    assert "ΔAUC" in svg
    assert "DeLong" in svg
    assert "Complementarity mosaic" not in svg
    assert "Discordant correctness" not in svg
    assert svg.index(">Easy<") < svg.index(">Medium<") < svg.index(">Hard<")


def test_difficulty_panel_has_no_internal_grid_or_legend_overlap(
    tmp_path: Path,
) -> None:
    """The difficulty panel leaves its plotting area clean for the bars."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())
    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)
    figure, axis = plt.subplots()
    try:
        with (
            patch.object(Axes, "grid", autospec=True) as grid_mock,
            patch.object(Axes, "legend", autospec=True) as legend_mock,
        ):
            _difficulty_panel(axis, data)

        grid_mock.assert_not_called()
        legend_mock.assert_not_called()
    finally:
        plt.close(figure)


def test_difficulty_accuracy_source_data_matches_display_order(
    tmp_path: Path,
) -> None:
    """The difficulty source table follows the Easy-to-Hard figure order."""
    team_scores = tmp_path / "team_scores.csv"
    raw_scores = tmp_path / "raw_scores.csv"
    _write_csv(team_scores, _team_score_rows())
    _write_csv(raw_scores, _raw_score_rows())
    data = figure_module.build_expert_team_figure_data(team_scores, raw_scores)

    path = _write_difficulty_accuracy_csv(data, tmp_path)

    rows = list(csv.DictReader(path.open(encoding="utf-8", newline="")))
    assert [row["difficulty"] for row in rows] == ["Easy", "Medium", "Hard"]
    assert rows[0]["Expert Team accuracy (%)"] == "100.0"
    assert rows[0]["ThyroPADA accuracy (%)"] == "100.0"
    assert rows[2]["Expert Team accuracy (%)"] == "100.0"
    assert rows[2]["ThyroPADA accuracy (%)"] == "75.0"
