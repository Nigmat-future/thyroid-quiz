"""Duplicate Jiujiang accounts must collapse to one reader before metrics."""

from __future__ import annotations

from app.services.reader_identity import (
    CANONICAL_DISPLAY_NAME,
    CANONICAL_USERNAME,
    canonicalize_username,
    merge_alias_attempt_map,
    merge_auc_curve_users,
)


def test_canonicalize_maps_all_four_aliases() -> None:
    assert canonicalize_username("123456_") == CANONICAL_USERNAME
    assert canonicalize_username("momo") == CANONICAL_USERNAME
    assert canonicalize_username("rfayel") == CANONICAL_USERNAME
    assert canonicalize_username(CANONICAL_USERNAME) == CANONICAL_USERNAME
    assert canonicalize_username("other_doc") == "other_doc"


def test_merge_auc_curve_users_keeps_latest_overlapping_batch() -> None:
    raw = [
        {
            "username": "123456_",
            "display_name": "沈春晓",
            "attempts": [
                {
                    "attempt_id": 10,
                    "batch_index": 0,
                    "status": "submitted",
                    "points": [{"question_id": 1, "truth": 0, "score": 0.0}],
                }
            ],
        },
        {
            "username": "momo",
            "display_name": "李泽芬",
            "attempts": [
                {
                    "attempt_id": 20,
                    "batch_index": 10,
                    "status": "submitted",
                    "points": [{"question_id": 2, "truth": 1, "score": 0.3}],
                }
            ],
        },
        {
            "username": CANONICAL_USERNAME,
            "display_name": "李泽芬",
            "attempts": [
                {
                    "attempt_id": 30,
                    "batch_index": 10,
                    "status": "submitted",
                    "points": [{"question_id": 2, "truth": 1, "score": 0.7}],
                }
            ],
        },
        {
            "username": "other",
            "display_name": "其他人",
            "attempts": [
                {
                    "attempt_id": 40,
                    "batch_index": 0,
                    "status": "submitted",
                    "points": [{"question_id": 3, "truth": 0, "score": 1.0}],
                }
            ],
        },
    ]

    merged = merge_auc_curve_users(raw)
    by_name = {item["username"]: item for item in merged}

    assert set(by_name) == {CANONICAL_USERNAME, "other"}
    assert by_name[CANONICAL_USERNAME]["display_name"] == CANONICAL_DISPLAY_NAME
    batches = {int(att["batch_index"]): att for att in by_name[CANONICAL_USERNAME]["attempts"]}
    assert set(batches) == {0, 10}
    assert batches[10]["attempt_id"] == 30
    assert batches[10]["points"][0]["score"] == 0.7


def test_merge_alias_attempt_map_is_idempotent_for_single_user() -> None:
    by_user = {"other": {1: {"attempt_id": 1, "batch_index": 0, "points": []}}}
    names = {"other": "其他人"}
    assert merge_alias_attempt_map(by_user, names) == 0
    assert set(by_user) == {"other"}
