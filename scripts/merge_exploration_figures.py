# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf"]
# ///
"""Merge the seven exploratory analysis figures into one vector PDF."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

import fitz

ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_DIR: Final = ROOT / "output" / "exploration"
DEFAULT_OUTPUT: Final = DEFAULT_SOURCE_DIR / "exploration_figures_combined.pdf"
A4_WIDTH: Final = 595.0
A4_HEIGHT: Final = 842.0


@dataclass(frozen=True, slots=True)
class FigureSpec:
    filename: str
    title: str
    description: str


FIGURE_SPECS: Final = (
    FigureSpec(
        "fig_case_calibration_abstention.pdf",
        "病例争议、五档校准与不确定性",
        "病例级争议地图、五档评分实际恶性率和覆盖率-准确率",
    ),
    FigureSpec(
        "fig_robustness_learning.pdf",
        "医生级稳健性与校正后的学习效应",
        "micro/macro、留一医生法和控制病例构成后的批次变化",
    ),
    FigureSpec(
        "fig_decision_style.pdf",
        "医生决策风格",
        "敏感度-特异度、AUC-不确定率和过度呼叫-漏判权衡",
    ),
    FigureSpec(
        "fig_human_ai_complementarity.pdf",
        "人类与 AI 的互补性",
        "人类、AI、匹配子集和病例级分歧摘要",
    ),
)


def _font_path() -> str | None:
    """Return a Windows CJK font when available."""
    candidates = (
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
    )
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _insert_text(page: fitz.Page, point: tuple[float, float], text: str, *, size: float) -> None:
    fontfile = _font_path()
    kwargs: dict[str, str | float] = {"fontsize": size}
    if fontfile is not None:
        kwargs["fontfile"] = fontfile
        kwargs["fontname"] = "cjk"
    else:
        kwargs["fontname"] = "helv"
    page.insert_text(point, text, **kwargs)


def _write_front_matter(document: fitz.Document, *, limitations: bool = False) -> None:
    page = document.new_page(width=A4_WIDTH, height=A4_HEIGHT)
    _insert_text(page, (54, 100), "ThyroPADA 探索性分析图集", size=24)
    _insert_text(page, (54, 135), "生产环境甲状腺 FNA 五档判读数据", size=15)
    _insert_text(
        page,
        (54, 190),
        "本图集包含病例争议、评分校准、不确定性、稳健性、学习效应、决策风格和人类-AI互补分析。",
        size=11,
    )
    _insert_text(page, (54, 235), "图表目录", size=15)
    y = 270.0
    for index, spec in enumerate(FIGURE_SPECS, start=1):
        _insert_text(page, (60, y), f"{index}. {spec.title}", size=11)
        _insert_text(page, (78, y + 18), spec.description, size=9)
        y += 55
    _insert_text(page, (54, 540), "数据口径", size=15)
    _insert_text(
        page, (60, 575), "输入：.tmp/answers_export.csv；医生和病例均存在重复测量。", size=10
    )
    _insert_text(
        page,
        (60, 600),
        "分数：0 / 0.3 / 0.5 / 0.7 / 1.0，为有序风险分，不直接等同于概率。",
        size=10,
    )
    _insert_text(
        page, (60, 625), "医院小样本组仅作描述性参考；统计区间优先按医生或病例聚类。", size=10
    )
    if limitations:
        _insert_text(page, (54, 700), "解释限制", size=15)
        _insert_text(
            page,
            (60, 735),
            "病例难度、反馈和后续学习效应存在相互关联，结果用于探索，不替代预注册推断。",
            size=10,
        )


def merge_exploration_pdf(*, source_dir: Path, output_path: Path) -> Path:
    """Merge all configured source PDFs with a title and limitations page."""
    missing = [spec.filename for spec in FIGURE_SPECS if not (source_dir / spec.filename).exists()]
    if missing:
        raise FileNotFoundError("Missing exploration figures: " + ", ".join(missing))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    document = fitz.open()
    _write_front_matter(document)
    _write_front_matter(document, limitations=True)
    for spec in FIGURE_SPECS:
        source = fitz.open(source_dir / spec.filename)
        for page_index in range(source.page_count):
            output_page = document.new_page(
                width=source[page_index].rect.width, height=source[page_index].rect.height
            )
            output_page.show_pdf_page(output_page.rect, source, page_index)
        source.close()
    document.save(output_path, garbage=4, deflate=True)
    document.close()
    return output_path


def main() -> int:
    output = merge_exploration_pdf(source_dir=DEFAULT_SOURCE_DIR, output_path=DEFAULT_OUTPUT)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
