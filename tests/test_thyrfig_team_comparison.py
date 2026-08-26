"""Export contract for the stacked expert-team versus ThyroPADA figure."""

from __future__ import annotations

import csv
import warnings
from pathlib import Path

from scripts.thyrfig_team_comparison import render_team_comparison


def test_render_team_comparison_exports_a_multiformat_figure(tmp_path: Path) -> None:
    """The four-doctor stack is rendered as one clinical team answer against AI."""
    source = tmp_path / "expert_stack.csv"
    rows = [
        {"question_id": "1", "truth": "0", "ai_bal_p1": "0.2", "expert_stack_oof": "0.1"},
        {"question_id": "2", "truth": "0", "ai_bal_p1": "0.8", "expert_stack_oof": "0.3"},
        {"question_id": "3", "truth": "1", "ai_bal_p1": "0.7", "expert_stack_oof": "0.6"},
        {"question_id": "4", "truth": "1", "ai_bal_p1": "0.9", "expert_stack_oof": "0.8"},
    ]
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        paths = render_team_comparison(source, tmp_path / "figure1", bootstrap_iterations=10)

    assert all(path.exists() for path in paths)
