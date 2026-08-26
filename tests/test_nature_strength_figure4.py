"""Contracts for the selective-collaboration dose-response figure."""

from __future__ import annotations

import csv
from pathlib import Path

from scripts.nature_strength.figure4 import render_figure4_selective_collaboration

FIELDS = (
    "strategy",
    "reader",
    "stratum",
    "n",
    "diagnostic_n",
    "diagnostic_coverage",
    "coverage",
    "assisted_n",
    "rescue",
    "harm",
    "net_gain",
    "net_correct_per_100_assisted",
    "auc",
    "accuracy",
    "sensitivity",
    "specificity",
    "ppv",
    "npv",
)


def _write_strategy_rows(path: Path) -> None:
    """Write one all-case row for every policy used by the figure."""
    values = {
        "team_baseline": (0, 0, 0, 0, 0.897, 0.837, 0.667, 0.989, 0.931, 0.931),
        "low_confidence_10": (200, 173, 0, 173, 0.902, 0.923, 0.751, 0.978, 0.912, 0.927),
        "low_confidence_25": (500, 205, 50, 155, 0.904, 0.914, 0.740, 0.974, 0.886, 0.927),
        "low_confidence_50": (1000, 227, 162, 65, 0.900, 0.869, 0.782, 0.922, 0.804, 0.937),
        "fusion_alpha_025": (2000, 176, 0, 176, 0.950, 0.925, 0.756, 0.981, 0.918, 0.935),
        "fusion_alpha_050": (2000, 207, 38, 169, 0.952, 0.921, 0.761, 0.976, 0.900, 0.940),
        "ai_reference": (2000, 262, 373, -111, 0.922, 0.781, 0.883, 0.749, 0.521, 0.954),
    }
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for strategy, (
            assisted, rescue, harm, net_gain, auc, accuracy, sensitivity, specificity, ppv, npv
        ) in values.items():
            writer.writerow(
                {
                    "strategy": strategy,
                    "reader": "Expert Team",
                    "stratum": "all",
                    "n": "2000",
                    "diagnostic_n": "2000",
                    "diagnostic_coverage": "1.0",
                    "coverage": str(assisted / 2000),
                    "assisted_n": str(assisted),
                    "rescue": str(rescue),
                    "harm": str(harm),
                    "net_gain": str(net_gain),
                    "net_correct_per_100_assisted": "0",
                    "auc": str(auc),
                    "accuracy": str(accuracy),
                    "sensitivity": str(sensitivity),
                    "specificity": str(specificity),
                    "ppv": str(ppv),
                    "npv": str(npv),
                }
            )


def test_selective_collaboration_figure_exports_source_data_and_editable_text(
    tmp_path: Path,
) -> None:
    """The dose-response figure contains all fixed policies and its source table."""
    metrics_path = tmp_path / "strategy_metrics.csv"
    _write_strategy_rows(metrics_path)

    paths = render_figure4_selective_collaboration(metrics_path, tmp_path)

    assert (tmp_path / "figure4_selective_collaboration.pdf").exists()
    assert (tmp_path / "figure4_selective_collaboration.png").exists()
    assert (tmp_path / "expert_team_selective_collaboration_metrics.csv").exists()
    assert len(paths) == 5
    svg = (tmp_path / "figure4_selective_collaboration.svg").read_text(encoding="utf-8")
    assert "Targeted AI routing" in svg
    assert "Performance" in svg
    assert "Route 10%" in svg
    assert "AI all cases" in svg
    assert "R1" not in svg
