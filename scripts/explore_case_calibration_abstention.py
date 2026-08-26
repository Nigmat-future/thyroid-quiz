# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib>=3.8"]
# ///
"""病例级争议、五档风险分校准与不确定弃答分析。"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, TypeAlias

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = ROOT / ".tmp" / "answers_export.csv"
DEFAULT_STEM = ROOT / "output" / "exploration" / "fig_case_calibration_abstention"
TASK_CODE: Final[str] = "fna_binary_5class"
ANSWER_ORDER: Final[tuple[str, ...]] = (
    "确定不是癌",
    "倾向不是癌",
    "不确定",
    "倾向是癌",
    "确定是癌",
)
SCORE_BY_ANSWER: Final[dict[str, float]] = dict(
    zip(ANSWER_ORDER, (0.0, 0.3, 0.5, 0.7, 1.0), strict=True)
)
FEEDBACK_ORDER: Final[tuple[str, ...]] = ("unclear", "incorrect", "图片不清晰", "图片有误")
JSONValue: TypeAlias = str | int | float | bool | None | list["JSONValue"] | dict[str, "JSONValue"]


@dataclass(frozen=True, slots=True)
class AnswerRecord:
    """Validated FNA answer used by the three analyses."""

    username: str
    question_id: int
    attempt_id: int
    answer_text: str
    truth_binary: int
    doctor_malignancy_score: float
    is_correct: bool
    image_feedback: str = ""


@dataclass(frozen=True, slots=True)
class CaseSummary:
    """One question_id cluster with multiple doctors nested inside it."""

    question_id: int
    truth_binary: int
    n_answers: int
    n_doctors: int
    answer_counts: dict[str, int]
    consensus_proportion: float
    vote_entropy_bits: float
    error_rate: float
    feedback_flag: bool
    feedback_types: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CalibrationBin:
    """Empirical malignant rate within one ordinal doctor score."""

    score: float
    answer_label: str
    n_answers: int
    malignant_n: int
    actual_malignant_rate: float
    ci_low: float
    ci_high: float
    score_is_ordinal: bool = True


@dataclass(frozen=True, slots=True)
class SelectivePoint:
    """Coverage and accuracy after retaining answers above a margin."""

    min_confidence_margin: float
    coverage: float
    selective_accuracy: float | None
    n_covered: int
    n_total: int
    policy: str


def _feedback_type(value: str) -> str | None:
    """Normalize supported feedback markers while retaining their source label."""
    return value.strip() if value.strip() in FEEDBACK_ORDER else None


def _correct(answer: str, truth: int) -> bool:
    """Score FNA answers by benign/malignant direction; uncertainty is incorrect."""
    if truth == 0:
        return answer in {ANSWER_ORDER[0], ANSWER_ORDER[1]}
    return answer in {ANSWER_ORDER[3], ANSWER_ORDER[4]}


def _dedupe_latest(records: list[AnswerRecord]) -> tuple[AnswerRecord, ...]:
    """Keep the largest attempt_id for each physician×case pair."""
    latest: dict[tuple[str, int], AnswerRecord] = {}
    for record in records:
        key = (record.username, record.question_id)
        previous = latest.get(key)
        if previous is None or record.attempt_id >= previous.attempt_id:
            latest[key] = record
    return tuple(sorted(latest.values(), key=lambda r: (r.question_id, r.username)))


def load_records(path: Path = DEFAULT_CSV) -> tuple[AnswerRecord, ...]:
    """Read valid FNA rows and deduplicate repeated physician×case answers."""
    if not path.exists():
        raise FileNotFoundError(path)
    csv.field_size_limit(10_000_000)
    raw: list[AnswerRecord] = []
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("task_code") not in ("", None, TASK_CODE):
                continue
            answer = (row.get("answer_text") or "").strip()
            truth_text = (row.get("truth_binary") or "").strip()
            score_text = (row.get("doctor_malignancy_score") or "").strip()
            if answer not in SCORE_BY_ANSWER or truth_text not in {"0", "1"}:
                continue
            try:
                qid = int(row.get("question_id") or "")
                attempt_id = int(row.get("attempt_id") or 0)
                score = float(score_text)
            except (TypeError, ValueError):
                continue
            if not math.isclose(score, SCORE_BY_ANSWER[answer], abs_tol=1e-9):
                continue
            raw.append(
                AnswerRecord(
                    username=(row.get("username") or "").strip(),
                    question_id=qid,
                    attempt_id=attempt_id,
                    answer_text=answer,
                    truth_binary=int(truth_text),
                    doctor_malignancy_score=score,
                    is_correct=_correct(answer, int(truth_text)),
                    image_feedback=(row.get("image_feedback") or "").strip(),
                )
            )
    return _dedupe_latest(raw)


def _wilson(successes: int, total: int) -> tuple[float, float]:
    """Return a 95% Wilson interval for a binomial proportion."""
    if total == 0:
        return (float("nan"), float("nan"))
    z = 1.96
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def case_level_summaries(records: tuple[AnswerRecord, ...]) -> tuple[CaseSummary, ...]:
    """Aggregate doctor votes within each question_id; no doctor-level min-N filter."""
    grouped: dict[int, list[AnswerRecord]] = defaultdict(list)
    for record in records:
        grouped[record.question_id].append(record)
    summaries: list[CaseSummary] = []
    for qid in sorted(grouped):
        group = grouped[qid]
        counts = {answer: 0 for answer in ANSWER_ORDER}
        for record in group:
            counts[record.answer_text] += 1
        n = len(group)
        probabilities = [count / n for count in counts.values() if count]
        entropy = -sum(probability * math.log2(probability) for probability in probabilities)
        feedback = tuple(
            label
            for label in FEEDBACK_ORDER
            if any(_feedback_type(r.image_feedback) == label for r in group)
        )
        summaries.append(
            CaseSummary(
                question_id=qid,
                truth_binary=group[0].truth_binary,
                n_answers=n,
                n_doctors=len({r.username for r in group}),
                answer_counts=counts,
                consensus_proportion=max(counts.values()) / n,
                vote_entropy_bits=entropy,
                error_rate=sum(not r.is_correct for r in group) / n,
                feedback_flag=bool(feedback),
                feedback_types=feedback,
            )
        )
    return tuple(summaries)


def calibration_table(records: tuple[AnswerRecord, ...]) -> tuple[CalibrationBin, ...]:
    """Calculate empirical malignant rates by five-level ordinal score."""
    bins: list[CalibrationBin] = []
    for label in ANSWER_ORDER:
        group = [r for r in records if r.answer_text == label]
        n = len(group)
        malignant = sum(r.truth_binary for r in group)
        low, high = _wilson(malignant, n)
        bins.append(
            CalibrationBin(
                score=SCORE_BY_ANSWER[label],
                answer_label=label,
                n_answers=n,
                malignant_n=malignant,
                actual_malignant_rate=malignant / n if n else float("nan"),
                ci_low=low,
                ci_high=high,
            )
        )
    return tuple(row for row in bins if row.n_answers)


def selective_prediction_curve(records: tuple[AnswerRecord, ...]) -> tuple[SelectivePoint, ...]:
    """Return discrete coverage–accuracy points using ordinal score distance from 0.5."""
    if not records:
        return ()
    margins = sorted({abs(r.doctor_malignancy_score - 0.5) for r in records})
    points: list[SelectivePoint] = []
    total = len(records)
    for margin in margins:
        covered = [r for r in records if abs(r.doctor_malignancy_score - 0.5) >= margin - 1e-12]
        excluded = [r for r in records if abs(r.doctor_malignancy_score - 0.5) < margin - 1e-12]
        policy = "all_answers" if margin == 0 else "margin_threshold"
        if excluded and all(r.answer_text == "不确定" for r in excluded):
            policy = "abstain_uncertain"
        points.append(
            SelectivePoint(
                min_confidence_margin=margin,
                coverage=len(covered) / total,
                selective_accuracy=(
                    sum(r.is_correct for r in covered) / len(covered) if covered else None
                ),
                n_covered=len(covered),
                n_total=total,
                policy=policy,
            )
        )
    return tuple(points)


def build_payload(records: tuple[AnswerRecord, ...], source_csv: Path) -> dict[str, JSONValue]:
    """Build a JSON-safe report with explicit clustering and sample limitations."""
    cases = case_level_summaries(records)
    calibration = calibration_table(records)
    curve = selective_prediction_curve(records)
    uncertain = next((point for point in curve if point.policy == "abstain_uncertain"), None)
    case_dicts = [asdict(case) for case in cases]
    cal_dicts = [asdict(row) for row in calibration]
    curve_dicts = [asdict(point) for point in curve]
    return {
        "meta": {
            "generated_at": datetime.now(UTC).isoformat(),
            "source_csv": str(source_csv),
            "task_code": TASK_CODE,
            "n_answers_after_deduplication": len(records),
            "n_physicians": len({r.username for r in records}),
            "n_questions": len(cases),
            "n_cases_with_multiple_doctors": sum(case.n_doctors > 1 for case in cases),
            "sample_restrictions": [
                (
                    "仅保留 FNA 五档任务、非空答案、truth_binary∈{0,1} 且 "
                    "doctor_malignancy_score 与答案一致的记录。"
                ),
                (
                    "按 (username, question_id) 保留 attempt_id 最大的一条；"
                    "同 attempt_id 保留文件中后出现的记录。"
                ),
                "不设置医生最低答题量或病例最低答题量；每个 question_id 作为一个病例聚类单位。",
                "病例级错误率把‘不确定’视为未判对；五档风险分只用于有序距离和分层，不当作概率。",
            ],
            "case_level_clustering": {
                "unit": "question_id",
                "nested_observations": "同一病例内的多名医生答案；医生×病例重复记录已去重。",
                "inference_note": "病例级描述避免把同一 question_id 内的医生答案当作相互独立病例。",
            },
            "calibration_note": (
                "doctor_malignancy_score 是五档有序风险分（0.0/0.3/0.5/0.7/1.0），"
                "不是未经验证的概率；actual_malignant_rate 是每档观察到的经验恶性率，"
                "含 95% Wilson 区间。"
            ),
            "selective_prediction_note": (
                "confidence_margin=abs(score-0.5) 仅表示五档有序尺度上的离心程度；"
                "coverage=保留回答数/总回答数，"
                "selective_accuracy=保留回答中的方向准确率。"
            ),
        },
        "case_level": case_dicts,
        "calibration": cal_dicts,
        "selective_curve": curve_dicts,
        "uncertain_policy": asdict(uncertain) if uncertain else None,
    }


def plot_figure(
    cases: tuple[CaseSummary, ...],
    calibration: tuple[CalibrationBin, ...],
    curve: tuple[SelectivePoint, ...],
    stem: Path,
) -> None:
    """Render a publication-ready four-panel PNG/PDF/SVG figure."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.sans-serif": ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"],
            "axes.unicode_minus": False,
        }
    )
    fig, axes = plt.subplots(2, 2, figsize=(8.6, 6.2), constrained_layout=True)
    ink, blue, red, grid = "#1F2933", "#2F6B9A", "#C44E52", "#D9E0E6"

    ax = axes[0, 0]
    ax.scatter(
        [c.vote_entropy_bits for c in cases],
        [c.error_rate * 100 for c in cases],
        s=[8 + 1.2 * c.n_answers for c in cases],
        c=[red if c.feedback_flag else blue for c in cases],
        alpha=0.55,
        edgecolors="none",
    )
    ax.set(
        xlabel="投票熵（bit）\nVote entropy",
        ylabel="病例错误率（%）\nCase error rate",
        title="A  病例级争议地图",
    )
    ax.grid(True, color=grid, linewidth=0.5)
    ax.set_axisbelow(True)
    ax.text(
        0.02, 0.97, "红色 = 有图片反馈", transform=ax.transAxes, va="top", fontsize=8, color=red
    )

    ax = axes[0, 1]
    x = list(range(len(calibration)))
    y = [row.actual_malignant_rate * 100 for row in calibration]
    low = [max(0.0, (row.actual_malignant_rate - row.ci_low) * 100) for row in calibration]
    high = [max(0.0, (row.ci_high - row.actual_malignant_rate) * 100) for row in calibration]
    ax.errorbar(
        x, y, yerr=[low, high], fmt="o-", color=blue, capsize=3, linewidth=1.2, markersize=5
    )
    ax.set(
        xticks=x,
        xticklabels=[row.answer_label for row in calibration],
        xlabel="医生五档有序风险分（非概率）\nOrdinal score",
        ylabel="实际恶性率（%）\nObserved malignant rate",
        title="B  五档风险分的经验校准",
    )
    ax.tick_params(axis="x", labelrotation=25)
    ax.set_ylim(0, 105)
    ax.grid(True, color=grid, linewidth=0.5)
    ax.set_axisbelow(True)

    ax = axes[1, 0]
    ax.plot(
        [p.coverage * 100 for p in curve],
        [
            p.selective_accuracy * 100 if p.selective_accuracy is not None else float("nan")
            for p in curve
        ],
        "o-",
        color=blue,
        linewidth=1.4,
    )
    for point in curve:
        if point.policy == "abstain_uncertain":
            ax.scatter(
                point.coverage * 100,
                (point.selective_accuracy or 0) * 100,
                s=55,
                color=red,
                zorder=4,
                label="排除‘不确定’",
            )
    ax.set(
        xlabel="覆盖率（%）\nCoverage",
        ylabel="保留回答准确率（%）\nSelective accuracy",
        title="C  不确定弃答与选择性预测",
    )
    ax.set_xlim(0, 105)
    ax.set_ylim(0, 105)
    ax.grid(True, color=grid, linewidth=0.5)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=8, loc="lower left")

    ax = axes[1, 1]
    labels, rates, ns, colors = [], [], [], []
    for flagged, label in ((False, "无反馈"), (True, "有反馈")):
        group = [c for c in cases if c.feedback_flag == flagged]
        labels.append(label)
        rates.append(sum(c.error_rate for c in group) / len(group) * 100 if group else 0)
        ns.append(len(group))
        colors.append(red if flagged else blue)
    bars = ax.bar(labels, rates, color=colors, alpha=0.85)
    for bar, rate, n in zip(bars, rates, ns, strict=True):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            rate + 1,
            f"{rate:.1f}%\nn={n}",
            ha="center",
            va="bottom",
            fontsize=8,
        )
    ax.set(ylabel="病例错误率（%）\nCase error rate", title="D  图片反馈病例的描述性对照")
    ax.set_ylim(0, max(rates, default=1) * 1.35 + 1)
    ax.grid(True, axis="y", color=grid, linewidth=0.5)
    ax.set_axisbelow(True)

    for ax in axes.flat:
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=8, colors=ink)
        for label in ax.get_xticklabels() + ax.get_yticklabels():
            label.set_color(ink)
    fig.suptitle(
        "甲状腺 FNA：病例争议、五档风险分经验校准与不确定弃答",
        fontsize=12,
        color=ink,
        fontweight="bold",
    )
    stem.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".png", ".pdf", ".svg"):
        fig.savefig(stem.with_suffix(suffix), dpi=300, bbox_inches="tight")
    plt.close(fig)


def _assert_outputs(stem: Path, json_path: Path) -> None:
    """Fail fast if any requested artifact is empty or missing."""
    expected = [stem.with_suffix(ext) for ext in (".png", ".pdf", ".svg")] + [json_path]
    missing = [str(path) for path in expected if not path.is_file() or path.stat().st_size == 0]
    if missing:
        raise RuntimeError(f"输出文件缺失或为空: {missing}")


def main() -> int:
    """Run the analysis and write the requested artifacts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--out-stem", type=Path, default=DEFAULT_STEM)
    args = parser.parse_args()
    records = load_records(args.csv)
    if not records:
        raise SystemExit("没有可分析的 FNA 五档记录")
    cases = case_level_summaries(records)
    calibration = calibration_table(records)
    curve = selective_prediction_curve(records)
    payload = build_payload(records, args.csv)
    args.out_stem.parent.mkdir(parents=True, exist_ok=True)
    json_path = args.out_stem.with_suffix(".json")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    plot_figure(cases, calibration, curve, args.out_stem)
    _assert_outputs(args.out_stem, json_path)
    print(json.dumps(payload["meta"], ensure_ascii=False, indent=2))
    print(f"[ok] outputs -> {args.out_stem.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
