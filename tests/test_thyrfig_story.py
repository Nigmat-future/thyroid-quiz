"""Export contract for the narrative ThyroPADA–physician figure set."""

from __future__ import annotations

import csv
import warnings
from pathlib import Path

from scripts.thyrfig_story_assistance import render_story_assistance
from scripts.thyrfig_story_complementarity import render_story_complementarity
from scripts.thyrfig_story_team import render_story_team_comparison


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_story_figures_export_vector_and_preview_formats(tmp_path: Path) -> None:
    """Narrative figures retain their PDF, SVG, and PNG export contract."""
    scores = tmp_path / "scores.csv"
    cases = tmp_path / "cases.csv"
    strategies = tmp_path / "strategies.csv"
    _write_csv(scores, _score_rows())
    _write_csv(cases, _case_rows())
    _write_csv(strategies, _strategy_rows())

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        exports = (
            *render_story_team_comparison(scores, tmp_path / "story_1", bootstrap_iterations=10),
            *render_story_complementarity(cases, tmp_path / "story_2"),
            *render_story_assistance(strategies, tmp_path / "story_3"),
        )

    assert all(path.exists() and path.stat().st_size > 0 for path in exports)


def _score_rows() -> list[dict[str, str]]:
    return [
        {"question_id": "1", "truth": "0", "ai_bal_p1": "0.1", "expert_stack_oof": "0.1"},
        {"question_id": "2", "truth": "0", "ai_bal_p1": "0.7", "expert_stack_oof": "0.2"},
        {"question_id": "3", "truth": "1", "ai_bal_p1": "0.8", "expert_stack_oof": "0.6"},
        {"question_id": "4", "truth": "1", "ai_bal_p1": "0.9", "expert_stack_oof": "0.7"},
    ]


def _case_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for reader in ("赵华", "霍媛媛", "袁莉", "范萍"):
        for difficulty, score, doctor_ok, ai_ok in (
            ("hard", "0.5", "0", "1"),
            ("mid", "0.3", "1", "0"),
            ("easy", "1.0", "1", "1"),
        ):
            rows.append(
                {
                    "question_id": f"{reader}-{difficulty}",
                    "reader": reader,
                    "difficulty": difficulty,
                    "doctor_score": score,
                    "doctor_abstained": str(int(score == "0.5")),
                    "doctor_correct": doctor_ok,
                    "ai_correct": ai_ok,
                }
            )
    return rows


def _strategy_rows() -> list[dict[str, str]]:
    values = {
        "team_baseline": (0, 0, 0, 0.82),
        "ai_reference": (10, 3, 4, 0.78),
        "low_confidence_10": (2, 2, 0, 0.89),
        "low_confidence_25": (3, 2, 2, 0.80),
        "low_confidence_50": (5, 2, 4, 0.70),
        "fusion_alpha_025": (10, 3, 1, 0.84),
        "fusion_alpha_050": (10, 2, 4, 0.79),
        "fusion_alpha_075": (10, 1, 5, 0.75),
    }
    rows = [_strategy_row(name, "all", 10, *value) for name, value in values.items()]
    for strategy in ("low_confidence_10", "low_confidence_25"):
        for stratum, net in (("easy", 0), ("mid", 0), ("hard", 2)):
            rows.append(_strategy_row(strategy, stratum, 10, 2, max(net, 0), max(-net, 0), 0.9))
    return rows


def _strategy_row(
    strategy: str, stratum: str, n: int, assisted: int, rescue: int, harm: int, accuracy: float
) -> dict[str, str]:
    return {
        "strategy": strategy,
        "reader": "ExpertStack",
        "stratum": stratum,
        "n": str(n),
        "coverage": "0.1",
        "assisted_n": str(assisted),
        "rescue": str(rescue),
        "harm": str(harm),
        "net_gain": str(rescue - harm),
        "accuracy": str(accuracy),
    }
