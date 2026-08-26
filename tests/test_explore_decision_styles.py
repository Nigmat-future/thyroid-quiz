"""医生决策风格分析的行为契约测试。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from app.services.attempt_metrics import AnswerMetricRow

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "explore_decision_styles.py"


def _load_module() -> ModuleType:
    """加载待测分析脚本，避免红灯阶段因模块尚未创建而变成导入错误。"""
    assert SCRIPT_PATH.exists(), "实现脚本尚未创建"
    spec = importlib.util.spec_from_file_location("explore_decision_styles_under_test", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_classify_style_preserves_overlapping_flags() -> None:
    """Given 高敏感度、高特异度且高不确定率，Then 保留多个风格标记。"""
    module = _load_module()
    metrics = module.PhysicianMetrics(
        username="u1",
        display_name="测试医生",
        n=100,
        accuracy=0.80,
        auc=0.90,
        sensitivity=0.90,
        specificity=0.90,
        ppv=0.80,
        npv=0.95,
        uncertain_rate=0.30,
        benign_overcall=0.05,
        malignant_undercall=0.05,
    )

    result = module.classify_style(metrics)

    assert result.primary_style == "平衡型"
    assert result.style_flags == ("平衡型", "犹豫型")


def test_summarize_physician_metrics_uses_uncertain_as_unanswered_for_operating_rates() -> None:
    """Given 含不确定答案的四道题，Then 敏感度/特异度分母排除不确定。"""
    module = _load_module()
    rows = [
        AnswerMetricRow("确定是癌", "确定是癌"),
        AnswerMetricRow("不确定", "确定是癌"),
        AnswerMetricRow("倾向不是癌", "确定不是癌"),
        AnswerMetricRow("倾向是癌", "确定不是癌"),
    ]

    result = module.summarize_physician_metrics("u1", "测试医生", rows)

    assert result.n == 4
    assert result.uncertain_rate == 0.25
    assert result.sensitivity == 1.0
    assert result.specificity == 0.5
    assert result.benign_overcall == 0.5
    assert result.malignant_undercall == 0.0


def test_load_records_keeps_latest_answer_per_physician_question(tmp_path: Path) -> None:
    """Given 同一医生同一题有两次提交，Then 只保留最新提交。"""
    module = _load_module()
    csv_path = tmp_path / "answers.csv"
    csv_path.write_text(
        "attempt_id,username,display_name,task_code,question_id,answer_text,ground_truth,submitted_at\n"
        "1,u1,测试医生,fna_binary_5class,1,倾向不是癌,确定不是癌,2026-01-01 00:00:00\n"
        "2,u1,测试医生,fna_binary_5class,1,倾向是癌,确定不是癌,2026-01-02 00:00:00\n",
        encoding="utf-8",
    )

    loaded = module.load_records(csv_path)

    assert loaded.raw_rows == 2
    assert loaded.deduplicated_rows == 1
    assert loaded.records[0].answer_text == "倾向是癌"
