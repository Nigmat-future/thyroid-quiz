# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy"]
# ///
"""Pooling 稳健性与校正批次学习效应分析（不使用 pandas）。"""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from typing import Final, TypeAlias

import matplotlib.pyplot as plt
import numpy as np

from app.services.stratification import classify_years_binary

ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_CSV: Final = ROOT / ".tmp" / "answers_export.csv"
THYROPADA_SCORES_PATH: Final = ROOT / ".tmp" / "stack_four_ai_scores.csv"
DEFAULT_OUT: Final = ROOT / "output" / "exploration"
GROUPS: Final = ["初级(<10年)", "高级(≥10年)"]
AI_ACCURACY_THRESHOLD: Final = 0.5
THYROPADA_COLOR: Final = "#D24B40"
JsonValue: TypeAlias = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
JsonDict: TypeAlias = dict[str, JsonValue]


@dataclass(frozen=True, slots=True)
class AnswerRow:
    doctor: str
    group: str
    batch_index: int
    truth: int
    score: float
    correct: bool
    case_error_rate: float
    question_id: int


def _auc(rows: list[AnswerRow]) -> float | None:
    n_pos = sum(r.truth == 1 for r in rows)
    n_neg = sum(r.truth == 0 for r in rows)
    if not n_pos or not n_neg:
        return None
    ranked = sorted((r.score, r.truth) for r in rows)
    positive_rank_sum = 0.0
    rank = 1
    for _, ties in groupby(ranked, key=lambda item: item[0]):
        labels = [label for _, label in ties]
        positive_rank_sum += (
            (rank + rank + len(labels) - 1) / 2 * sum(label == 1 for label in labels)
        )
        rank += len(labels)
    u = positive_rank_sum - n_pos * (n_pos + 1) / 2.0
    return u / (n_pos * n_neg)


def _metrics(rows: list[AnswerRow]) -> JsonDict:
    return {
        "n_answers": len(rows),
        "n_physicians": len({r.doctor for r in rows}),
        "accuracy": sum(r.correct for r in rows) / len(rows) if rows else None,
        "auc": _auc(rows),
    }


def _robustness(rows: list[AnswerRow], reps: int, seed: int) -> JsonDict:
    by_doctor: dict[str, list[AnswerRow]] = {}
    for row in rows:
        by_doctor.setdefault(row.doctor, []).append(row)
    by_doctor = {doctor: _metrics(values) for doctor, values in sorted(by_doctor.items())}
    aucs = [float(v["auc"]) for v in by_doctor.values() if v["auc"] is not None]
    accs = [float(v["accuracy"]) for v in by_doctor.values() if v["accuracy"] is not None]
    lo = hi = None
    if aucs:
        samples = (
            np.random.default_rng(seed)
            .choice(np.asarray(aucs), size=(reps, len(aucs)), replace=True)
            .mean(axis=1)
        )
        lo, hi = (float(np.quantile(samples, p)) for p in (0.025, 0.975))
    loo = [
        {"doctor_id": doctor, **_metrics([r for r in rows if r.doctor != doctor])}
        for doctor in sorted(by_doctor)
    ]
    def q(xs: list[float], p: float) -> float | None:
        return float(np.quantile(xs, p)) if xs else None
    return {
        "micro_pooled": _metrics(rows),
        "doctor_macro": {
            "auc_mean": float(np.mean(aucs)) if aucs else None,
            "accuracy_mean": float(np.mean(accs)) if accs else None,
            "n_physicians": len(by_doctor),
        },
        "doctor_level_spread": {
            "auc_q25": q(aucs, 0.25),
            "auc_median": q(aucs, 0.5),
            "auc_q75": q(aucs, 0.75),
            "accuracy_q25": q(accs, 0.25),
            "accuracy_median": q(accs, 0.5),
            "accuracy_q75": q(accs, 0.75),
            "auc_bootstrap_ci95": [lo, hi],
            "doctor_auc_values": aucs,
        },
        "leave_one_doctor_out": loo,
        "doctor_stats": by_doctor,
    }


