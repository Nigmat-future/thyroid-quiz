from __future__ import annotations

import math

from scripts.explore_case_calibration_abstention import (
    AnswerRecord,
    calibration_table,
    case_level_summaries,
    selective_prediction_curve,
)


def _record(
    *,
    doctor: str,
    question_id: int,
    answer: str,
    truth: int,
    feedback: str = "",
) -> AnswerRecord:
    score_by_answer = {
        "确定不是癌": 0.0,
        "倾向不是癌": 0.3,
        "不确定": 0.5,
        "倾向是癌": 0.7,
        "确定是癌": 1.0,
    }
    correct = (truth == 0 and answer in {"确定不是癌", "倾向不是癌"}) or (
        truth == 1 and answer in {"倾向是癌", "确定是癌"}
    )
    return AnswerRecord(
        username=doctor,
        question_id=question_id,
        attempt_id=1,
        answer_text=answer,
        truth_binary=truth,
        doctor_malignancy_score=score_by_answer[answer],
        is_correct=correct,
        image_feedback=feedback,
    )


def test_case_level_summary_reports_distribution_entropy_error_and_feedback() -> None:
    records = (
        _record(doctor="d1", question_id=101, answer="确定不是癌", truth=1),
        _record(doctor="d2", question_id=101, answer="倾向是癌", truth=1, feedback="unclear"),
        _record(doctor="d3", question_id=101, answer="不确定", truth=1),
    )

    summary = case_level_summaries(records)[0]

    assert summary.question_id == 101
    assert summary.n_answers == 3
    assert summary.n_doctors == 3
    assert summary.answer_counts["确定不是癌"] == 1
    assert math.isclose(summary.consensus_proportion, 1 / 3)
    assert math.isclose(summary.vote_entropy_bits, math.log2(3), rel_tol=1e-9)
    assert math.isclose(summary.error_rate, 2 / 3)
    assert summary.feedback_flag is True
    assert summary.feedback_types == ("unclear",)


def test_calibration_table_reports_empirical_malignancy_rate_without_probability_claim() -> None:
    records = (
        _record(doctor="d1", question_id=1, answer="确定不是癌", truth=0),
        _record(doctor="d2", question_id=2, answer="不确定", truth=1),
        _record(doctor="d3", question_id=3, answer="不确定", truth=0),
        _record(doctor="d4", question_id=4, answer="确定是癌", truth=1),
    )

    table = calibration_table(records)

    assert [row.score for row in table] == [0.0, 0.5, 1.0]
    assert [row.n_answers for row in table] == [1, 2, 1]
    assert [row.malignant_n for row in table] == [0, 1, 1]
    assert math.isclose(table[1].actual_malignant_rate, 0.5)
    assert table[1].score_is_ordinal is True


def test_selective_curve_treats_uncertain_as_abstention_and_reports_coverage_accuracy() -> None:
    records = (
        _record(doctor="d1", question_id=1, answer="确定不是癌", truth=0),
        _record(doctor="d2", question_id=2, answer="倾向不是癌", truth=1),
        _record(doctor="d3", question_id=3, answer="不确定", truth=1),
        _record(doctor="d4", question_id=4, answer="确定是癌", truth=1),
    )

    curve = selective_prediction_curve(records)

    uncertain_policy = next(point for point in curve if point.policy == "abstain_uncertain")
    assert math.isclose(uncertain_policy.coverage, 0.75)
    assert math.isclose(uncertain_policy.selective_accuracy, 2 / 3)
    extreme = next(point for point in curve if math.isclose(point.min_confidence_margin, 0.5))
    assert math.isclose(extreme.coverage, 0.5)
    assert math.isclose(extreme.selective_accuracy, 1.0)
