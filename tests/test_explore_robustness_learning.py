from __future__ import annotations

from scripts.explore_robustness_learning import (
    AnswerRow,
    build_analysis,
    thyropada_overall_accuracy,
    thyropada_raw_by_batch,
)


def _rows() -> list[AnswerRow]:
    return [
        AnswerRow("d1", "初级(<10年)", 0, 1, 0.9, True, 0.0, 1),
        AnswerRow("d1", "初级(<10年)", 1, 0, 0.1, True, 0.0, 2),
        AnswerRow("d1", "初级(<10年)", 2, 1, 0.5, False, 0.8, 3),
        AnswerRow("d2", "高级(≥10年)", 0, 1, 0.8, True, 0.0, 1),
        AnswerRow("d2", "高级(≥10年)", 1, 0, 0.7, False, 0.0, 2),
        AnswerRow("d2", "高级(≥10年)", 2, 1, 0.9, True, 0.8, 3),
        AnswerRow("d3", "高级(≥10年)", 0, 1, 0.6, False, 0.0, 4),
        AnswerRow("d3", "高级(≥10年)", 1, 0, 0.2, True, 0.0, 5),
        AnswerRow("d3", "高级(≥10年)", 2, 1, 0.6, False, 0.8, 6),
    ]


def test_pooling_reports_micro_macro_and_leave_one_doctor_out() -> None:
    result = build_analysis(_rows(), bootstrap_reps=100, seed=7)

    assert result["meta"]["n_physicians"] == 3
    assert result["meta"]["n_answers"] == 9
    assert result["robustness"]["micro_pooled"]["auc"] is not None
    assert result["robustness"]["doctor_macro"]["auc_mean"] is not None
    assert len(result["robustness"]["leave_one_doctor_out"]) == 3
    assert result["robustness"]["doctor_level_spread"]["auc_q25"] is not None


def test_adjusted_learning_controls_case_error_rate_and_reports_doctors() -> None:
    result = build_analysis(_rows(), bootstrap_reps=50, seed=3)
    learning = result["learning"]

    assert (
        learning["adjustment"]["model"] == "线性概率模型：正确率 ~ 批次 + 病例错误率 + 医生固定效应"
    )
    assert learning["adjustment"]["controls"] == [
        "batch_index",
        "case_error_rate",
        "physician_fixed_effect",
    ]
    group = learning["groups"]["初级(<10年)"]
    assert group["raw_curve"]
    assert group["adjusted_curve"]
    assert group["adjusted_change"] is not None
    assert group["physician_changes"]["d1"]["adjusted_change"] is not None


def test_json_limitations_state_answers_are_not_independent() -> None:
    result = build_analysis(_rows(), bootstrap_reps=20, seed=1)
    limitations = " ".join(result["meta"]["limitations"])

    assert "34,346" not in limitations
    assert "医生" in limitations
    assert "独立" in limitations
    assert result["meta"]["group_answer_counts"]["高级(≥10年)"] == 6


def test_thyropada_raw_by_batch_and_pooled_accuracy() -> None:
    cases = [
        (1, 1, 0.9),
        (2, 0, 0.1),
        (3, 1, 0.4),
        (4, 1, 0.8),
        (5, 0, 0.2),
        (6, 1, 0.9),
    ]
    series = thyropada_raw_by_batch(_rows(), cases)
    assert [p["batch"] for p in series] == [1, 2, 3]
    assert series[0]["accuracy"] == 1.0  # qids 1,4 → both correct
    assert thyropada_overall_accuracy(cases) == 5 / 6


def test_build_analysis_attaches_thyropada_raw_and_pooled() -> None:
    result = build_analysis(_rows(), bootstrap_reps=20, seed=1)
    thy = result["learning"]["thyropada"]
    assert "raw_by_batch" in thy
    assert "pooled_accuracy" in thy
    assert "ThyroPADA" in " ".join(result["meta"]["limitations"])
