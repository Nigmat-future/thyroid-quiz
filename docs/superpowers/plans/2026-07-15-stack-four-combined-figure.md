# Stack-four Combined Figure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 `fig1_roc` 至 `fig6_metrics_table` 合成为方案 A 的 3 行 × 2 列总览图，并导出 PNG、PDF、SVG。

**Architecture:** 新建独立组合脚本，不改动现有 531 行绘图脚本。PNG 使用 Pillow 按比例排版，PDF 使用 PyMuPDF 的 `show_pdf_page` 保留源 PDF 矢量内容，SVG 将六个源 SVG 内联到统一画布并为内部 ID 加面板前缀，避免裁剪路径冲突。

**Tech Stack:** Python 3.11、Pillow、PyMuPDF、标准库 `xml.etree.ElementTree`、pytest、uv。

---

## File Structure

- Create: `scripts/combine_stack_four_nature.py` — 读取六组源文件、计算 3×2 布局并导出三种合并格式。
- Create: `tests/test_combine_stack_four_nature.py` — 纯布局单元测试和三格式端到端组合测试。
- Create: `output/stack_four_nature/fig_all_combined.{png,pdf,svg}` — 最终产物，不覆盖现有文件。

### Task 1: 用测试固定布局和导出合同

**Files:**
- Create: `tests/test_combine_stack_four_nature.py`

- [ ] **Step 1: 写比例适配的失败测试**

```python
from pathlib import Path

from scripts.combine_stack_four_nature import Box, fit_inside


def test_fit_inside_preserves_aspect_ratio() -> None:
    target = Box(x=10.0, y=20.0, width=200.0, height=100.0)

    fitted = fit_inside(source_width=100.0, source_height=100.0, target=target)

    assert fitted == Box(x=60.0, y=20.0, width=100.0, height=100.0)
```

- [ ] **Step 2: 运行测试并确认因模块尚不存在而失败**

Run: `uv run --with pytest --with pillow --with pymupdf pytest tests/test_combine_stack_four_nature.py::test_fit_inside_preserves_aspect_ratio -v`

Expected: FAIL，错误为 `ModuleNotFoundError: scripts.combine_stack_four_nature`。

- [ ] **Step 3: 写三格式端到端失败测试**

```python
from pathlib import Path

import fitz
from PIL import Image

from scripts.combine_stack_four_nature import PANELS, combine_figure_set


def _write_tiny_sources(directory: Path) -> None:
    directory.mkdir(parents=True)
    for panel in PANELS:
        (directory / f"{panel.stem}.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">'
            '<text id="method" x="5" y="25">ThyroPADA</text></svg>',
            encoding="utf-8",
        )
        Image.new("RGB", (100, 50), "white").save(directory / f"{panel.stem}.png")
        document = fitz.open()
        page = document.new_page(width=100, height=50)
        page.insert_text((5, 25), "ThyroPADA")
        document.save(directory / f"{panel.stem}.pdf")
        document.close()


def test_combine_figure_set_creates_complete_bundle(tmp_path: Path) -> None:
    source_dir = tmp_path / "sources"
    _write_tiny_sources(source_dir)
    output_stem = tmp_path / "fig_all_combined"

    outputs = combine_figure_set(source_dir=source_dir, output_stem=output_stem)

    assert {path.suffix for path in outputs} == {".png", ".pdf", ".svg"}
    assert all(path.exists() and path.stat().st_size > 0 for path in outputs)
    svg = output_stem.with_suffix(".svg").read_text(encoding="utf-8")
    assert "ThyroPADA" in svg
    assert all(f">{letter}<" in svg for letter in "abcdef")
```

- [ ] **Step 4: 运行完整测试并确认仍失败**

Run: `uv run --with pytest --with pillow --with pymupdf pytest tests/test_combine_stack_four_nature.py -v`

Expected: FAIL，原因仍是组合模块尚不存在。

### Task 2: 实现独立的三格式组合脚本

**Files:**
- Create: `scripts/combine_stack_four_nature.py`

- [ ] **Step 1: 建立类型、面板顺序和布局计算**

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Final


@dataclass(frozen=True, slots=True)
class Panel:
    letter: str
    stem: str


@dataclass(frozen=True, slots=True)
class Box:
    x: float
    y: float
    width: float
    height: float


