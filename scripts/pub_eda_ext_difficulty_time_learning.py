# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy", "openpyxl"]
# ///
"""Extended EDA: case difficulty (A), answer time, learning curve by batch."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from openpyxl import Workbook

from app.services.answer_dedupe import dedupe_latest_per_question
from app.services.attempt_metrics import AucPoint, calculate_auc
from app.services.fna import (
    ANSWER_CERTAIN_BENIGN,
    ANSWER_CERTAIN_MALIGNANT,
    is_answer_correct,
    is_uncertain_answer,
)
from app.services.reader_identity import canonicalize_username
from app.services.stratification import classify_years_binary
from scripts.pub_plot_figures import (
    GROUP_COLORS,
    LABEL_EN,
    PALETTE,
    save_pub,
    setup_nature_style,
)

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / ".tmp" / "answers_export.csv"
THYROPADA_SCORES_PATH = ROOT / ".tmp" / "stack_four_ai_scores.csv"
OUT_DIR = ROOT / "output" / "pub" / "eda_ext"
MIN_N = 50
TIME_LO, TIME_HI = 1, 600
YEARS_ORDER = ["初级(<10年)", "高级(≥10年)"]
DIFF_ORDER = ["易", "中", "难"]
DIFF_EN = {"易": "Easy", "中": "Mid", "难": "Hard"}
YEARS_ZH = {
    "初级(<10年)": "初级（<10年）",
    "高级(≥10年)": "高级（≥10年）",
}
THYROPADA_LABEL = "ThyroPADA"
THYROPADA_LABEL_ZH = "ThyroPADA"
AI_ACCURACY_THRESHOLD = 0.5


@dataclass(slots=True)
class Row:
    username: str
    question_id: int
    batch_index: int
    truth: int
    score: float
    answer: str
    is_correct: bool
    time_spent: int
    years_bin: str
    attempt_id: int = 0


def _field_limit() -> None:
    csv.field_size_limit(10_000_000)


def load_rows(path: Path = CSV_PATH, *, min_n: int = MIN_N) -> list[Row]:
    if not path.exists():
        raise SystemExit(f"缺少 {path}，先拉取生产 answers.csv")
    _field_limit()
    raw: list[Row] = []
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            answer = (r.get("answer_text") or "").strip()
            if not answer:
                continue
            tb = r.get("truth_binary")
            score_s = r.get("doctor_malignancy_score")
            if tb not in ("0", "1") or not score_s:
                continue
            years_raw = r.get("license_years")
            years = int(years_raw) if str(years_raw).strip().isdigit() else None
            years_bin = classify_years_binary(years)
            if years_bin == "未知":
                continue
            qid = int(r["question_id"])
            score = float(score_s)
            gt = ANSWER_CERTAIN_BENIGN if tb == "0" else ANSWER_CERTAIN_MALIGNANT
            correct_flag = str(r.get("is_correct") or "").strip()
            if correct_flag in ("0", "1"):
                is_correct = correct_flag == "1"
            else:
                is_correct = is_answer_correct(answer, gt)
            try:
                t = int(float(r.get("time_spent_seconds") or 0))
            except ValueError:
                t = 0
            try:
                attempt_id = int(r.get("attempt_id") or 0)
            except ValueError:
                attempt_id = 0
            username = canonicalize_username(r["username"])
            raw.append(
                Row(
                    username=username,
                    question_id=qid,
                    batch_index=int(r.get("batch_index") or 0),
                    truth=int(tb),
                    score=score,
                    answer=answer,
                    is_correct=is_correct,
                    time_spent=t,
                    years_bin=years_bin,
                    attempt_id=attempt_id,
                )
            )
    # 2100（重复批次）→ 按题去重，每人最多 2000 道唯一题
    before = len(raw)
    raw = dedupe_latest_per_question(
        raw,
        username_of=lambda r: r.username,
        question_id_of=lambda r: r.question_id,
        attempt_id_of=lambda r: r.attempt_id,
    )
    if len(raw) < before:
        print(f"[dedupe] eda_ext rows {before} -> {len(raw)} (latest per user×question)")

    counts: dict[str, int] = defaultdict(int)
    for row in raw:
        counts[row.username] += 1
    qualified = {u for u, n in counts.items() if n >= min_n}
    return [x for x in raw if x.username in qualified]


def _auc(rows: list[Row]) -> float | None:
    pts = [AucPoint(truth_binary=r.truth, malignancy_score=r.score) for r in rows]
    return calculate_auc(pts)


def _accuracy(rows: list[Row]) -> float | None:
    if not rows:
        return None
    return sum(1 for r in rows if r.is_correct) / len(rows)


def _uncertain_rate(rows: list[Row]) -> float:
    if not rows:
        return 0.0
    return sum(1 for r in rows if is_uncertain_answer(r.answer)) / len(rows)


def _overcall(rows: list[Row]) -> float | None:
    ben = [r for r in rows if r.truth == 0]
    if not ben:
        return None
    return sum(1 for r in ben if r.score >= 0.7) / len(ben)


def _undercall(rows: list[Row]) -> float | None:
    mal = [r for r in rows if r.truth == 1]
    if not mal:
        return None
    return sum(1 for r in mal if r.score <= 0.3) / len(mal)


def _median(xs: list[float]) -> float | None:
    return float(statistics.median(xs)) if xs else None


def assign_difficulty(rows: list[Row]) -> tuple[dict[int, str], dict[int, float]]:
    """Per-question accuracy among qualified answers → terciles Easy/Mid/Hard."""
    by_q: dict[int, list[bool]] = defaultdict(list)
    for r in rows:
        by_q[r.question_id].append(r.is_correct)
    acc = {qid: sum(v) / len(v) for qid, v in by_q.items() if v}
    # Higher accuracy = easier. Equal-frequency terciles.
    items = sorted(acc.items(), key=lambda x: x[1])
    n = len(items)
    out: dict[int, str] = {}
    if n < 3:
        out = {qid: "中" for qid in acc}
        return out, acc
    t1 = n // 3
    t2 = (2 * n) // 3
    for i, (qid, _) in enumerate(items):
        if i < t1:
            out[qid] = "难"
        elif i < t2:
            out[qid] = "中"
        else:
            out[qid] = "易"
    return out, acc


def difficulty_table(rows: list[Row], q_diff: dict[int, str], q_acc: dict[int, float]) -> dict:
    by_cell: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for r in rows:
        d = q_diff.get(r.question_id)
        if d:
            by_cell[(r.years_bin, d)].append(r)

    cells = []
    for years in YEARS_ORDER:
        for diff in DIFF_ORDER:
            rs = by_cell.get((years, diff), [])
            cells.append(
                {
                    "years": years,
                    "difficulty": diff,
                    "n_answers": len(rs),
                    "n_physicians": len({r.username for r in rs}),
                    "n_questions": len({r.question_id for r in rs}),
                    "accuracy": _accuracy(rs),
                    "auc": _auc(rs),
                    "uncertain": _uncertain_rate(rs),
                    "overcall": _overcall(rs),
                    "undercall": _undercall(rs),
                }
            )

    band_stats = []
    for diff in DIFF_ORDER:
        qids = [qid for qid, d in q_diff.items() if d == diff]
        accs = [q_acc[q] for q in qids]
        band_stats.append(
            {
                "difficulty": diff,
                "n_questions": len(qids),
                "acc_min": min(accs) if accs else None,
                "acc_max": max(accs) if accs else None,
                "acc_median": _median(accs),
            }
        )
    return {"cells": cells, "bands": band_stats}


def load_thyropada_scored_cases(
    path: Path = THYROPADA_SCORES_PATH,
) -> list[tuple[int, int, float]]:
    """Load Web-2000 (question_id, truth, ai_bal_p1)."""
    if not path.exists():
        return []
    out: list[tuple[int, int, float]] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            try:
                qid = int(float(row["question_id"]))
                truth = int(float(row["truth"]))
                score = float(row["ai_bal_p1"])
            except (KeyError, TypeError, ValueError):
                continue
            out.append((qid, truth, score))
    return out


def thyropada_difficulty_cells(
    q_diff: dict[int, str],
    cases: list[tuple[int, int, float]] | None = None,
    *,
    threshold: float = AI_ACCURACY_THRESHOLD,
) -> list[dict]:
    """ThyroPADA AUC/accuracy on the same question-difficulty bands as physicians."""
    cases = cases if cases is not None else load_thyropada_scored_cases()
    by_diff: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for qid, truth, score in cases:
        band = q_diff.get(qid)
        if band is None:
            continue
        by_diff[band].append((truth, score))

    cells: list[dict] = []
    for diff in DIFF_ORDER:
        pts = by_diff.get(diff, [])
        if not pts:
            cells.append(
                {
                    "difficulty": diff,
                    "n": 0,
                    "n_questions": 0,
                    "auc": None,
                    "accuracy": None,
                }
            )
            continue
        auc_pts = [AucPoint(truth_binary=t, malignancy_score=s) for t, s in pts]
        correct = sum(1 for t, s in pts if int(s >= threshold) == t)
        cells.append(
            {
                "difficulty": diff,
                "n": len(pts),
                "n_questions": len(pts),
                "auc": calculate_auc(auc_pts),
                "accuracy": correct / len(pts),
            }
        )
    return cells


def thyropada_overall_refs(
    cases: list[tuple[int, int, float]] | None = None,
    *,
    threshold: float = AI_ACCURACY_THRESHOLD,
) -> dict[str, float | None]:
    """Pooled ThyroPADA accuracy/AUC (for adjusted-curve fixed references)."""
    cases = cases if cases is not None else load_thyropada_scored_cases()
    if not cases:
        return {"accuracy": None, "auc": None, "n": 0}
    pts = [AucPoint(truth_binary=t, malignancy_score=s) for _, t, s in cases]
    correct = sum(1 for _, t, s in cases if int(s >= threshold) == t)
    return {
        "accuracy": correct / len(cases),
        "auc": calculate_auc(pts),
        "n": len(cases),
    }


def thyropada_learning_by_batch(
    rows: list[Row],
    cases: list[tuple[int, int, float]] | None = None,
    *,
    threshold: float = AI_ACCURACY_THRESHOLD,
) -> list[dict]:
    """Raw per-batch ThyroPADA AUC/accuracy on question_ids appearing in each batch.

    Uses the same unadjusted case mix as the physician learning curve (not composition
    corrected). One series for all physicians — AI does not split by experience.
    """
    cases = cases if cases is not None else load_thyropada_scored_cases()
    score_by_qid = {qid: (truth, score) for qid, truth, score in cases}
    by_batch: dict[int, set[int]] = defaultdict(set)
    for r in rows:
        by_batch[r.batch_index].add(r.question_id)

    series: list[dict] = []
    for batch_index in sorted(by_batch):
        pts: list[tuple[int, float]] = []
        for qid in by_batch[batch_index]:
            pair = score_by_qid.get(qid)
            if pair is not None:
                pts.append(pair)
        if not pts:
            continue
        auc_pts = [AucPoint(truth_binary=t, malignancy_score=s) for t, s in pts]
        correct = sum(1 for t, s in pts if int(s >= threshold) == t)
        series.append(
            {
                "batch": batch_index + 1,
                "batch_index": batch_index,
                "n": len(pts),
                "n_questions": len(pts),
                "accuracy": correct / len(pts),
                "auc": calculate_auc(auc_pts),
            }
        )
    return series


def time_analysis(rows: list[Row]) -> dict:
    valid = [r for r in rows if TIME_LO <= r.time_spent <= TIME_HI]
    by_years: dict[str, list[Row]] = defaultdict(list)
    for r in valid:
        by_years[r.years_bin].append(r)

    group_rows = []
    for years in YEARS_ORDER:
        rs = by_years.get(years, [])
        times = [r.time_spent for r in rs]
        times.sort()
        group_rows.append(
            {
                "years": years,
                "n": len(rs),
                "median_s": _median(times),
                "p25": times[int(0.25 * (len(times) - 1))] if times else None,
                "p75": times[int(0.75 * (len(times) - 1))] if times else None,
                "mean_s": float(np.mean(times)) if times else None,
                "accuracy": _accuracy(rs),
                "uncertain": _uncertain_rate(rs),
            }
        )

    # Outcome-conditioned time
    outcome_rows = []
    for years in YEARS_ORDER:
        rs = by_years.get(years, [])
        buckets = {
            "correct": [r.time_spent for r in rs if r.is_correct],
            "incorrect": [r.time_spent for r in rs if not r.is_correct],
            "uncertain": [r.time_spent for r in rs if is_uncertain_answer(r.answer)],
            "certain": [r.time_spent for r in rs if not is_uncertain_answer(r.answer)],
        }
        outcome_rows.append(
            {
                "years": years,
                **{f"median_{k}": _median(v) for k, v in buckets.items()},
                **{f"n_{k}": len(v) for k, v in buckets.items()},
            }
        )

    # Time terciles within physician pool → accuracy / uncertain
    times_all = sorted(r.time_spent for r in valid)
    if len(times_all) >= 3:
        t1 = times_all[len(times_all) // 3]
        t2 = times_all[(2 * len(times_all)) // 3]
    else:
        t1 = t2 = 0

    def time_band(t: int) -> str:
        if t <= t1:
            return "快"
        if t <= t2:
            return "中"
        return "慢"

    tercile_rows = []
    for years in YEARS_ORDER:
        by_band: dict[str, list[Row]] = defaultdict(list)
        for r in by_years.get(years, []):
            by_band[time_band(r.time_spent)].append(r)
        for band in ("快", "中", "慢"):
            rs = by_band.get(band, [])
            tercile_rows.append(
                {
                    "years": years,
                    "speed": band,
                    "n": len(rs),
                    "accuracy": _accuracy(rs),
                    "uncertain": _uncertain_rate(rs),
                    "auc": _auc(rs),
                }
            )

    hist = defaultdict(int)
    for r in valid:
        t = r.time_spent
        if t <= 2:
            hist["1-2"] += 1
        elif t <= 5:
            hist["3-5"] += 1
        elif t <= 10:
            hist["6-10"] += 1
        elif t <= 20:
            hist["11-20"] += 1
        elif t <= 60:
            hist["21-60"] += 1
        else:
            hist["61-600"] += 1

    return {
        "window": [TIME_LO, TIME_HI],
        "n_valid": len(valid),
        "n_excluded": len(rows) - len(valid),
        "tercile_cuts_s": [t1, t2],
        "groups": group_rows,
        "by_outcome": outcome_rows,
        "by_speed": tercile_rows,
        "hist": dict(hist),
    }


def learning_curve(rows: list[Row]) -> dict:
    by_yb: dict[tuple[str, int], list[Row]] = defaultdict(list)
    for r in rows:
        by_yb[(r.years_bin, r.batch_index)].append(r)

    max_batch = max((r.batch_index for r in rows), default=0)
    series = []
    for years in YEARS_ORDER:
        for b in range(max_batch + 1):
            rs = by_yb.get((years, b), [])
            if not rs:
                continue
            series.append(
                {
                    "years": years,
                    "batch": b + 1,  # 1-based display
                    "batch_index": b,
                    "n_answers": len(rs),
                    "n_physicians": len({r.username for r in rs}),
                    "accuracy": _accuracy(rs),
                    "auc": _auc(rs),
                    "uncertain": _uncertain_rate(rs),
                }
            )

    # Early vs late: first 5 batches vs last 5 among completed continuum
    early_late = []
    for years in YEARS_ORDER:
        early = [r for r in rows if r.years_bin == years and r.batch_index < 5]
        late = [r for r in rows if r.years_bin == years and r.batch_index >= max(0, max_batch - 4)]
        early_late.append(
            {
                "years": years,
                "early_batches": "1-5",
                "late_batches": f"{max(1, max_batch - 3)}-{max_batch + 1}",
                "early_n": len(early),
                "late_n": len(late),
                "early_acc": _accuracy(early),
                "late_acc": _accuracy(late),
                "early_auc": _auc(early),
                "late_auc": _auc(late),
                "early_uncertain": _uncertain_rate(early),
                "late_uncertain": _uncertain_rate(late),
            }
        )
    return {
        "series": series,
        "early_late": early_late,
        "max_batch_index": max_batch,
        "adjusted_series": adjusted_learning_series(rows),
    }


def _case_error_rate_by_question(rows: list[Row]) -> dict[int, float]:
    by_q: dict[int, list[bool]] = defaultdict(list)
    for r in rows:
        by_q[r.question_id].append(r.is_correct)
    return {qid: 1.0 - (sum(vals) / len(vals)) for qid, vals in by_q.items()}


def _fit_accuracy_lpm(
    rows: list[Row],
    doctors: list[str],
    case_err: dict[int, float],
) -> tuple[np.ndarray, float]:
    if not rows:
        return np.zeros(3), 0.0
    x = np.asarray(
        [
            [
                1.0,
                float(r.batch_index),
                case_err.get(r.question_id, 0.0),
                *[float(r.username == d) for d in doctors[1:]],
            ]
            for r in rows
        ],
        dtype=float,
    )
    y = np.asarray([float(r.is_correct) for r in rows], dtype=float)
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    med = float(np.median([case_err.get(r.question_id, 0.0) for r in rows]))
    return beta, med


def _predict_lpm(
    beta: np.ndarray,
    *,
    batch: float,
    difficulty: float,
    doctor_index: int,
    n_doctors: int,
) -> float:
    vector = [
        1.0,
        batch,
        difficulty,
        *[float(i == doctor_index) for i in range(1, n_doctors)],
    ]
    return float(np.clip(np.asarray(vector) @ beta, 0.0, 1.0))


def _standardized_auc(
    rows: list[Row],
    q_diff: dict[int, str],
    band_weights: dict[str, float],
) -> float | None:
    """Difficulty-band standardized AUC (direct standardization)."""
    parts: list[tuple[float, float]] = []
    for band in DIFF_ORDER:
        w = band_weights.get(band, 0.0)
        if w <= 0:
            continue
        band_rows = [r for r in rows if q_diff.get(r.question_id) == band]
        auc = _auc(band_rows)
        if auc is None:
            continue
        parts.append((w, float(auc)))
    if not parts:
        return None
    return float(sum(w * a for w, a in parts) / sum(w for w, _ in parts))


def adjusted_learning_series(rows: list[Row]) -> list[dict]:
    """Case-mix-adjusted learning: LPM accuracy + difficulty-standardized AUC."""
    if not rows:
        return []
    case_err = _case_error_rate_by_question(rows)
    q_diff, _ = assign_difficulty(rows)
    band_counts = defaultdict(int)
    for _qid, band in q_diff.items():
        band_counts[band] += 1
    total_q = sum(band_counts.values()) or 1
    band_weights = {b: band_counts.get(b, 0) / total_q for b in DIFF_ORDER}

    out: list[dict] = []
    max_batch = max(r.batch_index for r in rows)
    for years in YEARS_ORDER:
        subset = [r for r in rows if r.years_bin == years]
        if not subset:
            continue
        doctors = sorted({r.username for r in subset})
        beta, med_diff = _fit_accuracy_lpm(subset, doctors, case_err)
        for b in range(max_batch + 1):
            batch_rows = [r for r in subset if r.batch_index == b]
            if not batch_rows:
                continue
            adj_acc = float(
                np.mean(
                    [
                        _predict_lpm(
                            beta,
                            batch=float(b),
                            difficulty=med_diff,
                            doctor_index=doctors.index(d),
                            n_doctors=len(doctors),
                        )
                        for d in doctors
                    ]
                )
            )
            adj_auc = _standardized_auc(batch_rows, q_diff, band_weights)
            out.append(
                {
                    "years": years,
                    "batch": b + 1,
                    "batch_index": b,
                    "n_answers": len(batch_rows),
                    "n_physicians": len({r.username for r in batch_rows}),
                    "adjusted_accuracy": adj_acc,
                    "adjusted_auc": adj_auc,
                }
            )
    return out


def _label_bars(ax, bars, *, fmt: str = "{:.2f}", fontsize: float = 5, dy: float = 0.02) -> None:
    ylim = ax.get_ylim()
    span = ylim[1] - ylim[0]
    pad = span * dy
    for bar in bars:
        h = bar.get_height()
        if h != h:  # NaN
            continue
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + pad,
            fmt.format(h),
            ha="center",
            va="bottom",
            fontsize=fontsize,
            color=PALETTE["ink"],
            clip_on=False,
            zorder=6,
        )


def plot_difficulty(diff: dict, stem: Path, *, chinese: bool = False) -> None:
    setup_nature_style()
    if chinese:
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    cells = diff["cells"]
    thy_cells = diff.get("thyropada") or []
    has_ai = bool(thy_cells) and any(c.get("auc") is not None for c in thy_cells)
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.55), constrained_layout=True)
    metrics = [
        ("auc", "曲线下面积（AUC）" if chinese else "AUC", (0.35, 1.08), "{:.2f}"),
        ("accuracy", "准确率" if chinese else "Accuracy", (0.25, 1.08), "{:.2f}"),
        ("uncertain", "不确定率" if chinese else "Uncertainty rate", (0.0, 0.40), "{:.2f}"),
    ]
    x = np.arange(len(DIFF_ORDER))
    n_series = 3 if has_ai else 2
    width = 0.22 if has_ai else 0.35
    offsets = [-(n_series - 1) / 2 + i for i in range(n_series)]
    for ax, (key, ylabel, ylim, fmt) in zip(axes, metrics, strict=True):
        for i, years in enumerate(YEARS_ORDER):
            vals = []
            for d in DIFF_ORDER:
                cell = next(c for c in cells if c["years"] == years and c["difficulty"] == d)
                v = cell[key]
                vals.append(float(v) if v is not None else float("nan"))
            bars = ax.bar(
                x + offsets[i] * width,
                vals,
                width=width,
                color=GROUP_COLORS[years],
                edgecolor=PALETTE["ink"],
                linewidth=0.4,
                label=YEARS_ZH[years] if chinese else LABEL_EN[years],
            )
            _label_bars(ax, bars, fmt=fmt, fontsize=4.2 if has_ai else 4.5)
        # ThyroPADA on AUC/accuracy only — no native uncertain-answer rate.
        if has_ai and key != "uncertain":
            vals = []
            for d in DIFF_ORDER:
                cell = next((c for c in thy_cells if c["difficulty"] == d), None)
                v = cell.get(key) if cell else None
                vals.append(float(v) if v is not None else float("nan"))
            bars = ax.bar(
                x + offsets[2] * width,
                vals,
                width=width,
                color=GROUP_COLORS["ThyroPADA"],
                edgecolor=PALETTE["ink"],
                linewidth=0.4,
                label=THYROPADA_LABEL_ZH if chinese else THYROPADA_LABEL,
            )
            _label_bars(ax, bars, fmt=fmt, fontsize=4.2)
        ax.set_xticks(x)
        ax.set_xticklabels(DIFF_ORDER if chinese else [DIFF_EN[d] for d in DIFF_ORDER])
        ax.set_ylabel(ylabel)
        ax.set_ylim(*ylim)
        ax.yaxis.grid(True, color=PALETTE["grid"], linewidth=0.4)
        ax.set_axisbelow(True)
    legend_handles, legend_labels = axes[0].get_legend_handles_labels()
    fig.legend(
        legend_handles,
        legend_labels,
        loc="outside lower center",
        ncols=3 if has_ai else 2,
        frameon=False,
    )
    title = (
        "不同病例难度与经验分层的诊断表现"
        if chinese
        else "Diagnostic performance by case difficulty and experience"
    )
    if has_ai:
        title += (
            "（ThyroPADA：同源难度 Web-2000）"
            if chinese
            else "  ·  ThyroPADA on shared difficulty (Web-2000)"
        )
    fig.suptitle(title, fontsize=8, y=1.02)
    save_pub(fig, stem)
    plt.close(fig)


def plot_time(time_res: dict, stem: Path) -> None:
    setup_nature_style()
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.55), constrained_layout=True)

    # A: median time by group
    ax = axes[0]
    groups = time_res["groups"]
    labels = [LABEL_EN[g["years"]] for g in groups]
    meds = [g["median_s"] or 0 for g in groups]
    colors = [GROUP_COLORS[g["years"]] for g in groups]
    bars = ax.bar(labels, meds, color=colors, edgecolor=PALETTE["ink"], linewidth=0.4)
    for i, g in enumerate(groups):
        if g["p25"] is not None and g["p75"] is not None:
            ax.plot([i, i], [g["p25"], g["p75"]], color=PALETTE["ink"], lw=0.8)
    _label_bars(ax, bars, fmt="{:.0f}", fontsize=6, dy=0.04)
    ax.set_ylabel("Time (s)")
    ax.set_title("Median time (IQR)", fontsize=7)
    ax.set_ylim(0, max(meds) * 1.45 + 1)
    ax.yaxis.grid(True, color=PALETTE["grid"], linewidth=0.4)
    ax.set_axisbelow(True)

    # B: outcome-conditioned
    ax = axes[1]
    outcomes = time_res["by_outcome"]
    cats = ["correct", "incorrect", "uncertain"]
    x = np.arange(len(cats))
    width = 0.35
    for i, years in enumerate(YEARS_ORDER):
        row = next(o for o in outcomes if o["years"] == years)
        vals = [row[f"median_{c}"] or 0 for c in cats]
        bars = ax.bar(
            x + (i - 0.5) * width,
            vals,
            width=width,
            color=GROUP_COLORS[years],
            edgecolor=PALETTE["ink"],
            linewidth=0.4,
            label=LABEL_EN[years],
        )
        _label_bars(ax, bars, fmt="{:.0f}", fontsize=5)
    ax.set_xticks(x)
    ax.set_xticklabels(["Correct", "Incorrect", "Uncertain"])
    ax.set_ylabel("Median time (s)")
    ax.set_title("Time by outcome", fontsize=7)
    ax.legend(frameon=False, loc="upper right")
    ax.set_ylim(0, 9)
    ax.yaxis.grid(True, color=PALETTE["grid"], linewidth=0.4)
    ax.set_axisbelow(True)

    # C: accuracy by speed tercile
    ax = axes[2]
    speed_order = ["快", "中", "慢"]
    speed_en = {"快": "Fast", "中": "Mid", "慢": "Slow"}
    x = np.arange(len(speed_order))
    for i, years in enumerate(YEARS_ORDER):
        vals = []
        for s in speed_order:
            cell = next(c for c in time_res["by_speed"] if c["years"] == years and c["speed"] == s)
            vals.append((cell["accuracy"] or 0) * 100)
        bars = ax.bar(
            x + (i - 0.5) * width,
            vals,
            width=width,
            color=GROUP_COLORS[years],
            edgecolor=PALETTE["ink"],
            linewidth=0.4,
            label=LABEL_EN[years],
        )
        _label_bars(ax, bars, fmt="{:.0f}", fontsize=4.5)
    ax.set_xticks(x)
    ax.set_xticklabels([speed_en[s] for s in speed_order])
    ax.set_ylabel("Accuracy (%)")
    ax.set_title("Accuracy by speed tercile", fontsize=7)
    ax.set_ylim(40, 95)
    ax.yaxis.grid(True, color=PALETTE["grid"], linewidth=0.4)
    ax.set_axisbelow(True)

    fig.suptitle(
        f"Answer time (window {TIME_LO}–{TIME_HI}s; n={time_res['n_valid']})",
        fontsize=8,
        y=1.02,
    )
    save_pub(fig, stem)
    plt.close(fig)


def plot_learning(
    learn: dict,
    stem: Path,
    *,
    thyropada_series: list[dict] | None = None,
    thyropada_refs: dict[str, float | None] | None = None,
) -> None:
    """Raw + case-mix-adjusted learning curves (Accuracy and AUC)."""
    import matplotlib.gridspec as gridspec

    setup_nature_style()
    fig = plt.figure(figsize=(7.2, 4.7))
    gs = gridspec.GridSpec(
        2,
        4,
        figure=fig,
        height_ratios=[1.0, 1.0],
        hspace=0.42,
        wspace=0.50,
        left=0.08,
        right=0.99,
        top=0.93,
        bottom=0.07,
    )
    raw_axes = [
        fig.add_subplot(gs[0, 0:2]),
        fig.add_subplot(gs[0, 2:4]),
    ]
    adj_axes = [
        fig.add_subplot(gs[1, 0:2]),
        fig.add_subplot(gs[1, 2:4]),
    ]

    series = learn["series"]
    adjusted = learn.get("adjusted_series") or []
    ai_series = thyropada_series if thyropada_series is not None else learn.get("thyropada") or []
    refs = thyropada_refs if thyropada_refs is not None else learn.get("thyropada_refs") or {}

    raw_panels = [
        ("accuracy", "Accuracy (raw)", (0.45, 0.90)),
        ("auc", "AUC (raw)", (0.65, 1.0)),
    ]
    for ax, (key, ylabel, ylim) in zip(raw_axes, raw_panels, strict=True):
        for years in YEARS_ORDER:
            pts = [s for s in series if s["years"] == years and s.get(key) is not None]
            if not pts:
                continue
            ax.plot(
                [p["batch"] for p in pts],
                [float(p[key]) for p in pts],
                color=GROUP_COLORS[years],
                marker="o",
                markersize=2.5,
                linewidth=1.0,
                label=LABEL_EN[years],
            )
        if ai_series:
            ai_pts = [p for p in ai_series if p.get(key) is not None]
            if ai_pts:
                ax.plot(
                    [p["batch"] for p in ai_pts],
                    [float(p[key]) for p in ai_pts],
                    color=GROUP_COLORS["ThyroPADA"],
                    marker="s",
                    markersize=2.5,
                    linewidth=1.15,
                    linestyle=(0, (4, 2)),
                    label=THYROPADA_LABEL,
                    zorder=3,
                )
        ax.set_xlabel("Batch")
        ax.set_ylabel(ylabel)
        ax.set_ylim(*ylim)
        ax.yaxis.grid(True, color=PALETTE["grid"], linewidth=0.4)
        ax.set_axisbelow(True)
        if ax is raw_axes[0]:
            ax.legend(frameon=False, loc="lower right", fontsize=6)

    adj_panels = [
        ("adjusted_accuracy", "Accuracy (adjusted)", (0.45, 0.90), "accuracy"),
        ("adjusted_auc", "AUC (adjusted)", (0.65, 1.0), "auc"),
    ]
    for ax, (key, ylabel, ylim, ref_key) in zip(adj_axes, adj_panels, strict=True):
        for years in YEARS_ORDER:
            pts = [s for s in adjusted if s["years"] == years and s.get(key) is not None]
            if not pts:
                continue
            ax.plot(
                [p["batch"] for p in pts],
                [float(p[key]) for p in pts],
                color=GROUP_COLORS[years],
                marker="o",
                markersize=2.5,
                linewidth=1.0,
                label=LABEL_EN[years],
            )
        ref_val = refs.get(ref_key)
        if isinstance(ref_val, (int, float)):
            ax.axhline(
                float(ref_val),
                color=GROUP_COLORS["ThyroPADA"],
                linestyle=(0, (4, 2)),
                linewidth=1.15,
                label=f"{THYROPADA_LABEL} pooled",
                zorder=3,
            )
        ax.set_xlabel("Batch")
        ax.set_ylabel(ylabel)
        ax.set_ylim(*ylim)
        ax.yaxis.grid(True, color=PALETTE["grid"], linewidth=0.4)
        ax.set_axisbelow(True)
        if ax is adj_axes[0]:
            ax.legend(frameon=False, loc="lower right", fontsize=6)

    fig.suptitle(
        "Learning curve by batch and experience",
        x=0.01,
        ha="left",
        fontweight="bold",
        fontsize=8.5,
        y=0.985,
    )
    save_pub(fig, stem)
    plt.close(fig)


def write_excel(summary: dict, path: Path) -> None:
    wb = Workbook()
    # Overview
    ws = wb.active
    ws.title = "overview"
    ws.append(["key", "value"])
    for k, v in summary["meta"].items():
        ws.append([k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v])

    def dump_sheet(name: str, rows: list[dict]) -> None:
        sh = wb.create_sheet(name)
        if not rows:
            return
        headers = list(rows[0].keys())
        sh.append(headers)
        for row in rows:
            sh.append([row.get(h) for h in headers])

    dump_sheet("difficulty_bands", summary["difficulty"]["bands"])
    dump_sheet("difficulty_cells", summary["difficulty"]["cells"])
    dump_sheet("difficulty_thyropada", summary["difficulty"].get("thyropada") or [])
    dump_sheet("time_groups", summary["time"]["groups"])
    dump_sheet("time_outcome", summary["time"]["by_outcome"])
    dump_sheet("time_speed", summary["time"]["by_speed"])
    dump_sheet("learning_series", summary["learning"]["series"])
    dump_sheet("learning_adjusted", summary["learning"].get("adjusted_series") or [])
    dump_sheet("learning_early_late", summary["learning"]["early_late"])
    dump_sheet("learning_thyropada", summary["learning"].get("thyropada") or [])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def build_summary(rows: list[Row]) -> dict:
    q_diff, q_acc = assign_difficulty(rows)
    diff = difficulty_table(rows, q_diff, q_acc)
    ai_cases = load_thyropada_scored_cases()
    diff["thyropada"] = thyropada_difficulty_cells(q_diff, ai_cases)
    thy_refs = thyropada_overall_refs(ai_cases)
    time_res = time_analysis(rows)
    learn = learning_curve(rows)
    learn["thyropada"] = thyropada_learning_by_batch(rows, ai_cases)
    learn["thyropada_refs"] = thy_refs
    learn["adjustment"] = {
        "accuracy": "LPM correct ~ batch + case_error_rate + physician FE; predict at median difficulty",
        "auc": "difficulty-band direct standardization (Easy/Mid/Hard weights from overall cohort)",
        "thyropada_adjusted": "fixed pooled Web-2000 accuracy/AUC reference lines",
    }

    # attach difficulty to for gap amplification summary
    jr_hard = next(c for c in diff["cells"] if c["years"] == YEARS_ORDER[0] and c["difficulty"] == "难")
    sr_hard = next(c for c in diff["cells"] if c["years"] == YEARS_ORDER[1] and c["difficulty"] == "难")
    jr_easy = next(c for c in diff["cells"] if c["years"] == YEARS_ORDER[0] and c["difficulty"] == "易")
    sr_easy = next(c for c in diff["cells"] if c["years"] == YEARS_ORDER[1] and c["difficulty"] == "易")

    def gap(a, b, key):
        va, vb = a.get(key), b.get(key)
        if va is None or vb is None:
            return None
        return float(vb) - float(va)

    matched_n = sum(c.get("n") or 0 for c in diff["thyropada"])
    insights = {
        "auc_gap_hard": gap(jr_hard, sr_hard, "auc"),
        "auc_gap_easy": gap(jr_easy, sr_easy, "auc"),
        "acc_gap_hard": gap(jr_hard, sr_hard, "accuracy"),
        "acc_gap_easy": gap(jr_easy, sr_easy, "accuracy"),
        "hard_amplifies_auc": (
            gap(jr_hard, sr_hard, "auc") is not None
            and gap(jr_easy, sr_easy, "auc") is not None
            and gap(jr_hard, sr_hard, "auc") > gap(jr_easy, sr_easy, "auc")
        ),
        "thyropada_matched_n": matched_n,
        "thyropada_overall_auc": thy_refs.get("auc"),
        "thyropada_overall_accuracy": thy_refs.get("accuracy"),
        "thyropada_learning_batches": len(learn["thyropada"]),
    }

    return {
        "meta": {
            "generated_at": datetime.now(UTC).isoformat(),
            "source_csv": str(CSV_PATH),
            "qualified_physicians": len({r.username for r in rows}),
            "n_answers": len(rows),
            "n_questions": len({r.question_id for r in rows}),
            "min_n": MIN_N,
            "difficulty_rule": "question-level binary accuracy terciles (A)",
            "thyropada_scores": str(THYROPADA_SCORES_PATH),
            "thyropada_accuracy_threshold": AI_ACCURACY_THRESHOLD,
            "learning_thyropada": "raw: per-batch case mix; adjusted Acc: LPM; adjusted AUC: difficulty standardized",
            "time_window_s": [TIME_LO, TIME_HI],
            "years_counts": {
                y: len({r.username for r in rows if r.years_bin == y}) for y in YEARS_ORDER
            },
        },
        "difficulty": diff,
        "thyropada_refs": thy_refs,
        "time": time_res,
        "learning": learn,
        "insights": insights,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extended EDA: difficulty / time / learning")
    parser.add_argument("--csv", type=Path, default=CSV_PATH)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    rows = load_rows(args.csv)
    if not rows:
        raise SystemExit("无合格答题记录")

    summary = build_summary(rows)
    # stamp actual source path
    summary["meta"]["source_csv"] = str(args.csv)
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)

    plot_difficulty(summary["difficulty"], out / "fig_difficulty_years")
    plot_time(summary["time"], out / "fig_time_years")
    plot_learning(
        summary["learning"],
        out / "fig_learning_curve",
        thyropada_series=summary["learning"].get("thyropada"),
        thyropada_refs=summary.get("thyropada_refs"),
    )
    plot_difficulty(summary["difficulty"], out / "fig_difficulty_years_zh", chinese=True)

    json_path = out / "eda_ext_summary.json"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_excel(summary, out / "eda_ext_tables.xlsx")

    print(json.dumps({"meta": summary["meta"], "insights": summary["insights"]}, ensure_ascii=False, indent=2))
    print(f"[ok] figures -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
