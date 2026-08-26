"""End-to-end contract tests for the ThyroPADA cohort audit CLI."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "audit_thyropada_cohorts.py"
EXPERT_COLUMNS = ["s_赵华", "s_霍媛媛", "s_袁莉", "s_范萍"]
SCORE_COLUMNS = ["question_id", "truth", "ai_bal_p1", "ai_m61_p1", *EXPERT_COLUMNS, "OracleBest"]


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _run_audit(
    tmp_path: Path,
    scores: Path,
    answers: Path,
    matched: Path,
    feedback: Path,
) -> tuple[dict[str, object], list[dict[str, str]]]:
    manifest = tmp_path / "data_manifest.json"
    audit_csv = tmp_path / "cohort_audit.csv"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--scores",
            str(scores),
            "--answers",
            str(answers),
            "--matched",
            str(matched),
            "--feedback",
            str(feedback),
            "--manifest",
            str(manifest),
            "--audit-csv",
            str(audit_csv),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    with manifest.open(encoding="utf-8") as handle:
        manifest_data = json.load(handle)
    with audit_csv.open(encoding="utf-8-sig", newline="") as handle:
        audit_rows = list(csv.DictReader(handle))
    return manifest_data, audit_rows


def _score_row(
    question_id: str, truth: str, bal: str, model61: str, fan: str = "1.0"
) -> dict[str, str]:
    return {
        "question_id": question_id,
        "truth": truth,
        "ai_bal_p1": bal,
        "ai_m61_p1": model61,
        "s_赵华": "0.0",
        "s_霍媛媛": "0.3",
        "s_袁莉": "0.7",
        "s_范萍": fan,
        "OracleBest": truth,
    }


def test_audit_reports_primary_integrity_and_keeps_model_metrics_distinct(tmp_path: Path) -> None:
    # Given: duplicate IDs, one unavailable ThyroPADA score, and one incomplete expert row.
    scores = tmp_path / "scores.csv"
    _write_csv(
        scores,
        [
            _score_row("1", "0", "0.1", "0.9"),
            _score_row("2", "0", "0.2", "0.8", fan=""),
            _score_row("2", "1", "0.8", "0.2"),
            _score_row("3", "1", "", "0.1"),
        ],
    )
    answers = tmp_path / "answers.csv"
    matched = tmp_path / "matched.csv"
    feedback = tmp_path / "feedback.json"
    _write_csv(answers, [{"question_id": "1", "truth_binary": "0"}])
    _write_csv(matched, [{"question_id": "1", "truth": "0", "a1": "7"}])
    feedback.write_text("[1]", encoding="utf-8")

    # When: the CLI audits only the supplied temporary fixtures.
    manifest, audit_rows = _run_audit(tmp_path, scores, answers, matched, feedback)

    # Then: data integrity, missingness, model identity, and Oracle status are explicit.
    cohort = manifest["cohorts"]["Web-2000"]
    assert cohort["n"] == 4
    assert cohort["question_id"]["unique_n"] == 3
    assert cohort["question_id"]["duplicate_row_n"] == 1
    assert cohort["truth"] == {"zero_n": 2, "one_n": 2, "missing_n": 0, "invalid_n": 0}
    assert cohort["score_columns"]["ai_bal_p1"]["missing_n"] == 1
    assert cohort["four_expert_scores"]["complete_n"] == 3
    assert manifest["models"]["ThyroPADA"]["source_column"] == "ai_bal_p1"
    assert manifest["models"]["ThyroPADA"]["observed_auc"] == pytest.approx(1.0)
    assert manifest["models"]["AI_model61"]["source_column"] == "ai_m61_p1"
    assert manifest["models"]["AI_model61"]["observed_auc"] == pytest.approx(0.0)
    assert manifest["models"]["OracleBest"]["interpretation"] == "label-peeking upper bound"
    assert len(audit_rows) == 1
    assert audit_rows[0]["cohort"] == "Web-2000"


def test_audit_records_only_the_crosswalk_conclusions_supported_by_each_source(
    tmp_path: Path,
) -> None:
    # Given: a response-level answers export, a feature-only AI table, and label-free feedback IDs.
    scores = tmp_path / "scores.csv"
    _write_csv(
        scores,
        [
            _score_row("1", "0", "0.1", "0.9"),
            _score_row("2", "0", "0.2", "0.8"),
            _score_row("3", "1", "0.8", "0.2"),
        ],
    )
    answers = tmp_path / "answers.csv"
    _write_csv(
        answers,
        [
            {"question_id": "1", "truth_binary": "0", "doctor_malignancy_score": "0.0"},
            {"question_id": "1", "truth_binary": "0", "doctor_malignancy_score": "0.3"},
            {"question_id": "2", "truth_binary": "1", "doctor_malignancy_score": "0.7"},
            {"question_id": "9", "truth_binary": "1", "doctor_malignancy_score": "1.0"},
        ],
    )
    matched = tmp_path / "matched.csv"
    _write_csv(
        matched,
        [
            {"question_id": "2", "truth": "0", "score_id": "a", "a1": "6"},
            {"question_id": "3", "truth": "1", "score_id": "b", "a1": "7"},
            {"question_id": "8", "truth": "0", "score_id": "c", "a1": "8"},
        ],
    )
    feedback = tmp_path / "feedback.json"
    feedback.write_text("[1, 3, 6]", encoding="utf-8")

    # When: the CLI crosswalks the three sources to Web-2000 by question_id.
    manifest, _ = _run_audit(tmp_path, scores, answers, matched, feedback)

    # Then: each source exposes only the pairing claim its fields support.
    answers_audit = manifest["crosswalks"]["answers_export"]
    assert answers_audit["intersection_n"] == 2
    assert answers_audit["truth_agree_n"] == 1
    assert answers_audit["truth_disagree_n"] == 1
    assert answers_audit["pairing"]["case_truth_directly_pairable"] is False
    assert answers_audit["pairing"]["score_directly_pairable"] is False
    matched_audit = manifest["crosswalks"]["ai_2000_matched_scores"]
    assert matched_audit["intersection_n"] == 2
    assert matched_audit["truth_agree_n"] == 2
    assert matched_audit["pairing"]["case_truth_directly_pairable"] is True
    assert matched_audit["pairing"]["score_directly_pairable"] is False
    assert "prediction probability" in matched_audit["pairing"]["score_limitation"]
    feedback_audit = manifest["crosswalks"]["feedback_question_ids"]
    assert feedback_audit["intersection_n"] == 2
    assert feedback_audit["truth_checkable"] is False
    assert feedback_audit["pairing"]["case_truth_directly_pairable"] is False


def test_audit_keeps_readable_quality_flags_for_corrupted_answers_export(tmp_path: Path) -> None:
    """A malformed response export must be flagged instead of blocking the primary-cohort audit."""
    scores = tmp_path / "scores.csv"
    _write_csv(scores, [_score_row("1", "0", "0.1", "0.9")])
    answers = tmp_path / "answers.csv"
    answers.write_bytes(b"question_id,truth_binary,note\n1,0,\xff\x00corrupted\n")
    matched = tmp_path / "matched.csv"
    _write_csv(matched, [{"question_id": "1", "truth": "0", "a1": "7"}])
    feedback = tmp_path / "feedback.json"
    feedback.write_text("[1]", encoding="utf-8")

    manifest, _ = _run_audit(tmp_path, scores, answers, matched, feedback)

    quality = manifest["input_quality"]["answers_export"]
    assert quality["utf8_strict_decode_ok"] is False
    assert quality["replacement_character_n"] >= 1
    assert quality["nul_byte_n"] == 1
    assert manifest["crosswalks"]["answers_export"]["intersection_n"] == 1