def load_rows(path: Path = DEFAULT_CSV) -> list[AnswerRow]:
    csv.field_size_limit(10_000_000)
    latest: dict[tuple[str, int], tuple[int, AnswerRow]] = {}
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        for raw in csv.DictReader(handle):
            truth = raw.get("truth_binary")
            score = raw.get("doctor_malignancy_score")
            doctor = (raw.get("username") or "").strip()
            qid_s = raw.get("question_id")
            if truth not in {"0", "1"} or not score or not doctor or not qid_s:
                continue
            try:
                qid = int(qid_s)
                batch = int(float(raw.get("batch_index") or 0))
                attempt = int(raw.get("attempt_id") or 0)
                years = int(float(raw.get("license_years") or ""))
                score_value = float(score)
            except (TypeError, ValueError):
                continue
            group = classify_years_binary(years)
            if group not in GROUPS:
                continue
            correct = (raw.get("is_correct") or "") == "1"
            row = AnswerRow(doctor, group, batch, int(truth), score_value, correct, 0.0, qid)
            key = (doctor, qid)
            if key not in latest or attempt >= latest[key][0]:
                latest[key] = (attempt, row)
    rows = [value[1] for value in latest.values()]
    by_question: dict[int, list[bool]] = {}
    for row in rows:
        by_question.setdefault(row.question_id, []).append(row.correct)
    difficulty = {qid: 1.0 - sum(values) / len(values) for qid, values in by_question.items()}
    return [replace(row, case_error_rate=difficulty[row.question_id]) for row in rows]


def _fit(rows: list[AnswerRow], doctors: list[str]) -> tuple[np.ndarray, float]:
    if not rows:
        return np.zeros(3), 0.0
    columns = [
        [
            1.0,
            float(r.batch_index),
            r.case_error_rate,
            *[float(r.doctor == doctor) for doctor in doctors[1:]],
        ]
        for r in rows
    ]
    x = np.asarray(columns, dtype=float)
    y = np.asarray([float(r.correct) for r in rows], dtype=float)
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    return beta, float(np.median([r.case_error_rate for r in rows]))


def _predict(
    beta: np.ndarray, batch: float, difficulty: float, doctor_index: int, n_doctors: int
) -> float:
    vector = [
        1.0,
        batch,
        difficulty,
        *[float(index == doctor_index) for index in range(1, n_doctors)],
    ]
    return float(np.clip(np.asarray(vector) @ beta, 0.0, 1.0))


def _curve(rows: list[AnswerRow], adjusted: bool) -> list[JsonDict]:
    by_batch: dict[int, list[AnswerRow]] = {}
    for row in rows:
        by_batch.setdefault(row.batch_index, []).append(row)
    if not adjusted:
        return [
            {"batch": b + 1, "batch_index": b, **_metrics(v)} for b, v in sorted(by_batch.items())
        ]
    doctors = sorted({r.doctor for r in rows})
    beta, difficulty = _fit(rows, doctors)
    return [
        {
            "batch": b + 1,
            "batch_index": b,
            "n_answers": len(values),
            "adjusted_accuracy": float(
                np.mean(
                    [_predict(beta, b, difficulty, doctors.index(d), len(doctors)) for d in doctors]
                )
            ),
        }
        for b, values in sorted(by_batch.items())
    ]


def _change(
    beta: np.ndarray, rows: list[AnswerRow], doctor_index: int, n_doctors: int
) -> float | None:
    batches = sorted({r.batch_index for r in rows})
    if len(batches) < 2:
        return None
    difficulty = float(np.median([r.case_error_rate for r in rows]))
    return _predict(beta, batches[-1], difficulty, doctor_index, n_doctors) - _predict(
        beta, batches[0], difficulty, doctor_index, n_doctors
    )


