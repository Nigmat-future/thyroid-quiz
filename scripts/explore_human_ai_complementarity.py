#!/usr/bin/env -S uv run --script
# ruff: noqa: E501
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=10.4"]
# ///

# ─── How to run ───
# 1. Install uv (if not installed):
#      curl -LsSf https://astral.sh/uv/install.sh | sh
# 2. Run directly (no venv, no pip install needed):
#      uv run scripts/explore_human_ai_complementarity.py
# 3. Or make executable and run:
#      chmod +x scripts/explore_human_ai_complementarity.py
#      ./scripts/explore_human_ai_complementarity.py
# ──────────────────

"""Explore human–AI complementarity for the matched thyroid-image cohort."""

from __future__ import annotations

import base64
import csv
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias, TypedDict

from PIL import Image, ImageDraw, ImageFont

JsonValue: TypeAlias = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
Row: TypeAlias = Mapping[str, str | None]
ROOT = Path(__file__).resolve().parents[1]
BASE_AI = ROOT / ".tmp" / "ai_2000_matched_scores.csv"
ANSWERS = ROOT / ".tmp" / "answers_export.csv"
FALLBACK_AI = ROOT / ".tmp" / "stack_four_ai_scores.csv"
OUT_DIR = ROOT / "output" / "exploration"
FIG_PNG = OUT_DIR / "fig_human_ai_complementarity.png"
FIG_PDF = OUT_DIR / "fig_human_ai_complementarity.pdf"
FIG_SVG = OUT_DIR / "fig_human_ai_complementarity.svg"
OUT_JSON = OUT_DIR / "fig_human_ai_complementarity.json"


@dataclass(frozen=True, slots=True)
class HumanCase:
    question_id: int
    truth: int
    mean_score: float
    center: str
    file_path: str


@dataclass(frozen=True, slots=True)
class AIRecord:
    question_id: int
    truth: int
    center: str
    file_path: str
    scores: dict[str, float]


@dataclass(frozen=True, slots=True)
class PairedCase:
    question_id: int
    truth: int
    human_score: float
    ai_score: float
    center: str
    file_path: str


class OverlapSummary(TypedDict):
    both_correct: int
    human_only_correct: int
    ai_only_correct: int
    both_wrong: int
    n: int


def _number(value: str | None, integer: bool = False) -> float | None:
    """Parse a nullable CSV number at the input boundary."""
    if value is None or not value.strip():
        return None
    try:
        return float(int(value)) if integer else float(value)
    except ValueError:
        return None


def aggregate_human_rows(rows: Iterable[Row]) -> dict[int, HumanCase]:
    """Aggregate available doctor scores into one case-level reader score."""
    grouped: dict[int, list[tuple[int, float, str, str]]] = {}
    for row in rows:
        qid = _number(row.get("question_id"), True)
        truth = _number(row.get("truth_binary"), True)
        score = _number(row.get("doctor_malignancy_score"))
        if qid is None or truth is None or score is None:
            continue
        grouped.setdefault(int(qid), []).append(
            (int(truth), score, row.get("source_center") or "", row.get("source_file_path") or "")
        )  # noqa: E501
    return {
        qid: HumanCase(qid, e[0][0], sum(x[1] for x in e) / len(e), e[0][2], e[0][3])
        for qid, e in grouped.items()
    }


def correctness_overlap(pairs: Iterable[tuple[int, int, int]]) -> OverlapSummary:
    """Classify paired truth/human/AI decisions into four correctness cells."""
    counts: OverlapSummary = {
        "both_correct": 0,
        "human_only_correct": 0,
        "ai_only_correct": 0,
        "both_wrong": 0,
        "n": 0,
    }
    for truth, human_pred, ai_pred in pairs:
        human_ok, ai_ok = human_pred == truth, ai_pred == truth
        counts["n"] += 1
        if human_ok and ai_ok:
            counts["both_correct"] += 1
        elif human_ok:
            counts["human_only_correct"] += 1
        elif ai_ok:
            counts["ai_only_correct"] += 1
        else:
            counts["both_wrong"] += 1
    return counts


def detect_ai_prediction_columns(headers: Sequence[str]) -> list[str]:
    """Return known prediction columns, excluding a1–e13 feature columns."""
    candidates = (
        "ai_bal_p1",
        "ai_m61_p1",
        "ai_score",
        "ai_probability",
        "p1",
        "prediction",
        "probability",
    )
    by_lower = {header.lower(): header for header in headers}
    return [by_lower[name] for name in candidates if name in by_lower]


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str | None]]]:
    csv.field_size_limit(10_000_000)
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames or [], [dict(row) for row in reader]


