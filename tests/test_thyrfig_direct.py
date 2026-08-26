"""Integration tests for the paired direct-comparison figure."""

from __future__ import annotations

import warnings
from pathlib import Path

from scripts.thyrfig_direct import render_direct_comparison
from scripts.thyropada_figure_metrics import CohortRecord


def test_render_direct_comparison_when_paired_records_are_available(tmp_path: Path) -> None:
    """Given paired AI and reader scores, export editable and preview figure formats."""
    records = (
        CohortRecord(1, 0, 0.05, 0.00, 0.00, 0.30, 0.00, 0.00),
        CohortRecord(2, 0, 0.35, 0.30, 0.30, 0.50, 0.30, 0.30),
        CohortRecord(3, 1, 0.70, 0.70, 0.70, 0.50, 0.70, 0.70),
        CohortRecord(4, 1, 0.95, 1.00, 1.00, 0.70, 1.00, 1.00),
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        result = render_direct_comparison(
            records, tmp_path / "figure1_direct_comparison", bootstrap_iterations=10
        )

    assert result.metrics["ThyroPADA"].n == 4
    assert result.pdf_path.exists()
    assert result.png_path.exists()
    assert result.svg_path.exists()