def _learning_group(rows: list[AnswerRow]) -> JsonDict:
    doctors = sorted({r.doctor for r in rows})
    beta, _ = _fit(rows, doctors)
    physician_changes: dict[str, JsonDict] = {}
    for doctor in doctors:
        own = [r for r in rows if r.doctor == doctor]
        own_beta, _ = _fit(own, [doctor])
        batches_own = sorted({r.batch_index for r in own})
        first = (
            _metrics([r for r in own if r.batch_index == batches_own[0]]).get("accuracy")
            if batches_own
            else None
        )
        last = (
            _metrics([r for r in own if r.batch_index == batches_own[-1]]).get("accuracy")
            if batches_own
            else None
        )
        physician_changes[doctor] = {
            "n_answers": len(own),
            "raw_change": float(last - first)
            if isinstance(first, (int, float)) and isinstance(last, (int, float))
            else None,
            "adjusted_change": _change(own_beta, own, 0, 1),
            "batch_coefficient": float(own_beta[1]) if len(own_beta) > 1 else None,
        }
    batches = sorted({r.batch_index for r in rows})
    difficulty = float(np.median([r.case_error_rate for r in rows]))
    change = (
        None
        if len(batches) < 2
        else float(
            np.mean(
                [
                    _predict(beta, batches[-1], difficulty, i, len(doctors))
                    - _predict(beta, batches[0], difficulty, i, len(doctors))
                    for i in range(len(doctors))
                ]
            )
        )
    )
    return {
        "n_answers": len(rows),
        "n_physicians": len(doctors),
        "raw_curve": _curve(rows, False),
        "adjusted_curve": _curve(rows, True),
        "adjusted_change": change,
        "batch_coefficient": float(beta[1]) if len(beta) > 1 else None,
        "case_error_rate_coefficient": float(beta[2]) if len(beta) > 2 else None,
        "physician_changes": physician_changes,
    }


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


def thyropada_overall_accuracy(
    cases: list[tuple[int, int, float]] | None = None,
    *,
    threshold: float = AI_ACCURACY_THRESHOLD,
) -> float | None:
    cases = cases if cases is not None else load_thyropada_scored_cases()
    if not cases:
        return None
    correct = sum(1 for _, t, s in cases if int(s >= threshold) == t)
    return correct / len(cases)


def thyropada_raw_by_batch(
    rows: list[AnswerRow],
    cases: list[tuple[int, int, float]] | None = None,
    *,
    threshold: float = AI_ACCURACY_THRESHOLD,
) -> list[JsonDict]:
    """Per-batch ThyroPADA accuracy on question_ids present in each raw batch."""
    cases = cases if cases is not None else load_thyropada_scored_cases()
    score_by_qid = {qid: (truth, score) for qid, truth, score in cases}
    by_batch: dict[int, set[int]] = {}
    for row in rows:
        by_batch.setdefault(row.batch_index, set()).add(row.question_id)
    series: list[JsonDict] = []
    for batch_index in sorted(by_batch):
        pts = [score_by_qid[qid] for qid in by_batch[batch_index] if qid in score_by_qid]
        if not pts:
            continue
        correct = sum(1 for t, s in pts if int(s >= threshold) == t)
        series.append(
            {
                "batch": batch_index + 1,
                "batch_index": batch_index,
                "n": len(pts),
                "accuracy": correct / len(pts),
            }
        )
    return series


