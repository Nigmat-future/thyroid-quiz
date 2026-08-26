"""Export contracts for the AI–physician complementarity figures."""

from __future__ import annotations

import csv
import warnings
from pathlib import Path

from scripts.thyrfig_assistance import render_assistance
from scripts.thyrfig_complementarity import render_complementarity


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _case_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for reader, offset in (("赵华", 0), ("霍媛媛", 1), ("袁莉", 2), ("范萍", 3)):
        for difficulty, score, doctor_ok, ai_ok in (
            ("hard", "0.5", "0", "1"),
            ("mid", "0.3", "1", "0"),
            ("easy", "1.0", "1", "1"),
        ):
            rows.append(
                {
                    "question_id": f"q{offset}-{difficulty}",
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
    rows: list[dict[str, str]] = []
    strategies = {
        "team_baseline": ("0", "0", "0", "0.82"),
        "ai_reference": ("10", "3", "4", "0.78"),
        "low_confidence_10": ("1", "1", "0", "0.89"),
        "low_confidence_25": ("2", "3", "1", "0.90"),
        "low_confidence_50": ("3", "4", "2", "0.87"),
        "fusion_alpha_025": ("3", "3", "0", "0.93"),
        "fusion_alpha_050": ("2", "4", "2", "0.90"),
        "fusion_alpha_075": ("1", "3", "2", "0.81"),
    }
    for reader in ("ExpertStack",):
        for strategy, (assisted, rescue, harm, accuracy) in strategies.items():
            rows.append(
                {
                    "strategy": strategy,
                    "reader": reader,
                    "stratum": "all",
                    "n": "10",
                    "coverage": "0.2",
                    "assisted_n": assisted,
                    "rescue": rescue,
                    "harm": harm,
                    "net_gain": str(int(rescue) - int(harm)),
                    "accuracy": accuracy,
                }
            )
        for strategy in ("low_confidence_10", "low_confidence_25"):
            for stratum, gain in (("easy", "0"), ("mid", "1"), ("hard", "3")):
                rows.append(
                    {
                        "strategy": strategy,
                        "reader": reader,
                        "stratum": stratum,
                        "n": "10",
                        "coverage": "0.2",
                        "assisted_n": "2",
                        "rescue": gain,
                        "harm": "0",
                        "net_gain": gain,
                        "accuracy": "0.90",
                    }
                )
    return rows


def test_render_ai_doctor_figures_exports_editable_and_preview_formats(tmp_path: Path) -> None:
    """Both figures accept auditable CSV inputs and export PDF, SVG, and PNG forms."""
    cases = tmp_path / "cases.csv"
    strategies = tmp_path / "strategies.csv"
    _write_csv(cases, _case_rows())
    _write_csv(strategies, _strategy_rows())

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        complementarity = render_complementarity(cases, tmp_path / "figure2")
        assistance = render_assistance(strategies, tmp_path / "figure3")

    for path in (*complementarity, *assistance):
        assert path.exists()
