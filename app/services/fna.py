"""FNA 五档二分类任务的共享常量与备注解析。"""

from __future__ import annotations

import json
from typing import Any, Literal, TypeAlias

FNA_TASK_CODE = "fna_binary_5class"
FNA_TASK_NAME = "甲状腺FNA二分类五档判断"

ANSWER_CERTAIN_BENIGN = "确定不是癌"
ANSWER_LIKELY_BENIGN = "倾向不是癌"
ANSWER_UNCERTAIN = "不确定"
ANSWER_LIKELY_MALIGNANT = "倾向是癌"
ANSWER_CERTAIN_MALIGNANT = "确定是癌"

FNA_ANSWER_OPTIONS = [
    ANSWER_CERTAIN_BENIGN,
    ANSWER_LIKELY_BENIGN,
    ANSWER_UNCERTAIN,
    ANSWER_LIKELY_MALIGNANT,
    ANSWER_CERTAIN_MALIGNANT,
]

FNA_GROUND_TRUTH_BY_LABEL = {
    "0": ANSWER_CERTAIN_BENIGN,
    "1": ANSWER_CERTAIN_MALIGNANT,
}

TRUTH_BINARY_BY_GROUND_TRUTH = {
    ANSWER_CERTAIN_BENIGN: 0,
    ANSWER_CERTAIN_MALIGNANT: 1,
}

PREDICTED_BINARY_BY_ANSWER = {
    ANSWER_CERTAIN_BENIGN: 0,
    ANSWER_LIKELY_BENIGN: 0,
    ANSWER_LIKELY_MALIGNANT: 1,
    ANSWER_CERTAIN_MALIGNANT: 1,
}

CORRECT_ANSWERS_BY_GROUND_TRUTH = {
    ANSWER_CERTAIN_BENIGN: frozenset((ANSWER_CERTAIN_BENIGN, ANSWER_LIKELY_BENIGN)),
    ANSWER_CERTAIN_MALIGNANT: frozenset(
        (ANSWER_LIKELY_MALIGNANT, ANSWER_CERTAIN_MALIGNANT)
    ),
}

# 研究站（医生读片研究）的五档风险分；论文和 scripts/ 下的科研分析都按这套算。
MALIGNANCY_SCORE_BY_ANSWER = {
    ANSWER_CERTAIN_BENIGN: 0.0,
    ANSWER_LIKELY_BENIGN: 0.3,
    ANSWER_UNCERTAIN: 0.5,
    ANSWER_LIKELY_MALIGNANT: 0.7,
    ANSWER_CERTAIN_MALIGNANT: 1.0,
}

# 教学站（ThyroMentor 学生作答）用等距权重 k/4，与 AI 五档概率的计分一致；2026-12-05 起。
TEACHING_MALIGNANCY_SCORE_BY_ANSWER = {
    ANSWER_CERTAIN_BENIGN: 0.0,
    ANSWER_LIKELY_BENIGN: 0.25,
    ANSWER_UNCERTAIN: 0.5,
    ANSWER_LIKELY_MALIGNANT: 0.75,
    ANSWER_CERTAIN_MALIGNANT: 1.0,
}

BinaryLabel: TypeAlias = Literal[0, 1]


def truth_binary_for(ground_truth: str) -> BinaryLabel | None:
    """返回 FNA 真值的二分类标签；非 FNA 标签返回 None。"""
    return TRUTH_BINARY_BY_GROUND_TRUTH.get(ground_truth)


def predicted_binary_for(answer_text: str) -> BinaryLabel | None:
    """返回医生回答对应的良恶性方向；不确定或非 FNA 回答返回 None。"""
    return PREDICTED_BINARY_BY_ANSWER.get(answer_text)


def malignancy_score_for(answer_text: str, *, teaching: bool = False) -> float | None:
    """返回答案对应的恶性风险分值；teaching=True 用教学站权重。非 FNA 答案返回 None。"""
    table = TEACHING_MALIGNANCY_SCORE_BY_ANSWER if teaching else MALIGNANCY_SCORE_BY_ANSWER
    return table.get(answer_text)


def is_uncertain_answer(answer_text: str) -> bool:
    """返回当前回答是否为 FNA 的“不确定”选项。"""
    return answer_text == ANSWER_UNCERTAIN


def is_answer_correct(answer_text: str, ground_truth: str) -> bool:
    """FNA 按良恶性方向判对；普通任务保留原来的精确匹配。"""
    if not answer_text:
        return False
    correct_answers = CORRECT_ANSWERS_BY_GROUND_TRUTH.get(ground_truth)
    if correct_answers is None:
        return answer_text == ground_truth
    return answer_text in correct_answers


def build_source_note(source_center: str, source_file_path: str) -> str:
    """把来源信息写成结构化 JSON，便于导出时解析。"""
    return json.dumps(
        {
            "source_center": source_center,
            "source_file_path": source_file_path.replace("\\", "/"),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def parse_source_note(note: str | None) -> tuple[str, str]:
    """从题目备注中解析来源中心和原始路径；非 FNA 备注返回空字段。"""
    if not note:
        return "", ""
    try:
        data: Any = json.loads(note)
    except (TypeError, ValueError):
        return "", ""
    if not isinstance(data, dict):
        return "", ""
    return str(data.get("source_center") or ""), str(data.get("source_file_path") or "")