def build_analysis(rows: list[AnswerRow], *, bootstrap_reps: int = 500, seed: int = 42) -> JsonDict:
    robustness = _robustness(rows, bootstrap_reps, seed)
    by_group = {group: [r for r in rows if r.group == group] for group in GROUPS}
    robustness["by_group"] = {
        group: _robustness(group_rows, bootstrap_reps, seed + index + 1)
        for index, (group, group_rows) in enumerate(by_group.items())
        if group_rows
    }
    ai_cases = load_thyropada_scored_cases()
    learning = {
        "adjustment": {
            "model": "线性概率模型：正确率 ~ 批次 + 病例错误率 + 医生固定效应",
            "controls": ["batch_index", "case_error_rate", "physician_fixed_effect"],
            "case_error_rate_definition": "1 − 去重后该病例的医生平均正确率",
        },
        "groups": {
            group: _learning_group(group_rows)
            for group, group_rows in by_group.items()
            if group_rows
        },
        "thyropada": {
            "raw_by_batch": thyropada_raw_by_batch(rows, ai_cases),
            "pooled_accuracy": thyropada_overall_accuracy(ai_cases),
            "note": (
                "Raw panel: per-batch case mix. Adjusted panel: fixed pooled ThyroPADA "
                "accuracy (model does not learn by batch)."
            ),
        },
    }
    group_counts = {group: len(values) for group, values in by_group.items()}
    return {
        "meta": {
            "generated_at": datetime.now(UTC).isoformat(),
            "n_answers": len(rows),
            "n_physicians": len({r.doctor for r in rows}),
            "group_answer_counts": group_counts,
            "group_physician_counts": {
                group: len({r.doctor for r in values}) for group, values in by_group.items()
            },
            "limitations": [
                (
                    "同一医生的多个回答不是相互独立观测；micro/pooled 仅作描述，"
                    "医生级 macro 与留一医生结果用于稳健性核查。"
                ),
                "医生数是聚类推断的真实样本量，不能用回答数替代；当前数据为已纳入记录的医生与回答数。",
                "病例错误率由本数据估计，校正学习曲线是描述性线性概率模型，不等同于随机化学习试验。",
                (
                    "ThyroPADA：原始曲线按 batch 题集变化；校正曲线用全队列固定准确率水平线，"
                    "不表示 AI 随批次学习。"
                ),
            ],
        },
        "robustness": robustness,
        "learning": learning,
    }


