# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf"]
# ///
"""Translate the vector text layer of the combined publication figures into Chinese."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

import fitz

FONT_PATH: Final = Path(r"C:\Windows\Fonts\msyh.ttc")
FONT_NAME: Final = "msyh"
CJK_FONT: Final = fitz.Font(fontfile=str(FONT_PATH))
TRANSLATIONS: Final[dict[str, str]] = {
    "Junior": "初级",
    "Senior": "高级",
    "Jr": "初级",
    "Primary": "初级",
    "Intermediate": "中级",
    "Advanced": "高级",
    "Sr": "高级",
    "Jr rank": "初级职称",
    "Attending": "中级职称",
    "Sr rank": "高级职称",
    "Junior rank": "初级职称",
    "Senior rank": "高级职称",
    "Class III-A": "三甲医院",
    "Other hospitals": "其他医院",
    "Class III Grade A": "三甲医院",
    "Class III-A Other hospitals": "三甲医院  其他医院",
    "Physicians (n)": "医师数（n）",
    "Physician count": "医师人数",
    "Answered items": "答题数",
    "Answer volume": "答题量",
    "Response mix (%)": "回答构成（%）",
    "Five-class mix": "五分类构成",
    "Def. benign": "明确良性",
    "Prob. benign": "倾向良性",
    "Uncertain": "不确定",
    "Prob. malignant": "倾向恶性",
    "Def. malignant": "明确恶性",
    "Cohort by years of practice  ·  n=30 physicians, 45,211 items": (
        "按执业年限分层队列 · n=30 名医师，45,211 题"
    ),
    "Cohort by professional rank  ·  n=30 physicians, 45,211 items": (
        "按职称分层队列 · n=30 名医师，45,211 题"
    ),
    "Cohort by hospital tier  ·  n=30 physicians, 45,211 items": (
        "按医院等级分层队列 · n=30 名医师，45,211 题"
    ),
    "Physicians with ≥50 answered items. Malignant ground-truth prevalence: Junior 23.3%, Senior 23.5%.": (  # noqa: E501
        "纳入答题数≥50 的医师。恶性金标准占比：初级 23.3%，高级 23.5%。"
    ),
    (
        "Physicians with ≥50 answered items. Malignant ground-truth prevalence: "
        "Jr 23.2%, Intermediate 23.4%, Sr 23.5%."
    ): (
        "纳入答题数≥50 的医师。恶性金标准占比：初级 23.2%，中级 23.4%，高级 23.5%。"
    ),
    (
        "Physicians with ≥50 answered items. Malignant ground-truth prevalence: "
        "Primary 23.2%, Intermediate 23.4%, Advanced 23.5%."
    ): (
        "纳入答题数≥50 的医师。恶性金标准占比：初级 23.2%，中级 23.4%，高级 23.5%。"
    ),
    (
        "Physicians with ≥50 answered items. Malignant ground-truth prevalence: "
        "Class III-A 23.4%, Other hospitals 23.4%."
    ): (
        "纳入答题数≥50 的医师。恶性金标准占比：三甲医院 23.4%，其他医院 23.4%。"
    ),
    "AUC": "曲线下面积",
    "AUC (primary endpoint)": "曲线下面积（主要终点）",
    "Accuracy": "准确率",
    "Sensitivity": "敏感度",
    "Specificity": "特异度",
    "PPV": "阳性预测值",
    "NPV": "阴性预测值",
    "Percentage (%)": "百分比（%）",
    "Secondary metrics": "次要指标",
    "Junior (<10 y)": "初级（<10年）",
    "Senior (≥10 y)": "高级（≥10年）",
    "Diagnostic performance by years of practice": "按执业年限分层的诊断表现",
    "Diagnostic performance by professional rank": "按职称分层的诊断表现",
    "Diagnostic performance by hospital tier": "按医院等级分层的诊断表现",
    "Error bars: physician-clustered bootstrap 95% CI (AUC) or Wilson 95% CI (rates). Scores: 0 / 0.3 / 0.5 / 0.7 / 1.0.  n under a: physicians / answered items.": (  # noqa: E501
        "误差线：医师聚类自助法 95% 置信区间（曲线下面积）或威尔逊 95% 置信区间（比例）。评分：0 / 0.3 / 0.5 / 0.7 / 1.0。a 下方 n：医师数/答题数。"  # noqa: E501
    ),
    "Uncertain responses (%)": "不确定回答（%）",
    "Uncertainty rate": "不确定率",
    "Strategy deviation (%)": "策略偏差（%）",
    "Overcall versus undercall": "过度判读与低估判读",
    "Benign overcall": "良性过度判读",
    "Malignant undercall": "恶性低估判读",
    "Five-class response heatmap (%)": "五分类回答热图（%）",
    "Mean malignancy score": "平均恶性倾向评分",
    "Score shift by ground truth": "按金标准的评分偏移",
    "Benign cases": "良性病例",
    "Malignant cases": "恶性病例",
    "Answer strategy by years of practice": "按执业年限分层的答题策略",
    "Answer strategy by professional rank": "按职称分层的答题策略",
    "Answer strategy by hospital tier": "按医院等级分层的答题策略",
    "Overcall: benign scored ≥ probably malignant. Undercall: malignant scored ≤ probably benign. Error bars: Wilson 95% CI.": (  # noqa: E501
        "过度判读：良性评分≥倾向恶性。低估判读：恶性评分≤倾向良性。误差线：威尔逊 95% 置信区间。"
    ),
    "Easy": "易",
    "Mid": "中",
    "Hard": "难",
    "Diagnostic performance by case difficulty and experience": "不同病例难度与经验分层的诊断表现",
    "Time (s)": "用时（秒）",
    "Median time (IQR)": "中位用时（四分位距）",
    "Correct": "正确",
    "Incorrect": "错误",
    "Median time (s)": "中位用时（秒）",
    "Time by outcome": "按作答结果的用时",
    "Fast": "快",
    "Slow": "慢",
    "Accuracy (%)": "准确率（%）",
    "Accuracy by speed tercile": "按用时三分位的准确率",
    "Answer time (window 1–600s; n=30665)": "答题用时（范围 1–600 秒；n=30665）",
    "Batch": "批次",
    "Learning curve by batch and experience": "按批次和经验分层的学习曲线",
    "AUC (95% bootstrap CI)": "曲线下面积（95%自助法置信区间）",
    "a Per-physician AUC": "a 单医师曲线下面积",
    "Per-physician AUC": "单医师曲线下面积",
    "Rank": "职称",
    "Title": "职称",
    "Figure S1": "图 S1",
    "1 − specificity": "1−特异度",
    "Years of practice": "执业年限",
    "Junior  0.760": "初级  0.760",
    "Senior  0.836": "高级  0.836",
    "Professional rank": "职称",
    "Jr  0.754": "初级  0.754",
    "Intermediate  0.818": "中级  0.818",
    "Sr  0.841": "高级  0.841",
    "Primary  0.754": "初级  0.754",
    "Advanced  0.841": "高级  0.841",
    "Hospital tier": "医院等级",
    "Class III-A  0.806": "三甲医院  0.806",
    "Other hospitals  0.885": "其他医院  0.885",
    "Figure S2  Pooled ROC curves by stratum": "图 S2  各分层汇总受试者工作特征曲线",
    "Supplementary Figure  ·  Cohort composition by experience strata": (
        "补充图  ·  按经验分层的队列构成"
    ),
    "Supplementary Figure  ·  Performance by professional title and learning": (
        "补充图  ·  按职称分层的诊断表现与学习曲线"
    ),
    "Supplementary Figure  ·  Answer strategy by stratum": (
        "补充图  ·  各分层答题策略"
    ),
    "Supplementary Figure  ·  Answer strategy by years and professional title": (
        "补充图  ·  按年限与职称分层的答题策略"
    ),
    "Supplementary Figure  ·  Answer strategy by geographic region": (
        "补充图  ·  按地区分层的答题策略"
    ),
}


@dataclass(frozen=True, slots=True)
class Replacement:
    rect: fitz.Rect
    text: str
    font_size: float
    color: tuple[float, float, float]
    rotate: int


def _color_from_int(color: int) -> tuple[float, float, float]:
    return ((color >> 16) / 255, ((color >> 8) & 255) / 255, (color & 255) / 255)


def _rotation(direction: tuple[float, float]) -> int:
    return 90 if direction == (0.0, -1.0) else 0


def _insertion_rect(replacement: Replacement) -> fitz.Rect:
    rect = replacement.rect
    required_length = CJK_FONT.text_length(replacement.text, fontsize=replacement.font_size)
    available_length = rect.height if replacement.rotate == 90 else rect.width
    padding = max(0, required_length - available_length) / 2 + 0.4
    if replacement.rotate == 90:
        return fitz.Rect(rect.x0 - 0.4, rect.y0 - padding, rect.x1 + 0.4, rect.y1 + padding)
    return fitz.Rect(rect.x0 - padding, rect.y0 - 0.4, rect.x1 + padding, rect.y1 + 0.4)


def _replacements(page: fitz.Page) -> list[Replacement]:
    replacements: list[Replacement] = []
    for block in page.get_text("dict")["blocks"]:
        if "lines" not in block:
            continue
        for line in block["lines"]:
            direction = tuple(line["dir"])
            for span in line["spans"]:
                translated = TRANSLATIONS.get(span["text"])
                if translated is None:
                    continue
                replacements.append(
                    Replacement(
                        rect=fitz.Rect(span["bbox"]),
                        text=translated,
                        font_size=float(span["size"]),
                        color=_color_from_int(int(span["color"])),
                        rotate=_rotation(direction),
                    )
                )
    return replacements


def _insert_replacement(page: fitz.Page, replacement: Replacement) -> None:
    rect = _insertion_rect(replacement)
    font_size = replacement.font_size
    while font_size >= 3:
        spare_height = page.insert_textbox(
            rect,
            replacement.text,
            fontname=FONT_NAME,
            fontsize=font_size,
            color=replacement.color,
            rotate=replacement.rotate,
            align=fitz.TEXT_ALIGN_CENTER,
        )
        if spare_height >= 0:
            return
        font_size -= 0.25
    raise RuntimeError(f"无法在指定区域放置中文文本：{replacement.text}")


def translate_figure_pdf(source_path: Path, target_path: Path) -> int:
    """Create a Chinese copy of a figure PDF while preserving vector artwork."""
    if not FONT_PATH.exists():
        raise FileNotFoundError(FONT_PATH)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    translated_count = 0
    with fitz.open(source_path) as document:
        for page in document:
            replacements = _replacements(page)
            for replacement in replacements:
                page.add_redact_annot(replacement.rect, fill=(1, 1, 1))
            if replacements:
                page.apply_redactions()
                page.insert_font(fontname=FONT_NAME, fontfile=str(FONT_PATH))
                for replacement in replacements:
                    _insert_replacement(page, replacement)
            translated_count += len(replacements)
        document.save(target_path, garbage=4, deflate=True)
    return translated_count