PANELS: Final = (
    Panel("a", "fig1_roc"),
    Panel("b", "fig2_metric_bars"),
    Panel("c", "fig3_auc_lollipop"),
    Panel("d", "fig4_operating_scatter"),
    Panel("e", "fig5_strategy_heatmap"),
    Panel("f", "fig6_metrics_table"),
)

CANVAS_WIDTH: Final = 2400
CANVAS_HEIGHT: Final = 1800
MARGIN: Final = 36
GAP: Final = 24
LABEL_BAND: Final = 44


def fit_inside(*, source_width: float, source_height: float, target: Box) -> Box:
    scale = min(target.width / source_width, target.height / source_height)
    width = source_width * scale
    height = source_height * scale
    return Box(
        x=target.x + (target.width - width) / 2,
        y=target.y + (target.height - height) / 2,
        width=width,
        height=height,
    )
```

- [ ] **Step 2: 实现 PNG 组合**

```python
def write_png(source_dir: Path, output_path: Path, boxes: tuple[Box, ...]) -> None:
    canvas = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), "white")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 32)
    for panel, box in zip(PANELS, boxes, strict=True):
        with Image.open(source_dir / f"{panel.stem}.png") as source:
            content = Box(box.x, box.y + LABEL_BAND, box.width, box.height - LABEL_BAND)
            fitted = fit_inside(
                source_width=float(source.width),
                source_height=float(source.height),
                target=content,
            )
            resized = source.convert("RGB").resize(
                (round(fitted.width), round(fitted.height)),
                Image.Resampling.LANCZOS,
            )
            canvas.paste(resized, (round(fitted.x), round(fitted.y)))
        draw.text((box.x + 8, box.y + 4), panel.letter, fill="black", font=font)
    canvas.save(output_path, dpi=(300, 300), optimize=True)
```

- [ ] **Step 3: 实现 PDF 矢量组合**

```python
def write_pdf(source_dir: Path, output_path: Path, boxes: tuple[Box, ...]) -> None:
    output = fitz.open()
    page = output.new_page(width=CANVAS_WIDTH, height=CANVAS_HEIGHT)
    for panel, box in zip(PANELS, boxes, strict=True):
        source = fitz.open(source_dir / f"{panel.stem}.pdf")
        source_page = source[0]
        content = Box(box.x, box.y + LABEL_BAND, box.width, box.height - LABEL_BAND)
        fitted = fit_inside(
            source_width=source_page.rect.width,
            source_height=source_page.rect.height,
            target=content,
        )
        page.show_pdf_page(
            fitz.Rect(fitted.x, fitted.y, fitted.x + fitted.width, fitted.y + fitted.height),
            source,
            0,
        )
        page.insert_text((box.x + 8, box.y + 32), panel.letter, fontsize=32, fontname="hebo")
        source.close()
    output.save(output_path, garbage=4, deflate=True)
    output.close()
```

- [ ] **Step 4: 实现自包含 SVG 组合并前缀化内部 ID**

```python
def _prefix_ids(root: Element, prefix: str) -> None:
    replacements: dict[str, str] = {}
    for element in root.iter():
        identifier = element.get("id")
        if identifier is not None:
            replacements[identifier] = f"{prefix}-{identifier}"
            element.set("id", replacements[identifier])
    for element in root.iter():
        for attribute, value in tuple(element.attrib.items()):
            for old, new in replacements.items():
                value = value.replace(f"url(#{old})", f"url(#{new})")
                if value == f"#{old}":
                    value = f"#{new}"
            element.set(attribute, value)


def write_svg(source_dir: Path, output_path: Path, boxes: tuple[Box, ...]) -> None:
    register_namespace("", "http://www.w3.org/2000/svg")
    output = Element("{http://www.w3.org/2000/svg}svg", {
        "viewBox": f"0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}",
        "width": str(CANVAS_WIDTH),
        "height": str(CANVAS_HEIGHT),
    })
    SubElement(output, "{http://www.w3.org/2000/svg}rect", {
        "width": "100%", "height": "100%", "fill": "white",
    })
    for panel, box in zip(PANELS, boxes, strict=True):
        source_root = parse(source_dir / f"{panel.stem}.svg").getroot()
        _prefix_ids(source_root, panel.letter)
        view_box = source_root.attrib["viewBox"]
        _, _, source_width, source_height = (float(value) for value in view_box.split())
        content = Box(box.x, box.y + LABEL_BAND, box.width, box.height - LABEL_BAND)
        fitted = fit_inside(source_width=source_width, source_height=source_height, target=content)
        nested = SubElement(output, "{http://www.w3.org/2000/svg}svg", {
            "x": str(fitted.x), "y": str(fitted.y),
            "width": str(fitted.width), "height": str(fitted.height),
            "viewBox": view_box, "preserveAspectRatio": "xMidYMid meet",
        })
        nested.extend(deepcopy(child) for child in source_root)
        label = SubElement(output, "{http://www.w3.org/2000/svg}text", {
            "x": str(box.x + 8), "y": str(box.y + 32),
            "font-family": "Arial, Helvetica, sans-serif",
            "font-size": "32", "font-weight": "bold",
        })
        label.text = panel.letter
    ElementTree(output).write(output_path, encoding="utf-8", xml_declaration=True)
