"""Publication stratified analysis integration tests on mini fixture."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pytest

from app.services.pub_strat_stats import bootstrap_auc_ci
from scripts.pub_stratified_analysis import (
    THYROPADA_NAME,
    build_table1_cohort,
    group_by,
    load_qualified_records,
    load_thyropada_metrics,
    load_users,
    strategy_report_from_thyropada_scores,
    stratum_report_from_thyropada_metrics,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
AUC_PATH = FIXTURES / "pub_mini_auc.json"
USERS_PATH = FIXTURES / "pub_mini_users.json"

EXPECTED_PHYSICIAN_COUNTS = {
    "years_bin": {"初级(<10年)": 2, "高级(≥10年)": 2},
    "title_tier": {"初级": 2, "中级": 1, "高级": 1},
    "hospital_tier": {
        # 「南昌」按用户指定的“南昌市人民医院/三甲医院”计。
        "三甲医院": 2,
        "其他医院": 2,
    },
}

BOOTSTRAP_SEED0 = (0.9910714285714286, 0.9977678571428571, 1.0)


@pytest.fixture
def mini_records():
    return load_qualified_records(AUC_PATH, USERS_PATH, min_n=1)


def _physician_counts(records, key: str) -> dict[str, int]:
    buckets = group_by(records, key)
    return {name: len({r.username for r in group}) for name, group in buckets.items()}


def test_stratification_counts_match_expected(mini_records) -> None:
    for key, expected in EXPECTED_PHYSICIAN_COUNTS.items():
        counts = _physician_counts(mini_records, key)
        assert counts == expected


def test_bootstrap_auc_ci_reproducible_with_seed_zero() -> None:
    raw = json.loads(AUC_PATH.read_text(encoding="utf-8"))
    by_user: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for item in raw:
        for att in item.get("attempts", []):
            for p in att.get("points") or []:
                by_user[item["username"]].append((int(p["truth"]), float(p["score"])))

    first = bootstrap_auc_ci(by_user, n_boot=500, seed=0)
    second = bootstrap_auc_ci(by_user, n_boot=500, seed=0)
    assert first == second
    assert first == pytest.approx(BOOTSTRAP_SEED0, rel=0, abs=1e-12)


def test_load_qualified_records_respects_min_n() -> None:
    all_records = load_qualified_records(AUC_PATH, USERS_PATH, min_n=1)
    assert len(all_records) == 60
    assert len({r.username for r in all_records}) == 4

    qualified = load_qualified_records(AUC_PATH, USERS_PATH, min_n=10)
    assert len(qualified) == 60
    assert len({r.username for r in qualified}) == 4

    none = load_qualified_records(AUC_PATH, USERS_PATH, min_n=16)
    assert none == []


def test_build_table1_cohort_smoke(mini_records, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("scripts.pub_stratified_analysis.OUT_DIR", tmp_path)
    users = load_users(USERS_PATH)
    csv_path, xlsx_path = build_table1_cohort(mini_records, users)
    assert csv_path.exists()
    assert xlsx_path.exists()
    assert csv_path.parent == tmp_path
    assert xlsx_path.parent == tmp_path


def test_stratum_report_from_thyropada_metrics_uses_display_name() -> None:
    payload = {
        "model": "bal_gbm45_decontam_45dim_balance_classes",
        "n": 2000,
        "auc": 0.9223963417339603,
        "accuracy": 0.781,
        "sensitivity": 0.8834745762711864,
        "specificity": 0.7493455497382199,
        "ppv": 0.52125,
        "npv": 0.9541666666666667,
    }
    report = stratum_report_from_thyropada_metrics(payload)
    assert report.name == THYROPADA_NAME
    assert report.name == "ThyroPADA"
    assert "bal_gbm45" not in report.name
    assert report.n_answers == 2000
    assert report.auc == pytest.approx(0.9223963417339603)
    assert report.accuracy == pytest.approx(0.781)
    assert report.sensitivity == pytest.approx(0.8834745762711864)
    assert report.specificity == pytest.approx(0.7493455497382199)
    assert report.ppv == pytest.approx(0.52125)
    assert report.npv == pytest.approx(0.9541666666666667)


def test_load_thyropada_metrics_reads_bal_gbm45_json() -> None:
    payload = load_thyropada_metrics()
    assert payload is not None
    report = stratum_report_from_thyropada_metrics(payload)
    assert report.name == "ThyroPADA"
    assert report.auc == pytest.approx(0.922, abs=0.001)


def test_strategy_report_from_thyropada_scores_uses_physician_thresholds() -> None:
    cases = [
        (1, 0, 0.8),  # benign overcall
        (2, 0, 0.2),
        (3, 1, 0.2),  # malignant undercall
        (4, 1, 0.9),
    ]
    report = strategy_report_from_thyropada_scores(cases)
    assert report is not None
    assert report.name == "ThyroPADA"
    assert report.n_answers == 4
    assert report.overcall_benign == pytest.approx(0.5)
    assert report.undercall_malignant == pytest.approx(0.5)
    assert report.mean_score_benign == pytest.approx(0.5)
    assert report.mean_score_malignant == pytest.approx(0.55)
    assert report.uncertain_rate == 0.0
    assert report.answer_dist == {}
