"""Contracts for AI assistance of a single stacked consultation output."""

from __future__ import annotations

import csv
from pathlib import Path

from scripts.integrated.expert_stack_assistance import run_team_assistance


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_team_assistance_emits_predefined_team_and_ai_policies(tmp_path: Path) -> None:
    """One stacked team answer receives fixed confidence-based AI assistance policies."""
    stack = tmp_path / "stack.csv"
    raw = tmp_path / "raw.csv"
    output = tmp_path / "out"
    stack_rows = []
    raw_rows = []
    for index in range(12):
        truth = int(index >= 6)
        stack_rows.append(
            {
                "question_id": str(index),
                "truth": str(truth),
                "ai_bal_p1": str(0.8 if truth else 0.2),
                "expert_stack_oof": str(0.55 if index in (1, 8) else (0.8 if truth else 0.2)),
                "fold": str(index % 3),
            }
        )
        raw_rows.append(
            {
                "question_id": str(index),
                "truth": str(truth),
                "s_赵华": "0.5" if index in (1, 8) else ("0.7" if truth else "0.3"),
                "s_霍媛媛": "0.5" if index in (1, 8) else ("0.7" if truth else "0.3"),
                "s_袁莉": "0.5" if index in (1, 8) else ("0.7" if truth else "0.3"),
                "s_范萍": "0.5" if index in (1, 8) else ("0.7" if truth else "0.3"),
            }
        )
    _write_csv(stack, list(stack_rows[0]), stack_rows)
    _write_csv(raw, list(raw_rows[0]), raw_rows)

    payload = run_team_assistance(stack, raw, output)

    assert payload["n"] == 12
    assert payload["team_definition"]["ai_feature_included"] is False
    metrics_path = output / "expert_stack_strategy_metrics.csv"
    with metrics_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert {"team_baseline", "low_confidence_10", "fusion_alpha_050"} <= {
        row["strategy"] for row in rows
    }
    assert {"all", "easy", "mid", "hard"} <= {row["stratum"] for row in rows}