```

- [ ] **Step 5: 连接 3×2 布局、输入验证和 CLI**

```python
def panel_boxes() -> tuple[Box, ...]:
    cell_width = (CANVAS_WIDTH - 2 * MARGIN - GAP) / 2
    cell_height = (CANVAS_HEIGHT - 2 * MARGIN - 2 * GAP) / 3
    return tuple(
        Box(
            x=MARGIN + (index % 2) * (cell_width + GAP),
            y=MARGIN + (index // 2) * (cell_height + GAP),
            width=cell_width,
            height=cell_height,
        )
        for index in range(len(PANELS))
    )


def combine_figure_set(*, source_dir: Path, output_stem: Path) -> tuple[Path, Path, Path]:
    expected = tuple(source_dir / f"{panel.stem}{suffix}" for panel in PANELS for suffix in (".png", ".pdf", ".svg"))
    missing = tuple(path for path in expected if not path.exists())
    if missing:
        raise FileNotFoundError("Missing source figures: " + ", ".join(str(path) for path in missing))
    output_stem.parent.mkdir(parents=True, exist_ok=True)
    png_path = output_stem.with_suffix(".png")
    pdf_path = output_stem.with_suffix(".pdf")
    svg_path = output_stem.with_suffix(".svg")
    boxes = panel_boxes()
    write_png(source_dir, png_path, boxes)
    write_pdf(source_dir, pdf_path, boxes)
    write_svg(source_dir, svg_path, boxes)
    return png_path, pdf_path, svg_path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    source_dir = root / "output" / "stack_four_nature"
    combine_figure_set(source_dir=source_dir, output_stem=source_dir / "fig_all_combined")
    return 0
```

- [ ] **Step 6: 运行测试并确认转绿**

Run: `uv run --with pytest --with pillow --with pymupdf pytest tests/test_combine_stack_four_nature.py -v`

Expected: PASS，2 tests passed。

### Task 3: 生成并验证正式合并图

**Files:**
- Create: `output/stack_four_nature/fig_all_combined.png`
- Create: `output/stack_four_nature/fig_all_combined.pdf`
- Create: `output/stack_four_nature/fig_all_combined.svg`

- [ ] **Step 1: 运行组合脚本**

Run: `uv run scripts/combine_stack_four_nature.py`

Expected: exit 0，并生成三个 `fig_all_combined` 文件。

- [ ] **Step 2: 验证输出合同**

Run: `Get-Item output/stack_four_nature/fig_all_combined.png,output/stack_four_nature/fig_all_combined.pdf,output/stack_four_nature/fig_all_combined.svg | Select-Object Name,Length`

Expected: 三个文件均存在且大小大于 0。

- [ ] **Step 3: 验证文本和面板完整性**

Run: `rg -o "ThyroPADA|>a<|>b<|>c<|>d<|>e<|>f<" output/stack_four_nature/fig_all_combined.svg`

Expected: 出现 `ThyroPADA` 以及 a–f 六个面板编号；旧称搜索结果为 0。

- [ ] **Step 4: 打开 PNG 做视觉 QA**

检查：六面板顺序正确、无拉伸或裁切、`ThyroPADA` 完整、a–f 不遮挡标题和坐标轴。

- [ ] **Step 5: 运行规则和语法审计**

Run: `python -m py_compile scripts/combine_stack_four_nature.py`

Run: `uv run C:/Users/Nigma/.codex/skills/programming/scripts/python/check-no-excuse-rules.py scripts/combine_stack_four_nature.py`

Expected: 两条命令 exit 0，无新增规则违规。

> Git 提交不在本计划的自动执行范围内；只有用户明确授权后才会暂存或提交这些文件。