def _load_ai_records() -> tuple[dict[int, AIRecord], dict[str, JsonValue]]:
    base_headers, base_rows = _read_csv(BASE_AI)
    base: dict[int, AIRecord] = {}
    for row in base_rows:
        qid, truth = _number(row.get("question_id"), True), _number(row.get("truth"), True)
        if qid is not None and truth is not None:
            base[int(qid)] = AIRecord(
                int(qid), int(truth), row.get("center") or "", row.get("file_path") or "", {}
            )
    base_prediction_columns = detect_ai_prediction_columns(base_headers)
    fallback_headers, fallback_rows = _read_csv(FALLBACK_AI) if FALLBACK_AI.exists() else ([], [])
    fallback_prediction_columns = detect_ai_prediction_columns(fallback_headers)
    for row in fallback_rows:
        qid = _number(row.get("question_id"), True)
        if qid is None or int(qid) not in base:
            continue
        values = {
            c: value
            for c in fallback_prediction_columns
            if (value := _number(row.get(c))) is not None
        }
        if values:
            old = base[int(qid)]
            base[int(qid)] = AIRecord(old.question_id, old.truth, old.center, old.file_path, values)
    features = [h for h in base_headers if len(h) > 1 and h[0] in "abe" and h[1:].isdigit()]
    availability: dict[str, JsonValue] = {
        "base_rows": len(base),
        "base_feature_columns": features,
        "base_prediction_columns": base_prediction_columns,
        "fallback_rows": len(fallback_rows),
        "fallback_prediction_columns": fallback_prediction_columns,
        "fallback_source": str(FALLBACK_AI.relative_to(ROOT)) if FALLBACK_AI.exists() else "",
        "matched_question_ids_with_prediction": sum(bool(x.scores) for x in base.values()),
    }
    return base, availability


def _auc(truths: Sequence[int], scores: Sequence[float]) -> float | None:
    positives = [s for y, s in zip(truths, scores, strict=True) if y == 1]
    negatives = [s for y, s in zip(truths, scores, strict=True) if y == 0]
    if not positives or not negatives:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in positives for n in negatives)
    return wins / (len(positives) * len(negatives))


def _metrics(
    name: str, truths: Sequence[int], scores: Sequence[float], source: str
) -> dict[str, JsonValue]:
    preds = [int(score >= 0.5) for score in scores]
    tp = sum(y == 1 and p == 1 for y, p in zip(truths, preds, strict=True))
    tn = sum(y == 0 and p == 0 for y, p in zip(truths, preds, strict=True))
    fp = sum(y == 0 and p == 1 for y, p in zip(truths, preds, strict=True))
    fn = sum(y == 1 and p == 0 for y, p in zip(truths, preds, strict=True))
    n = len(truths)
    return {
        "name": name,
        "source": source,
        "n": n,
        "auc": _auc(truths, scores),
        "accuracy": (tp + tn) / n if n else None,
        "sensitivity": tp / (tp + fn) if tp + fn else None,
        "specificity": tn / (tn + fp) if tn + fp else None,
        "ppv": tp / (tp + fp) if tp + fp else None,
        "npv": tn / (tn + fn) if tn + fn else None,
        "uncertain": sum(abs(s - 0.5) < 1e-12 for s in scores),
        "threshold": 0.5,
    }  # noqa: E501


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size=size, index=0)
            except OSError:
                continue
    return ImageFont.load_default()


def _category(truth: int, human_score: float, ai_score: float) -> str:
    human_ok, ai_ok = int(human_score >= 0.5) == truth, int(ai_score >= 0.5) == truth
    return (
        "both_correct"
        if human_ok and ai_ok
        else "human_only_correct"
        if human_ok
        else "ai_only_correct"
        if ai_ok
        else "both_wrong"
    )