def plot_analysis(result: JsonDict, stem: Path) -> None:
    plt.rcParams.update(
        {
            "font.sans-serif": ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"],
            "axes.unicode_minus": False,
            "font.size": 8,
        }
    )
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), constrained_layout=True)
    colors = {GROUPS[0]: "#6C8EBF", GROUPS[1]: "#C47A2C"}
    by_group = result["robustness"].get("by_group", {})
    labels = [
        "全部",
        *[
            g.replace("(<10年)", " (<10年)").replace("(≥10年)", " (≥10年)")
            for g in GROUPS
            if g in by_group
        ],
    ]
    buckets = [result["robustness"], *[by_group[g] for g in GROUPS if g in by_group]]
    x = np.arange(len(labels))
    width = 0.35
    micro = [float(b["micro_pooled"]["auc"] or np.nan) for b in buckets]
    macro = [float(b["doctor_macro"]["auc_mean"] or np.nan) for b in buckets]
    axes[0, 0].bar(x - width / 2, micro, width, label="Micro / pooled", color="#9FBAD0")
    axes[0, 0].bar(x + width / 2, macro, width, label="Doctor macro", color="#D99A72")
    axes[0, 0].set_xticks(x, labels)
    axes[0, 0].set_ylim(0.4, 1.0)
    axes[0, 0].set_ylabel("AUC")
    axes[0, 0].set_title("A  pooling 稳健性：micro vs macro")
    axes[0, 0].legend(frameon=False, fontsize=7)
    loo = result["robustness"]["leave_one_doctor_out"]
    vals = [float(item["auc"] or np.nan) for item in loo]
    axes[0, 1].plot(vals, np.arange(len(vals)), "o", color="#6C8EBF", ms=4)
    pooled = float(result["robustness"]["micro_pooled"]["auc"] or np.nan)
    axes[0, 1].axvline(pooled, color="#C47A2C", linestyle="--", label=f"Pooled={pooled:.3f}")
    axes[0, 1].set_yticks(
        np.arange(len(vals)), [f"P{i + 1:02d}" for i in range(len(vals))], fontsize=6
    )
    axes[0, 1].set_xlabel("Leave-one-doctor-out AUC")
    axes[0, 1].set_title("B  留一医生稳健性（P=匿名医生）")
    axes[0, 1].legend(frameon=False, fontsize=7)

    thy = result["learning"].get("thyropada") or {}
    raw_ai = thy.get("raw_by_batch") or []
    pooled_acc = thy.get("pooled_accuracy")

    # C — raw: physicians + per-batch ThyroPADA
    ax_c = axes[1, 0]
    for group in GROUPS:
        series = result["learning"]["groups"].get(group)
        if not series:
            continue
        curve = series["raw_curve"]
        ax_c.plot(
            [p["batch"] for p in curve],
            [p["accuracy"] for p in curve],
            marker="o",
            ms=3,
            lw=1.2,
            label=group,
            color=colors[group],
        )
    if raw_ai:
        ax_c.plot(
            [p["batch"] for p in raw_ai],
            [p["accuracy"] for p in raw_ai],
            marker="s",
            ms=3,
            lw=1.2,
            linestyle="--",
            color=THYROPADA_COLOR,
            label="ThyroPADA (per-batch)",
        )
    ax_c.set_xlabel("批次 / Batch")
    ax_c.set_ylabel("准确率 / Accuracy")
    ax_c.set_ylim(0.3, 1.0)
    ax_c.set_title("C  原始学习曲线 / Raw（含 ThyroPADA 批次变化）")
    ax_c.legend(frameon=False, fontsize=6.5)

    # D — adjusted: physicians + fixed ThyroPADA level
    ax_d = axes[1, 1]
    for group in GROUPS:
        series = result["learning"]["groups"].get(group)
        if not series:
            continue
        curve = series["adjusted_curve"]
        ax_d.plot(
            [p["batch"] for p in curve],
            [p["adjusted_accuracy"] for p in curve],
            marker="o",
            ms=3,
            lw=1.2,
            label=group,
            color=colors[group],
        )
    if isinstance(pooled_acc, (int, float)):
        ax_d.axhline(
            float(pooled_acc),
            color=THYROPADA_COLOR,
            linestyle="--",
            linewidth=1.3,
            label=f"ThyroPADA pooled={float(pooled_acc):.3f}",
        )
    ax_d.set_xlabel("批次 / Batch")
    ax_d.set_ylabel("准确率 / Accuracy")
    ax_d.set_ylim(0.3, 1.0)
    ax_d.set_title("D  校正学习曲线 / Adjusted（ThyroPADA 固定水平）")
    ax_d.legend(frameon=False, fontsize=6.5)

    for ax in axes.flat:
        ax.grid(axis="y", color="#E8E8E8", linewidth=0.5)
        ax.set_axisbelow(True)
    fig.suptitle("病例构成校正与批次学习效应：医生聚类稳健性", fontsize=11)
    stem.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(stem.with_suffix(".png"), dpi=300, bbox_inches="tight")
    fig.savefig(stem.with_suffix(".pdf"), bbox_inches="tight")
    fig.savefig(stem.with_suffix(".svg"), bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Pooling robustness and adjusted learning analysis"
    )
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--bootstrap-reps", type=int, default=500)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    rows = load_rows(args.csv)
    if not rows:
        raise SystemExit("无可用回答")
    result = build_analysis(rows, bootstrap_reps=args.bootstrap_reps, seed=args.seed)
    stem = args.out_dir / "fig_robustness_learning"
    plot_analysis(result, stem)
    result["meta"]["source_csv"] = str(args.csv)
    result["meta"]["output_stem"] = str(stem)
    (args.out_dir / "fig_robustness_learning.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result["meta"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
