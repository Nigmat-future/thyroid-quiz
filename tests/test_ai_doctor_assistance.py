"""AI 与医生辅助策略病例级分析的行为契约。"""

from __future__ import annotations

import csv
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "analyze_ai_doctor_assistance.py"


def _load_module() -> ModuleType:
    """加载待测脚本，使脚本尚未创建时明确红灯。"""
    assert SCRIPT_PATH.exists(), "病例级分析实现脚本尚未创建"
    spec = importlib.util.spec_from_file_location("ai_doctor_assistance_under_test", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def case_csv(tmp_path: Path) -> Path:
    """提供不依赖生产数据的四病例主队列。"""
    path = tmp_path / "scores.csv"
    path.write_text(
        "question_id,truth,ai_bal_p1,s_赵华,s_霍媛媛,s_袁莉,s_范萍,SoftMean\n"
        "q1,1,0.8,0.8,0.5,0.5,0.5,0.8\n"
        "q2,1,0.2,0.8,0.6,0.6,0.6,0.8\n"
        "q3,0,0.2,0.8,0.9,0.9,0.9,0.8\n"
        "q4,0,0.8,0.8,0.7,0.7,0.7,0.8\n",
        encoding="utf-8",
    )
    return path


def test_quadrant_counts_when_doctor_and_ai_cover_all_outcomes(case_csv: Path) -> None:
    """Given 四种正确性组合，When 比较赵华与 AI，Then 正确计入四象限。"""
    module = _load_module()
    cases = module.load_cases(case_csv, {}, frozenset())
    truths, doctor, ai, _ = module.reader_arrays(cases, "赵华")

    result = module.quadrant_counts(truths, doctor, ai)

    assert result == {
        "both_correct": 1,
        "human_only_correct": 1,
        "ai_only_correct": 1,
        "both_wrong": 1,
        "n": 4,
    }


def test_rescue_harm_when_ai_reference_changes_doctor_decisions(case_csv: Path) -> None:
    """Given 医生与 AI 各有独有错误，When AI 替代医生，Then 计出 rescue 与 harm。"""
    module = _load_module()
    cases = module.load_cases(case_csv, {}, frozenset())
    truths, doctor, ai, ids = module.reader_arrays(cases, "赵华")

    outcome = module.apply_policy("ai_reference", doctor, ai, ids)
    rescue, harm = module.rescue_harm(truths, doctor, outcome.predictions, outcome.abstained)

    assert outcome.selected.tolist() == [True, True, True, True]
    assert (rescue, harm) == (1, 1)


def test_loo_difficulty_when_own_score_changes(case_csv: Path) -> None:
    """Given 其他三位专家的置信度，When 赵华自身分数改变，Then LOO 难度不改变。"""
    module = _load_module()
    cases = module.load_cases(case_csv, {}, frozenset())
    _, _, _, ids = module.reader_arrays(cases, "赵华")
    scores = module.expert_matrix(cases)
    scores[:, 0] = [0.0, 1.0, 0.0, 1.0]

    labels = module.loo_difficulty(scores, ids)

    assert labels[:, 0].tolist() == ["hard", "hard", "easy", "mid"]


def test_fixed_fusion_when_alpha_is_predeclared(case_csv: Path) -> None:
    """Given 医生和 AI 分数，When 使用固定 alpha 融合，Then 分数不依赖真值选择。"""
    module = _load_module()
    cases = module.load_cases(case_csv, {}, frozenset())
    _, doctor, ai, ids = module.reader_arrays(cases, "赵华")

    alpha_025 = module.apply_policy("fusion_alpha_025", doctor, ai, ids)
    alpha_050 = module.apply_policy("fusion_alpha_050", doctor, ai, ids)
    alpha_075 = module.apply_policy("fusion_alpha_075", doctor, ai, ids)

    assert alpha_025.scores.tolist() == pytest.approx([0.8, 0.65, 0.65, 0.8])
    assert alpha_050.scores.tolist() == pytest.approx([0.8, 0.5, 0.5, 0.8])
    assert alpha_075.scores.tolist() == pytest.approx([0.8, 0.35, 0.35, 0.8])
    assert alpha_050.selected.tolist() == [True, True, True, True]


def test_doctor_baseline_when_score_is_uncertain_does_not_call_it_malignant(
    case_csv: Path,
) -> None:
    """Given a five-level doctor score of 0.5, preserve it as uncertain rather than positive."""
    module = _load_module()
    cases = module.load_cases(case_csv, {}, frozenset())
    _, doctor, ai, ids = module.reader_arrays(cases, "赵华")
    doctor = doctor.copy()
    doctor[1] = 0.5

    outcome = module.apply_policy("doctor_baseline", doctor, ai, ids)

    assert outcome.predictions.tolist() == [True, False, True, True]
    assert outcome.abstained.tolist() == [False, True, False, False]


def test_run_analysis_when_using_temporary_inputs_writes_required_case_outputs(
    case_csv: Path, tmp_path: Path
) -> None:
    """Given 小型主队列和可选元数据，When 运行分析，Then 写出固定策略及病例级字段。"""
    module = _load_module()
    centers = tmp_path / "centers.csv"
    centers.write_text("question_id,center\nq1,中心甲\nq2,中心乙\n", encoding="utf-8")
    feedback = tmp_path / "feedback.json"
    feedback.write_text(json.dumps(["q1"]), encoding="utf-8")
    output_dir = tmp_path / "integrated"

    payload = module.run_analysis(case_csv, centers, feedback, output_dir)

    assert payload["n"] == 4
    assert payload["threshold"] == 0.5
    assert payload["ai_source"]["column"] == "ai_bal_p1"
    assert "difficulty_definition" in payload
    assert "predefined_policies" in payload
    assert payload["readers"]["SoftMean"]["difficulty"] == "cohort_only"
    with (output_dir / "ai_doctor_case_level_lift.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        cases = list(csv.DictReader(handle))
    assert len(cases) == 20
    assert list(cases[0]) == [
        "question_id",
        "reader",
        "truth",
        "doctor_score",
        "doctor_abstained",
        "ai_score",
        "difficulty",
        "doctor_correct",
        "ai_correct",
        "fused_correct_alpha_050",
        "rescue_or_harm_alpha_050",
        "source_center",
        "image_feedback",
    ]
    zhao_q1 = next(row for row in cases if row["reader"] == "赵华" and row["question_id"] == "q1")
    assert zhao_q1["source_center"] == "中心甲"
    assert zhao_q1["image_feedback"] == "1"
    with (output_dir / "ai_doctor_strategy_metrics.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        strategies = list(csv.DictReader(handle))
    assert {
        "replace_uncertain_050",
        "low_confidence_10",
        "low_confidence_25",
        "low_confidence_50",
        "disagreement_escalation",
        "fusion_alpha_025",
        "fusion_alpha_050",
        "fusion_alpha_075",
    } <= {row["strategy"] for row in strategies}
    assert {
        "strategy",
        "reader",
        "stratum",
        "n",
        "diagnostic_n",
        "diagnostic_coverage",
        "coverage",
        "rescue",
        "harm",
        "net_gain",
        "auc",
        "accuracy",
        "sensitivity",
        "specificity",
        "ppv",
        "npv",
        "net_correct_per_100_assisted",
    } <= set(strategies[0])
    assert all(row["stratum"] == "all" for row in strategies if row["reader"] == "SoftMean")


def test_script_entrypoint_when_executed_directly_from_project_root() -> None:
    """Given 直接运行脚本，When 请求帮助，Then 无需 PYTHONPATH 也能启动。"""
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--help"],
        cwd=SCRIPT_PATH.parents[1],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