def _draw_figure(
    performance: dict[str, dict[str, JsonValue]],
    overlap: OverlapSummary,
    cases: Sequence[PairedCase],
    top_cases: Sequence[dict[str, JsonValue]],
) -> Image.Image:
    image = Image.new("RGB", (1600, 1000), "white")
    draw = ImageDraw.Draw(image)
    title, label, small = _font(38), _font(22), _font(17)
    draw.text((55, 28), "人类—AI互补性：性能、正确性重叠与分歧病例", fill="#172033", font=title)
    draw.text(
        (58, 78),
        f"question_id 匹配病例 n={len(cases)}；人类分数=病例内医生平均恶性评分",
        fill="#5b6577",
        font=label,
    )
    names = [
        n for n in ("human_mean", "ai_bal_gbm45", "ensemble_mean", "ai_model61") if n in performance
    ]
    x0, y0, chart_h = 70, 150, 280
    draw.text((x0, y0 - 40), "性能比较", fill="#172033", font=label)
    for i, name in enumerate(names):
        metric, bx = performance[name], x0 + 30 + i * 160
        auc, acc = float(metric.get("auc") or 0), float(metric.get("accuracy") or 0)
        draw.rectangle((bx, y0 + chart_h - auc * chart_h, bx + 42, y0 + chart_h), fill="#4263eb")
        draw.rectangle(
            (bx + 48, y0 + chart_h - acc * chart_h, bx + 90, y0 + chart_h), fill="#20a77a"
        )
        draw.text((bx - 12, y0 + chart_h + 12), name.replace("_", "\n"), fill="#283246", font=small)
        draw.text(
            (bx + 5, y0 + chart_h - auc * chart_h - 24), f"{auc:.2f}", fill="#4263eb", font=small
        )
        draw.text(
            (bx + 53, y0 + chart_h - acc * chart_h - 24), f"{acc:.2f}", fill="#20a77a", font=small
        )
    draw.text((x0, y0 + chart_h + 92), "蓝=AUC  绿=accuracy", fill="#5b6577", font=small)
    qx, qy, qw, qh = 880, 150, 590, 280
    draw.text((qx, qy - 40), "正确性重叠（primary AI）", fill="#172033", font=label)
    cells = (
        ("both_correct", "同时正确", "#2f9e44"),
        ("human_only_correct", "仅人正确", "#4dabf7"),
        ("ai_only_correct", "仅AI正确", "#f08c46"),
        ("both_wrong", "同时错误", "#e03131"),
    )
    for idx, (key, text, color) in enumerate(cells):
        cx, cy = qx + (idx % 2) * (qw // 2), qy + (idx // 2) * (qh // 2)
        draw.rectangle((cx, cy, cx + qw // 2 - 8, cy + qh // 2 - 8), fill=color)
        draw.text((cx + 22, cy + 25), text, fill="white", font=label)
        draw.text((cx + 22, cy + 86), str(overlap[key]), fill="white", font=_font(42))
    sx, sy, sw, sh = 70, 600, 690, 300
    draw.text((sx, sy - 42), "人类平均分数 vs AI 概率", fill="#172033", font=label)
    draw.rectangle((sx, sy, sx + sw, sy + sh), outline="#aab2c0", width=2)
    for i in range(11):
        xx, yy = sx + i * sw // 10, sy + sh - i * sh // 10
        draw.line((xx, sy, xx, sy + sh), fill="#eef1f5")
        draw.line((sx, yy, sx + sw, yy), fill="#eef1f5")
    colors = {
        "both_correct": "#2f9e44",
        "human_only_correct": "#4dabf7",
        "ai_only_correct": "#f08c46",
        "both_wrong": "#e03131",
    }
    for case in cases:
        px = sx + int(max(0, min(1, case.human_score)) * sw)
        py = sy + sh - int(max(0, min(1, case.ai_score)) * sh)
        draw.ellipse(
            (px - 3, py - 3, px + 3, py + 3),
            fill=colors[_category(case.truth, case.human_score, case.ai_score)],
        )
    draw.line((sx, sy + sh, sx + sw, sy), fill="#657084", width=2)
    draw.line((sx + sw // 2, sy, sx + sw // 2, sy + sh), fill="#657084", width=2)
    draw.line((sx, sy + sh // 2, sx + sw, sy + sh // 2), fill="#657084", width=2)
    draw.text((sx + 250, sy + sh + 14), "human mean score", fill="#5b6577", font=small)
    draw.text((sx - 2, sy - 28), "AI", fill="#5b6577", font=small)
    tx, ty = 880, 560
    draw.text((tx, ty - 42), "Top 分歧病例（按 |human−AI|）", fill="#172033", font=label)
    draw.text(
        (tx, ty),
        "qid     center       human     AI       truth   category",
        fill="#5b6577",
        font=small,
    )
    for idx, case in enumerate(top_cases[:12]):
        line = f"{str(case['question_id']):<7} {str(case['center'])[:8]:<10} {float(case['human_score']):.3f}   {float(case['ai_score']):.3f}   {case['truth']}       {str(case['category'])[:12]}"  # noqa: E501
        draw.text((tx, ty + 28 + idx * 27), line, fill="#283246", font=small)
    return image


def _top_disagreements(cases: Sequence[PairedCase]) -> list[dict[str, JsonValue]]:
    ordered = sorted(cases, key=lambda case: abs(case.human_score - case.ai_score), reverse=True)[
        :25
    ]
    return [
        {
            "question_id": c.question_id,
            "center": c.center,
            "file_path": c.file_path,
            "truth": c.truth,
            "human_score": c.human_score,
            "ai_score": c.ai_score,
            "absolute_difference": abs(c.human_score - c.ai_score),
            "human_pred": int(c.human_score >= 0.5),
            "ai_pred": int(c.ai_score >= 0.5),
            "category": _category(c.truth, c.human_score, c.ai_score),
        }
        for c in ordered
    ]  # noqa: E501


def run_analysis() -> dict[str, JsonValue]:
    human_headers, human_rows = _read_csv(ANSWERS)
    humans, ai_records = aggregate_human_rows(human_rows), _load_ai_records()
    ai_map, availability = ai_records
    primary = (
        "ai_bal_p1"
        if any("ai_bal_p1" in record.scores for record in ai_map.values())
        else "ai_m61_p1"
    )
    cases = [
        PairedCase(
            qid,
            humans[qid].truth,
            humans[qid].mean_score,
            record.scores[primary],
            humans[qid].center,
            humans[qid].file_path,
        )
        for qid, record in ai_map.items()
        if qid in humans and primary in record.scores
    ]  # noqa: E501
    truths, human_scores, ai_scores = (
        [c.truth for c in cases],
        [c.human_score for c in cases],
        [c.ai_score for c in cases],
    )
    overlap = correctness_overlap(
        (c.truth, int(c.human_score >= 0.5), int(c.ai_score >= 0.5)) for c in cases
    )
    performance: dict[str, dict[str, JsonValue]] = {}
    unavailable: dict[str, JsonValue] = {}
    if cases:
        performance["human_mean"] = _metrics(
            "human_mean",
            truths,
            human_scores,
            "answers_export.csv; mean doctor_malignancy_score per question_id",
        )  # noqa: E501
        primary_name = "ai_bal_gbm45" if primary == "ai_bal_p1" else "ai_model61"
        performance[primary_name] = _metrics(
            primary_name, truths, ai_scores, str(FALLBACK_AI.relative_to(ROOT))
        )
        performance["ensemble_mean"] = _metrics(
            "ensemble_mean",
            truths,
            [(h + a) / 2 for h, a in zip(human_scores, ai_scores, strict=True)],
            "mean(human_mean_score, ai_probability)",
        )  # noqa: E501
    else:
        unavailable["human_ai_comparison"] = (
            "没有同时存在医生病例级分数和可靠 AI 预测分数的 question_id。"
        )
    secondary = "ai_m61_p1"
    secondary_cases = [
        humans[qid]
        for qid in humans
        if qid in ai_map and secondary in ai_map[qid].scores and secondary != primary
    ]
    if secondary_cases:
        performance["ai_model61"] = _metrics(
            "ai_model61",
            [c.truth for c in secondary_cases],
            [ai_map[c.question_id].scores[secondary] for c in secondary_cases],
            str(FALLBACK_AI.relative_to(ROOT)),
        )  # noqa: E501
    else:
        unavailable["ai_model61"] = "回退 AI 文件中没有可解析的 ai_m61_p1，无法计算。"
    if not availability["base_prediction_columns"]:
        unavailable["ai_score_from_ai_2000_matched_scores"] = (
            "ai_2000_matched_scores.csv 仅含 a1–e13 特征列，没有可直接与医生分数比较的预测概率。"
        )
    top_cases = _top_disagreements(cases)
    figure = _draw_figure(performance, overlap, cases, top_cases)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    figure.save(FIG_PNG, format="PNG")
    figure.save(FIG_PDF, format="PDF", resolution=150.0)
    encoded = base64.b64encode(FIG_PNG.read_bytes()).decode("ascii")
    FIG_SVG.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1000" viewBox="0 0 1600 1000"><image width="1600" height="1000" href="data:image/png;base64,{encoded}"/></svg>',
        encoding="utf-8",
    )  # noqa: E501
    return {
        "status": "available" if cases else "unavailable",
        "inputs": {"answers_headers": human_headers, "ai_availability": availability},
        "matched_sample_size": len(cases),
        "human_case_count": len(humans),
        "performance_comparison": performance,
        "correctness_overlap": overlap,
        "disagreement_scatter": {"x": "human_mean_score", "y": primary, "n": len(cases)},
        "disagreement_cases": top_cases,
        "unavailable": unavailable,
        "notes": [
            "human-only 使用每个 question_id 内可用医生 doctor_malignancy_score 的均值；AI primary 优先使用 ai_bal_p1。",
            "正确性四象限使用阈值 0.5；基础 AI 特征表与回退预测表的来源和限制已单独记录。",
        ],
    }  # noqa: E501


def main() -> int:
    payload = run_analysis()
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "matched_sample_size": payload["matched_sample_size"],
                "unavailable": payload["unavailable"],
            },
            ensure_ascii=False,
        )
    )
    print(f"[ok] {FIG_PNG}\n[ok] {FIG_PDF}\n[ok] {FIG_SVG}\n[ok] {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
