#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///

"""Audit Web-2000 score integrity and read-only source crosswalks."""

# ruff: noqa: E402  # The project root is inserted before package imports.

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.integrated.cohort_audit_io import read_csv
from scripts.integrated.cohort_audit_metrics import (
    auc,
    crosswalk,
    field,
    number,
    records,
    score_summary,
)

EXPERT_COLUMNS: Final = ("s_赵华", "s_霍媛媛", "s_袁莉", "s_范萍")


def _build(
    scores_path: Path, answers_path: Path, matched_path: Path, feedback_path: Path
) -> dict[str, object]:
    headers, rows, scores_quality = read_csv(scores_path)
    primary_ids, primary_labels = records(rows, "truth")
    nonempty_ids = [field(row, "question_id") for row in rows if field(row, "question_id")]
    truths = [field(row, "truth") for row in rows]
    primary_is_unique = len(rows) == len(nonempty_ids) == len(primary_ids)
    score_columns = {
        column: score_summary(rows, column)
        for column in headers
        if column not in {"question_id", "truth"}
    }
    expert_complete_n = sum(
        all(
            column in headers and number(field(row, column)) is not None
            for column in EXPERT_COLUMNS
        )
        for row in rows
    )
    answer_headers, answers, answers_quality = read_csv(answers_path)
    matched_headers, matched, matched_quality = read_csv(matched_path)
    raw_feedback = json.loads(feedback_path.read_text(encoding="utf-8"))
    if not isinstance(raw_feedback, list):
        raise SystemExit("feedback_question_ids.json 必须是题号数组")
    feedback = [{"question_id": str(question_id).strip()} for question_id in raw_feedback]
    models = {
        name: {
            "source_column": column,
            "score_available": column in headers,
            "observed_auc": auc(rows, column) if column in headers else None,
        }
        for name, column in (
            ("ThyroPADA", "ai_bal_p1"),
            ("AI_model61", "ai_m61_p1"),
            ("OracleBest", "OracleBest"),
        )
    }
    models["OracleBest"]["interpretation"] = "label-peeking upper bound"
    cohort = {
        "n": len(rows),
        "question_id": {
            "unique_n": len(primary_ids),
            "missing_n": len(rows) - len(nonempty_ids),
            "duplicate_row_n": len(nonempty_ids) - len(primary_ids),
            "is_unique": primary_is_unique,
        },
        "truth": {
            "zero_n": truths.count("0"),
            "one_n": truths.count("1"),
            "missing_n": truths.count(""),
            "invalid_n": sum(bool(truth) and truth not in {"0", "1"} for truth in truths),
        },
        "score_columns": score_columns,
        "four_expert_scores": {
            "required_columns": list(EXPERT_COLUMNS),
            "available_columns": [column for column in EXPERT_COLUMNS if column in headers],
            "complete_n": expert_complete_n,
            "incomplete_n": len(rows) - expert_complete_n,
            "missing_by_column": {
                column: sum(number(field(row, column)) is None for row in rows)
                for column in EXPERT_COLUMNS
            },
        },
    }
    return {
        "schema_version": 1,
        "inputs": {
            "scores": str(scores_path),
            "answers": str(answers_path),
            "matched": str(matched_path),
            "feedback": str(feedback_path),
        },
        "input_quality": {
            "scores": scores_quality,
            "answers_export": answers_quality,
            "ai_2000_matched_scores": matched_quality,
        },
        "cohorts": {"Web-2000": cohort},
        "models": models,
        "crosswalks": {
            "answers_export": crosswalk(
                primary_ids,
                primary_labels,
                primary_is_unique,
                answers,
                "truth_binary" if "truth_binary" in answer_headers else None,
                (
                    "Response-level rows may repeat question_id; "
                    "aggregate a defined human score first."
                ),
            ),
            "ai_2000_matched_scores": crosswalk(
                primary_ids,
                primary_labels,
                primary_is_unique,
                matched,
                "truth" if "truth" in matched_headers else None,
                "Feature-only table has no prediction probability; model inference is required.",
            ),
            "feedback_question_ids": crosswalk(
                primary_ids,
                primary_labels,
                primary_is_unique,
                feedback,
                None,
                "ID list has neither truth nor prediction probability.",
            ),
        },
    }


def _write(manifest: dict[str, object], manifest_path: Path, audit_csv_path: Path) -> None:
    cohort = manifest["cohorts"]["Web-2000"]
    question_id, truth = cohort["question_id"], cohort["truth"]
    experts, scores = cohort["four_expert_scores"], cohort["score_columns"]
    row = {
        "cohort": "Web-2000",
        "n": cohort["n"],
        **{
            f"question_id_{key}": question_id[key]
            for key in ("unique_n", "duplicate_row_n", "missing_n")
        },
        **{f"truth_{key}": truth[key] for key in ("zero_n", "one_n", "missing_n", "invalid_n")},
        **{f"four_expert_{key}": experts[key] for key in ("complete_n", "incomplete_n")},
        "score_missing_json": json.dumps(
            {column: values["missing_n"] for column, values in scores.items()}, ensure_ascii=False
        ),
        "oracle_status": "label-peeking upper bound",
    }
    for path in (manifest_path, audit_csv_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    with audit_csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    defaults = {
        "scores": ROOT / ".tmp" / "stack_four_ai_scores.csv",
        "answers": ROOT / ".tmp" / "answers_export.csv",
        "matched": ROOT / ".tmp" / "ai_2000_matched_scores.csv",
        "feedback": ROOT / ".tmp" / "feedback_question_ids.json",
        "manifest": ROOT / "output" / "integrated" / "data_manifest.json",
        "audit-csv": ROOT / "output" / "integrated" / "cohort_audit.csv",
    }
    for flag, default in defaults.items():
        parser.add_argument(f"--{flag}", type=Path, default=default)
    return parser.parse_args()


def main() -> int:
    args = _args()
    manifest = _build(args.scores, args.answers, args.matched, args.feedback)
    _write(manifest, args.manifest, args.audit_csv)
    cohort = manifest["cohorts"]["Web-2000"]
    print(
        f"Web-2000: n={cohort['n']}, unique={cohort['question_id']['is_unique']}, "
        f"truth 0/1={cohort['truth']['zero_n']}/{cohort['truth']['one_n']}, "
        f"experts complete={cohort['four_expert_scores']['complete_n']}"
    )
    print(f"[ok] {args.manifest}\n[ok] {args.audit_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
