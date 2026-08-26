"""Output contract for the paired ThyroPADA-versus-physician performance figure."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader

from scripts.thyrfig_physician_performance import render_paired_performance_figure

ROOT = Path(__file__).resolve().parents[1]


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _scores() -> list[dict[str, str]]:
    return [
        {"question_id": "1", "truth": "0", "ai_bal_p1": "0.10", "expert_stack_oof": "0.00"},
        {"question_id": "2", "truth": "0", "ai_bal_p1": "0.20", "expert_stack_oof": "0.70"},
        {"question_id": "3", "truth": "1", "ai_bal_p1": "0.90", "expert_stack_oof": "0.30"},
        {"question_id": "4", "truth": "1", "ai_bal_p1": "0.80", "expert_stack_oof": "1.00"},
    ]


def _cases() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for reader in ("赵华", "霍媛媛", "袁莉", "范萍"):
        for question_id, truth, doctor_score, ai_score, difficulty, doctor_correct, ai_correct in (
            ("1", "0", "0.0", "0.1", "easy", "1", "1"),
            ("2", "0", "0.7", "0.2", "mid", "0", "1"),
            ("3", "1", "0.3", "0.9", "hard", "0", "1"),
            ("4", "1", "1.0", "0.8", "hard", "1", "1"),
        ):
            rows.append(
                {
                    "question_id": question_id,
                    "reader": reader,
                    "truth": truth,
                    "doctor_score": doctor_score,
                    "doctor_abstained": str(int(doctor_score == "0.5")),
                    "ai_score": ai_score,
                    "difficulty": difficulty,
                    "doctor_correct": doctor_correct,
                    "ai_correct": ai_correct,
                }
            )
    return rows


def _stats() -> dict[str, int | dict[str, float | list[float]]]:
    return {
        "n": 4,
        "malignant": 2,
        "expert_stack": {"auc": 0.75, "auc_ci95_bootstrap": [0.50, 1.00]},
        "thyropada": {"auc": 1.00, "auc_ci95_bootstrap": [1.00, 1.00]},
        "difference": {"auc_thyropada_minus_expert_stack": 0.25},
        "delong": {"p_value": 0.04},
    }


def test_render_paired_performance_figure_when_inputs_are_paired(tmp_path: Path) -> None:
    """Given paired reader and AI inputs, export a non-empty four-format Chinese figure."""
    scores = tmp_path / "scores.csv"
    cases = tmp_path / "cases.csv"
    stats = tmp_path / "stats.json"
    output_base = tmp_path / "new_figure" / "performance"
    _write_csv(scores, _scores())
    _write_csv(cases, _cases())
    stats.write_text(json.dumps(_stats()), encoding="utf-8")

    result = render_paired_performance_figure(scores, cases, stats, output_base)

    assert result.metrics.cohort_size == 4
    assert result.metrics.malignant_count == 2
    assert result.metrics.ai_auc == 1.0
    assert all(path.exists() and path.stat().st_size > 0 for path in result.exports)
    assert len(PdfReader(result.pdf_path).pages) == 1
    assert "ThyroPADA" in PdfReader(result.pdf_path).pages[0].extract_text()
    svg_text = result.exports[1].read_text(encoding="utf-8")
    assert all(svg_text.count(reader) == 1 for reader in ("赵华", "霍媛媛", "袁莉", "范萍"))


def test_direct_cli_help_when_executed_from_project_root() -> None:
    """The documented direct script command resolves the project-local package imports."""
    result = subprocess.run(
        [sys.executable, "scripts/thyrfig_physician_performance.py", "--help"],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "--out-dir" in result.stdout
