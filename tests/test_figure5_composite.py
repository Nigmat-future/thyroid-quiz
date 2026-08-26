"""Contracts for the schematic-led Expert Team Figure 5 composite."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import fitz
import pytest

from scripts.nature_strength.figure5 import SCHEMATIC_CLIP, render_figure5_composite
from scripts.nature_strength.models import (
    AssistanceSummary,
    ComplementarityCounts,
    DiagnosticMetrics,
    DifficultyComparison,
    ExpertTeamFigureData,
    RocComparison,
)


def _metrics(**overrides: float | int) -> DiagnosticMetrics:
    """Build one metrics row with optional overrides."""
    values = {
        "n": 2000,
        "diagnostic_n": 1800,
        "accuracy": 0.837,
        "auc": 0.897,
        "sensitivity": 0.667,
        "specificity": 0.989,
        "ppv": 0.931,
        "npv": 0.931,
    }
    values.update(overrides)
    return DiagnosticMetrics(**values)  # type: ignore[arg-type]


def _roc() -> RocComparison:
    """Return a compact paired-ROC fixture with ThyroPADA slightly ahead."""
    return RocComparison(
        team_fpr=(0.0, 0.25, 1.0),
        team_tpr=(0.0, 0.70, 1.0),
        ai_fpr=(0.0, 0.15, 1.0),
        ai_tpr=(0.0, 0.85, 1.0),
        team_auc=0.897,
        ai_auc=0.922,
        delta_auc=0.025,
        delong_p=0.0047,
    )


def _sample_data() -> ExpertTeamFigureData:
    """Return a compact auditable fixture for Figure 5 layout tests."""
    team = _metrics()
    ai = _metrics(
        accuracy=0.781,
        auc=0.922,
        sensitivity=0.883,
        specificity=0.749,
        ppv=0.521,
        npv=0.954,
    )
    assisted = _metrics(accuracy=0.923, sensitivity=0.90, specificity=0.93, ppv=0.80, npv=0.96)
    return ExpertTeamFigureData(
        method_labels=("Expert Team", "ThyroPADA"),
        metric_labels=("Accuracy", "AUC", "Sensitivity", "Specificity", "PPV", "NPV"),
        metrics={"Expert Team": team, "ThyroPADA": ai},
        team_missed_malignancies=256,
        ai_recovered_team_misses=216,
        difficulty=(
            DifficultyComparison("Easy", 95.9, 77.6),
            DifficultyComparison("Medium", 95.5, 77.2),
            DifficultyComparison("Hard", 59.5, 79.5),
        ),
        abstained_n=203,
        ai_correct_when_team_abstains=177,
        abstained_malignant_n=148,
        ai_correct_when_team_abstains_malignant=139,
        quadrants=ComplementarityCounts(1300, 262, 373, 65),
        roc=_roc(),
        assistance=AssistanceSummary(
            assisted_n=200,
            rescue=173,
            harm=0,
            baseline=team,
            assisted=assisted,
            hard_team=_metrics(sensitivity=0.795),
            hard_ai=_metrics(sensitivity=0.930),
        ),
    )


def _tiny_schematic(path: Path) -> None:
    """Write a minimal vector schematic PDF with a green content frame."""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.draw_rect(SCHEMATIC_CLIP, color=None, fill=(0.94, 0.97, 0.96))
    page.insert_text(
        (SCHEMATIC_CLIP.x0 + 20, SCHEMATIC_CLIP.y0 + 40),
        "Expert Team Label Consensus Workflow",
        fontsize=12,
        color=(0.15, 0.15, 0.15),
    )
    document.save(path)
    document.close()


def test_render_figure5_composite_writes_vector_outputs(tmp_path: Path) -> None:
    """Given schematic + metrics, emit editable quantitative vectors and one composite PDF."""
    schematic = tmp_path / "schematic.pdf"
    _tiny_schematic(schematic)

    with patch("matplotlib.pyplot.show"):
        paths = render_figure5_composite(_sample_data(), schematic, tmp_path)

    stems = {path.name for path in paths}
    assert "figure5_panels_b_to_g.pdf" in stems or "figure5_panels_b_to_f.pdf" in stems
    assert "figure5_expert_team_composite.pdf" in stems

    composite = tmp_path / "figure5_expert_team_composite.pdf"
    with fitz.open(composite) as document:
        assert len(document) == 1
        page = document[0]
        assert page.rect.width == pytest.approx(595.2755905511812, abs=0.2)
        assert page.rect.height == pytest.approx(841.8897637795277, abs=0.2)
        text = page.get_text()
        assert "a" in text
        assert "Performance at the pre-specified operating point" in text
        assert "Accuracy by difficulty" in text
        assert "Hard-case sensitivity" in text
        assert "Paired ROC" in text
        assert "Complementarity mosaic" not in text
        assert "Extended evidence" not in text
        assert "Waterfall of consensus errors" not in text

    quantitative = tmp_path / "figure5_panels_b_to_g.pdf"
    with fitz.open(quantitative) as document:
        page = document[0]
        abstention = page.search_for("When Expert Team abstains")
        performance = page.search_for("Performance at the pre-specified operating point")
        assert abstention and performance
        assert abstention[0].x0 < performance[0].x0
        assert "not the mean of individual physicians" in page.get_text()
