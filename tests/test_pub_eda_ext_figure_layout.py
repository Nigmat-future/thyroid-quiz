"""Regression tests for publication figure layout."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from scripts import pub_eda_ext_difficulty_time_learning as figure_module


def _base_difficulty_cells() -> list[dict]:
    return [
        {
            "years": "初级(<10年)",
            "difficulty": "易",
            "auc": 0.96,
            "accuracy": 0.89,
            "uncertain": 0.05,
        },
        {
            "years": "初级(<10年)",
            "difficulty": "中",
            "auc": 0.85,
            "accuracy": 0.67,
            "uncertain": 0.13,
        },
        {
            "years": "初级(<10年)",
            "difficulty": "难",
            "auc": 0.44,
            "accuracy": 0.33,
            "uncertain": 0.18,
        },
        {
            "years": "高级(≥10年)",
            "difficulty": "易",
            "auc": 0.99,
            "accuracy": 0.96,
            "uncertain": 0.04,
        },
        {
            "years": "高级(≥10年)",
            "difficulty": "中",
            "auc": 0.91,
            "accuracy": 0.74,
            "uncertain": 0.18,
        },
        {
            "years": "高级(≥10年)",
            "difficulty": "难",
            "auc": 0.51,
            "accuracy": 0.42,
            "uncertain": 0.24,
        },
    ]


def test_plot_difficulty_places_legend_below_chart_area(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    difficulty = {"cells": _base_difficulty_cells()}
    captured: list[Figure] = []

    def capture_figure(figure: Figure, stem: Path) -> None:
        del stem
        captured.append(figure)

    monkeypatch.setattr(figure_module, "save_pub", capture_figure)

    figure_module.plot_difficulty(difficulty, tmp_path / "fig_difficulty_years")

    assert len(captured) == 1
    figure = captured[0]
    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    assert figure.axes[0].get_legend() is None
    assert len(figure.legends) == 1

    renderer = canvas.get_renderer()
    legend_bounds = figure.legends[0].get_window_extent(renderer)
    first_axis_bounds = figure.axes[0].get_window_extent(renderer)
    assert legend_bounds.y1 < first_axis_bounds.y0


def test_thyropada_difficulty_cells_use_shared_question_bands() -> None:
    q_diff = {1: "易", 2: "中", 3: "难", 4: "难"}
    cases = [
        (1, 1, 0.9),
        (2, 0, 0.2),
        (3, 1, 0.6),
        (4, 0, 0.4),
        (99, 1, 0.99),  # unmatched question ignored
    ]
    cells = figure_module.thyropada_difficulty_cells(q_diff, cases)
    by_diff = {c["difficulty"]: c for c in cells}
    assert by_diff["易"]["n"] == 1
    assert by_diff["中"]["n"] == 1
    assert by_diff["难"]["n"] == 2
    assert by_diff["易"]["accuracy"] == pytest.approx(1.0)
    assert by_diff["中"]["accuracy"] == pytest.approx(1.0)


def test_plot_difficulty_includes_thyropada_on_auc_and_accuracy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    difficulty = {
        "cells": _base_difficulty_cells(),
        "thyropada": [
            {"difficulty": "易", "n": 10, "auc": 0.97, "accuracy": 0.90},
            {"difficulty": "中", "n": 10, "auc": 0.88, "accuracy": 0.80},
            {"difficulty": "难", "n": 10, "auc": 0.70, "accuracy": 0.60},
        ],
    }
    captured: list[Figure] = []

    def capture_figure(figure: Figure, stem: Path) -> None:
        del stem
        captured.append(figure)

    monkeypatch.setattr(figure_module, "save_pub", capture_figure)
    figure_module.plot_difficulty(difficulty, tmp_path / "fig_difficulty_years")

    figure = captured[0]
    figure.canvas.draw()
    legend_text = "\n".join(t.get_text() for t in figure.legends[0].get_texts())
    assert "ThyroPADA" in legend_text
    assert "shared difficulty" in figure.texts[0].get_text()
    # Uncertainty panel keeps only Junior/Senior bars (2 containers), not AI.
    assert len(figure.axes[2].containers) == 2
    assert len(figure.axes[0].containers) == 3


def test_thyropada_learning_by_batch_matches_batch_question_ids() -> None:
    rows = [
        figure_module.Row("a", 1, 0, 0, 0.0, "确定不是癌", True, 3, "初级(<10年)"),
        figure_module.Row("a", 2, 0, 1, 1.0, "确定是癌", True, 3, "初级(<10年)"),
        figure_module.Row("b", 3, 1, 0, 0.0, "确定不是癌", True, 3, "高级(≥10年)"),
        figure_module.Row("b", 4, 1, 1, 1.0, "确定是癌", True, 3, "高级(≥10年)"),
    ]
    cases = [
        (1, 0, 0.1),
        (2, 1, 0.9),
        (3, 0, 0.2),
        (4, 1, 0.4),  # wrong at 0.5 threshold
        (99, 1, 0.99),
    ]
    series = figure_module.thyropada_learning_by_batch(rows, cases)
    assert [p["batch"] for p in series] == [1, 2]
    assert series[0]["accuracy"] == pytest.approx(1.0)
    assert series[0]["n"] == 2
    assert series[1]["accuracy"] == pytest.approx(0.5)


def test_plot_learning_adds_thyropada_per_batch_series(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    learn = {
        "series": [
            {"years": "初级(<10年)", "batch": 1, "accuracy": 0.55, "auc": 0.70, "uncertain": 0.15},
            {"years": "初级(<10年)", "batch": 2, "accuracy": 0.58, "auc": 0.72, "uncertain": 0.14},
            {"years": "高级(≥10年)", "batch": 1, "accuracy": 0.65, "auc": 0.80, "uncertain": 0.12},
            {"years": "高级(≥10年)", "batch": 2, "accuracy": 0.68, "auc": 0.82, "uncertain": 0.11},
        ],
        "adjusted_series": [
            {
                "years": "初级(<10年)",
                "batch": 1,
                "adjusted_accuracy": 0.56,
                "adjusted_auc": 0.71,
            },
            {
                "years": "初级(<10年)",
                "batch": 2,
                "adjusted_accuracy": 0.59,
                "adjusted_auc": 0.73,
            },
            {
                "years": "高级(≥10年)",
                "batch": 1,
                "adjusted_accuracy": 0.66,
                "adjusted_auc": 0.81,
            },
            {
                "years": "高级(≥10年)",
                "batch": 2,
                "adjusted_accuracy": 0.69,
                "adjusted_auc": 0.83,
            },
        ],
        "thyropada": [
            {"batch": 1, "accuracy": 0.80, "auc": 0.91, "n": 100},
            {"batch": 2, "accuracy": 0.75, "auc": 0.88, "n": 100},
        ],
        "thyropada_refs": {"accuracy": 0.78, "auc": 0.92},
    }
    captured: list[Figure] = []

    def capture_figure(figure: Figure, stem: Path) -> None:
        del stem
        captured.append(figure)

    monkeypatch.setattr(figure_module, "save_pub", capture_figure)
    figure_module.plot_learning(
        learn,
        tmp_path / "fig_learning_curve",
        thyropada_series=learn["thyropada"],
        thyropada_refs=learn["thyropada_refs"],
    )
    figure = captured[0]
    figure.canvas.draw()
    assert "Learning curve by batch and experience" in figure.texts[0].get_text()
    assert len(figure.axes) == 4
    assert all(axis.get_ylabel() != "Uncertainty rate" for axis in figure.axes)
    # Raw Acc / AUC have per-batch ThyroPADA.
    assert any("ThyroPADA" in str(line.get_label()) for line in figure.axes[0].get_lines())
    assert any("ThyroPADA" in str(line.get_label()) for line in figure.axes[1].get_lines())
    # Adjusted panels use pooled reference lines.
    assert any("pooled" in str(line.get_label()) for line in figure.axes[2].get_lines())
    assert any("pooled" in str(line.get_label()) for line in figure.axes[3].get_lines())
    ai_line = next(
        line for line in figure.axes[0].get_lines() if "ThyroPADA" in str(line.get_label())
    )
    assert len(ai_line.get_xdata()) == 2


def test_plot_learning_uses_roomy_two_column_layout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[Figure] = []

    def capture_figure(figure: Figure, stem: Path) -> None:
        del stem
        captured.append(figure)

    monkeypatch.setattr(figure_module, "save_pub", capture_figure)
    figure_module.plot_learning(
        {
            "series": [
                {
                    "years": "初级(<10年)",
                    "batch": 1,
                    "accuracy": 0.60,
                    "auc": 0.70,
                    "uncertain": 0.10,
                }
            ],
            "adjusted_series": [
                {
                    "years": "初级(<10年)",
                    "batch": 1,
                    "adjusted_accuracy": 0.61,
                    "adjusted_auc": 0.71,
                }
            ],
        },
        tmp_path / "fig_learning_curve",
    )

    positions = [axis.get_position() for axis in captured[0].axes]
    assert positions[0].width > 0.35
    assert positions[0].y0 == pytest.approx(positions[1].y0)
    assert positions[2].y0 == pytest.approx(positions[3].y0)
    assert positions[2].y0 < positions[0].y0
    assert positions[0].x0 == pytest.approx(positions[2].x0)
    assert positions[1].x0 == pytest.approx(positions[3].x0)


def test_adjusted_learning_series_includes_accuracy_and_auc() -> None:
    rows = [
        figure_module.Row(
            username="d1",
            question_id=1,
            batch_index=0,
            truth=0,
            score=0.2,
            answer="确定不是癌",
            is_correct=True,
            time_spent=10,
            years_bin="初级(<10年)",
        ),
        figure_module.Row(
            username="d1",
            question_id=2,
            batch_index=0,
            truth=1,
            score=0.8,
            answer="确定是癌",
            is_correct=True,
            time_spent=10,
            years_bin="初级(<10年)",
        ),
        figure_module.Row(
            username="d2",
            question_id=1,
            batch_index=1,
            truth=0,
            score=0.3,
            answer="倾向不是癌",
            is_correct=True,
            time_spent=12,
            years_bin="初级(<10年)",
        ),
        figure_module.Row(
            username="d2",
            question_id=2,
            batch_index=1,
            truth=1,
            score=0.7,
            answer="倾向是癌",
            is_correct=True,
            time_spent=12,
            years_bin="初级(<10年)",
        ),
        figure_module.Row(
            username="d3",
            question_id=3,
            batch_index=0,
            truth=0,
            score=0.1,
            answer="确定不是癌",
            is_correct=True,
            time_spent=8,
            years_bin="高级(≥10年)",
        ),
        figure_module.Row(
            username="d3",
            question_id=4,
            batch_index=0,
            truth=1,
            score=0.9,
            answer="确定是癌",
            is_correct=True,
            time_spent=8,
            years_bin="高级(≥10年)",
        ),
        figure_module.Row(
            username="d4",
            question_id=3,
            batch_index=1,
            truth=0,
            score=0.2,
            answer="确定不是癌",
            is_correct=True,
            time_spent=9,
            years_bin="高级(≥10年)",
        ),
        figure_module.Row(
            username="d4",
            question_id=4,
            batch_index=1,
            truth=1,
            score=0.85,
            answer="确定是癌",
            is_correct=True,
            time_spent=9,
            years_bin="高级(≥10年)",
        ),
    ]
    # Expand so difficulty terciles can form.
    extra = []
    for i in range(20):
        extra.append(
            figure_module.Row(
                username=f"e{i}",
                question_id=10 + i,
                batch_index=i % 2,
                truth=i % 2,
                score=0.2 + 0.6 * (i % 2),
                answer="确定不是癌" if i % 2 == 0 else "确定是癌",
                is_correct=True,
                time_spent=10,
                years_bin="初级(<10年)" if i < 10 else "高级(≥10年)",
            )
        )
    series = figure_module.adjusted_learning_series(rows + extra)
    assert series
    assert all("adjusted_accuracy" in p for p in series)
    assert any(p.get("adjusted_auc") is not None for p in series)


def test_plot_difficulty_renders_chinese_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    difficulty = {"cells": _base_difficulty_cells()}
    captured: list[Figure] = []

    def capture_figure(figure: Figure, stem: Path) -> None:
        del stem
        captured.append(figure)

    monkeypatch.setattr(figure_module, "save_pub", capture_figure)

    figure_module.plot_difficulty(
        difficulty, tmp_path / "fig_difficulty_years_zh", chinese=True
    )

    assert len(captured) == 1
    figure = captured[0]
    figure.canvas.draw()
    text = "\n".join(
        item.get_text()
        for axis in figure.axes
        for item in (*axis.get_xticklabels(), axis.yaxis.label)
    )
    text += "\n" + "\n".join(item.get_text() for item in figure.legends[0].get_texts())
    text += "\n" + figure.texts[0].get_text()

    assert "易" in text
    assert "中" in text
    assert "难" in text
    assert "曲线下面积（AUC）" in text
    assert "准确率" in text
    assert "不确定率" in text
    assert "初级（<10年）" in text
    assert "高级（≥10年）" in text
    assert "不同病例难度与经验分层的诊断表现" in text
