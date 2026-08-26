#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib"]
# ///

# ─── How to run ───
# 1. Install uv (if not installed):
#      curl -LsSf https://astral.sh/uv/install.sh | sh
# 2. Run directly (no venv, no pip install needed):
#      uv run explore_decision_styles.py [ARGS]
# 3. Or make executable and run:
#      chmod +x explore_decision_styles.py && ./explore_decision_styles.py
# ──────────────────

"""按医生汇总 FNA 五档回答，标注可重叠的决策风格并绘图。"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt

from app.services.attempt_metrics import AnswerMetricRow, summarize_attempt_metrics
from app.services.fna import (
    ANSWER_CERTAIN_BENIGN,
    ANSWER_CERTAIN_MALIGNANT,
    malignancy_score_for,
    truth_binary_for,
)

ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_DATA: Final = ROOT / ".tmp" / "answers_export.csv"
DEFAULT_OUT: Final = ROOT / "output" / "exploration"
STYLE_COLORS: Final = {
    "激进型": "#C44E52",
    "保守型": "#4C72B0",
    "平衡型": "#55A868",
    "犹豫型": "#DD8452",
    "未分类": "#999999",
}


@dataclass(frozen=True, slots=True)
class AnswerRecord:
    username: str
    display_name: str
    question_id: str
    submitted_at: str
    attempt_id: int
    answer_text: str
    ground_truth: str


@dataclass(frozen=True, slots=True)
class PhysicianMetrics:
    username: str
    display_name: str
    n: int
    accuracy: float | None
    auc: float | None
    sensitivity: float | None
    specificity: float | None
    ppv: float | None
    npv: float | None
    uncertain_rate: float | None
    benign_overcall: float | None
    malignant_undercall: float | None


@dataclass(frozen=True, slots=True)
class StyleClassification:
    primary_style: str
    style_flags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StyleRules:
    operating_point: float = 0.80
    error_rate: float = 0.20
    uncertain_rate: float = 0.20


@dataclass(frozen=True, slots=True)
class PhysicianReport:
    metrics: PhysicianMetrics
    primary_style: str
    style_flags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LoadedData:
    records: tuple[AnswerRecord, ...]
    raw_rows: int
    deduplicated_rows: int


DEFAULT_STYLE_RULES: Final = StyleRules()


def _record_from_row(row: dict[str, str | None]) -> AnswerRecord | None:
    username = (row.get("username") or "").strip()
    question_id = (row.get("question_id") or "").strip()
    answer = (row.get("answer_text") or "").strip()
    truth = (row.get("ground_truth") or "").strip()
    if row.get("task_code") != "fna_binary_5class" or not username or not question_id or not answer:
        return None
    if truth_binary_for(truth) is None or malignancy_score_for(answer) is None:
        return None
    try:
        attempt_id = int(row.get("attempt_id") or 0)
    except ValueError:
        attempt_id = 0
    return AnswerRecord(
        username,
        (row.get("display_name") or username).strip() or username,
        question_id,
        row.get("submitted_at") or "",
        attempt_id,
        answer,
        truth,
    )


def load_records(path: Path) -> LoadedData:
    """读取 CSV，并按医生×题目保留最新提交，过滤非 FNA 或非法答案。"""
    if not path.exists():
        raise FileNotFoundError(f"缺少输入数据: {path}")
    csv.field_size_limit(10_000_000)
    latest: dict[tuple[str, str], AnswerRecord] = {}
    raw_rows = 0
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        for row in csv.DictReader(handle):
            raw_rows += 1
            record = _record_from_row(row)
            if record is None:
                continue
            key = (record.username, record.question_id)
            previous = latest.get(key)
            if previous is None or (record.submitted_at, record.attempt_id) >= (
                previous.submitted_at,
                previous.attempt_id,
            ):
                latest[key] = record
    records = tuple(sorted(latest.values(), key=lambda r: (r.username, r.question_id)))
    return LoadedData(records, raw_rows, len(records))


def summarize_physician_metrics(
    username: str, display_name: str, rows: Sequence[AnswerMetricRow]
) -> PhysicianMetrics:
    """汇总一个医生；敏感度、特异度、PPV、NPV 的分母排除“不确定”。"""
    metrics = summarize_attempt_metrics(rows)
    benign = [r for r in rows if r.ground_truth == ANSWER_CERTAIN_BENIGN]
    malignant = [r for r in rows if r.ground_truth == ANSWER_CERTAIN_MALIGNANT]
    overcall = sum(
        1
        for r in benign
        if malignancy_score_for(r.answer_text) is not None
        and malignancy_score_for(r.answer_text) >= 0.7
    )
    undercall = sum(
        1
        for r in malignant
        if malignancy_score_for(r.answer_text) is not None
        and malignancy_score_for(r.answer_text) <= 0.3
    )
    return PhysicianMetrics(
        username,
        display_name,
        metrics.total,
        metrics.accuracy,
        metrics.auc,
        metrics.sensitivity,
        metrics.specificity,
        metrics.ppv,
        metrics.npv,
        metrics.uncertain / metrics.total if metrics.total else None,
        overcall / len(benign) if benign else None,
        undercall / len(malignant) if malignant else None,
    )


def classify_style(
    metrics: PhysicianMetrics, rules: StyleRules = DEFAULT_STYLE_RULES
) -> StyleClassification:
    """按固定阈值返回主风格和全部命中的风格标记，不消除重叠。"""
    sens, spec = metrics.sensitivity, metrics.specificity
    aggressive = (
        sens is not None
        and spec is not None
        and sens >= rules.operating_point
        and spec < rules.operating_point
    ) or (metrics.benign_overcall is not None and metrics.benign_overcall >= rules.error_rate)
    conservative = (
        sens is not None
        and spec is not None
        and spec >= rules.operating_point
        and sens < rules.operating_point
    ) or (
        metrics.malignant_undercall is not None and metrics.malignant_undercall >= rules.error_rate
    )
    balanced = (
        sens is not None
        and spec is not None
        and sens >= rules.operating_point
        and spec >= rules.operating_point
    )
    hesitant = metrics.uncertain_rate is not None and metrics.uncertain_rate >= rules.uncertain_rate
    flags = tuple(
        label
        for label, matched in (
            ("激进型", aggressive),
            ("保守型", conservative),
            ("平衡型", balanced),
            ("犹豫型", hesitant),
        )
        if matched
    )
    primary = next(
        (label for label in ("平衡型", "激进型", "保守型", "犹豫型") if label in flags), "未分类"
    )
    return StyleClassification(primary, flags)


def build_report(
    records: Sequence[AnswerRecord], rules: StyleRules = DEFAULT_STYLE_RULES
) -> tuple[PhysicianReport, ...]:
    """生成医生画像表，按 AUC 降序、样本量降序、用户名升序排列。"""
    grouped: dict[str, list[AnswerMetricRow]] = defaultdict(list)
    names: dict[str, str] = {}
    for record in records:
        grouped[record.username].append(AnswerMetricRow(record.answer_text, record.ground_truth))
        names[record.username] = record.display_name
    reports: list[PhysicianReport] = []
    for username, rows in grouped.items():
        metrics = summarize_physician_metrics(username, names[username], rows)
        style = classify_style(metrics, rules)
        reports.append(PhysicianReport(metrics, style.primary_style, style.style_flags))
    return tuple(
        sorted(reports, key=lambda r: (-(r.metrics.auc or -1.0), -r.metrics.n, r.metrics.username))
    )


def _setup_style() -> None:
    """设置中文字体和适合论文图的简洁样式。"""
    available = {font.name for font in fm.fontManager.ttflist}
    cjk = next(
        (name for name in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC") if name in available),
        "DejaVu Sans",
    )
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": [cjk, "Arial"],
            "font.size": 7,
            "axes.titlesize": 8,
            "axes.labelsize": 7,
            "xtick.labelsize": 6,
            "ytick.labelsize": 6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "axes.unicode_minus": False,
        }
    )


def _points(
    reports: Sequence[PhysicianReport], x: str, y: str
) -> tuple[list[float], list[float], list[str], list[str]]:
    xs: list[float] = []
    ys: list[float] = []
    names: list[str] = []
    styles: list[str] = []
    for report in reports:
        xv, yv = getattr(report.metrics, x), getattr(report.metrics, y)
        if xv is not None and yv is not None:
            xs.append(xv)
            ys.append(yv)
            names.append(report.metrics.display_name)
            styles.append(report.primary_style)
    return xs, ys, names, styles


def _scatter(
    ax: mpl.axes.Axes,
    reports: Sequence[PhysicianReport],
    x: str,
    y: str,
    title: str,
    xlabel: str,
    ylabel: str,
) -> None:
    xs, ys, names, styles = _points(reports, x, y)
    for index, (xv, yv, _name, style) in enumerate(zip(xs, ys, names, styles, strict=True), 1):
        ax.scatter(
            xv, yv, s=24, color=STYLE_COLORS[style], edgecolors="white", linewidths=0.4, zorder=2
        )
        ax.annotate(str(index), (xv, yv), xytext=(3, 3), textcoords="offset points", fontsize=5)
    ax.set(title=title, xlabel=xlabel, ylabel=ylabel, xlim=(-0.03, 1.03), ylim=(-0.03, 1.03))
    ax.grid(True, linewidth=0.3, alpha=0.3)


def save_figure(reports: Sequence[PhysicianReport], png_path: Path) -> None:
    """生成四面板 PNG，并同步保存 PDF/SVG。"""
    _setup_style()
    fig, axes = plt.subplots(2, 2, figsize=(10.5, 7.6))
    fig.subplots_adjust(left=0.07, right=0.98, bottom=0.11, top=0.94, wspace=0.20, hspace=0.30)
    _scatter(
        axes[0, 0], reports, "specificity", "sensitivity", "a  敏感度–特异度", "特异度", "敏感度"
    )
    _scatter(axes[0, 1], reports, "uncertain_rate", "auc", "b  AUC–不确定率", "不确定率", "AUC")
    _scatter(
        axes[1, 0],
        reports,
        "benign_overcall",
        "malignant_undercall",
        "c  过度呼叫–漏判权衡",
        "良性过度呼叫",
        "恶性漏判",
    )
    axes[1, 0].plot([0, 1], [0, 1], "--", color="#AAAAAA", linewidth=0.5)
    table_ax = axes[1, 1]
    table_ax.axis("off")
    table_ax.set_title("d  医生画像表（散点编号对应本表）", loc="left", fontsize=8, pad=2)
    rows = [
        [
            f"{index} {r.metrics.display_name[:5]}",
            r.primary_style,
            "/".join(r.style_flags) or "—",
            f"{r.metrics.auc:.3f}" if r.metrics.auc is not None else "—",
            f"{r.metrics.uncertain_rate:.2f}" if r.metrics.uncertain_rate is not None else "—",
        ]
        for index, r in enumerate(reports, 1)
    ]
    table = table_ax.table(
        cellText=rows,
        colLabels=["医生", "主风格", "命中标记", "AUC", "不确定率"],
        loc="center",
        cellLoc="center",
        colLoc="center",
        colWidths=[0.21, 0.17, 0.36, 0.12, 0.14],
        bbox=[0.0, 0.0, 1.0, 0.91],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(4.6)
    for cell in table.get_celld().values():
        cell.set_edgecolor("#D9D9D9")
    handles = [
        plt.Line2D([], [], marker="o", linestyle="", color=color, label=label, markersize=4)
        for label, color in STYLE_COLORS.items()
        if label != "未分类"
    ]
    fig.legend(
        handles=handles,
        labels=[h.get_label() for h in handles],
        loc="lower center",
        ncol=4,
        bbox_to_anchor=(0.5, 0.99),
        fontsize=6,
    )
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(png_path.with_suffix(".pdf"), bbox_inches="tight", facecolor="white")
    fig.savefig(png_path.with_suffix(".svg"), bbox_inches="tight", facecolor="white")
    plt.close(fig)


def write_json(
    path: Path, reports: Sequence[PhysicianReport], loaded: LoadedData, rules: StyleRules
) -> None:
    """写出可供后续合并报告消费的画像表和分析元数据。"""
    rows = []
    for report in reports:
        rows.append(
            {
                **asdict(report.metrics),
                "primary_style": report.primary_style,
                "style_flags": list(report.style_flags),
            }
        )
    payload = {
        "analysis": "医生决策风格",
        "input": {
            "raw_rows": loaded.raw_rows,
            "deduplicated_rows": loaded.deduplicated_rows,
            "dedupe": "username × question_id 保留 submitted_at/attempt_id 最新记录",
        },
        "style_rules": {
            "operating_point": rules.operating_point,
            "error_rate": rules.error_rate,
            "uncertain_rate": rules.uncertain_rate,
            "definitions": {
                "激进型": "敏感度≥0.80且特异度<0.80，或良性过度呼叫≥0.20",
                "保守型": "特异度≥0.80且敏感度<0.80，或恶性漏判≥0.20",
                "平衡型": "敏感度≥0.80且特异度≥0.80",
                "犹豫型": "不确定率≥0.20",
            },
            "primary_priority": ["平衡型", "激进型", "保守型", "犹豫型"],
        },
        "n_physicians": len(rows),
        "physicians": rows,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="生成医生决策风格四面板图")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    loaded = load_records(args.data)
    reports = build_report(loaded.records)
    png_path = args.output_dir / "fig_decision_style.png"
    save_figure(reports, png_path)
    write_json(args.output_dir / "fig_decision_style.json", reports, loaded, DEFAULT_STYLE_RULES)
    print(
        f"[ok] physicians={len(reports)} raw_rows={loaded.raw_rows} "
        f"deduplicated_rows={loaded.deduplicated_rows}"
    )
    print(
        f"[ok] {png_path}, {png_path.with_suffix('.pdf')}, "
        f"{png_path.with_suffix('.svg')}, "
        f"{args.output_dir / 'fig_decision_style.json'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
