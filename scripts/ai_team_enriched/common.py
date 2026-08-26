"""Shared I/O, metrics, and export helpers for AI–team enrichment analyses."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

ROOT: Final = Path(__file__).resolve().parents[2]
OUT_ROOT: Final = ROOT / "output" / "ai_team_enriched"
TABLES: Final = OUT_ROOT / "tables"
FIGURES: Final = OUT_ROOT / "figures"
NARRATIVE: Final = OUT_ROOT / "narrative"

STACK_SCORES: Final = ROOT / ".tmp" / "stack_four_ai_scores.csv"
EXPERT_CASE: Final = ROOT / "output" / "integrated" / "expert_stack_case_level.csv"
EXPERT_STRATEGY: Final = ROOT / "output" / "integrated" / "expert_stack_strategy_metrics.csv"
AI_DOCTOR_STRATEGY: Final = ROOT / "output" / "integrated" / "ai_doctor_strategy_metrics.csv"
AI_DOCTOR_CASE: Final = ROOT / "output" / "integrated" / "ai_doctor_case_level_lift.csv"
ANSWERS_EXPORT: Final = ROOT / ".tmp" / "answers_export.csv"
FEEDBACK_IDS: Final = ROOT / ".tmp" / "feedback_question_ids.json"

EXPERTS: Final = ("赵华", "s_赵华"), ("霍媛媛", "s_霍媛媛"), ("袁莉", "s_袁莉"), ("范萍", "s_范萍")
EXPERT_NAMES: Final = tuple(name for name, _ in EXPERTS)
EXPERT_COLS: Final = tuple(col for _, col in EXPERTS)

AI_THRESHOLD: Final = 0.5
DOCTOR_CUTOFF: Final = 0.5
BOOTSTRAP_SEED: Final = 20_260_716
BOOTSTRAP_N: Final = 2_000

SCORE_TO_DIR: Final = {
    0.0: "benign",
    0.3: "benign",
    0.5: "uncertain",
    0.7: "malignant",
    1.0: "malignant",
}


@dataclass(frozen=True, slots=True)
class Cohort:
    """Paired Web-2000 scores used by enrichment work packages."""

    question_ids: tuple[str, ...]
    truths: np.ndarray
    ai: np.ndarray
    experts: np.ndarray  # (n, 4)
    team: np.ndarray
    difficulty: tuple[str, ...]
    centers: tuple[str, ...]
    feedback: np.ndarray


def ensure_dirs() -> None:
    """Create output directories for tables, figures, and narrative drafts."""
    for path in (TABLES, FIGURES, NARRATIVE):
        path.mkdir(parents=True, exist_ok=True)


def file_sha256(path: Path) -> str | None:
    """Return a short content hash for provenance, or None if missing."""
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]


def read_csv_dicts(path: Path) -> list[dict[str, str]]:
    """Load a UTF-8 CSV, tolerating BOM."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str] | None = None) -> Path:
    """Write dict rows to CSV under the enrichment tables directory tree."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows and fieldnames is None:
        raise ValueError(f"no rows and no fieldnames for {path}")
    names = list(fieldnames or rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=names, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in names})
    return path


def write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    """Write a JSON document with stable UTF-8 formatting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_narrative(stem: str, zh: str, en: str) -> Path:
    """Write a bilingual narrative fragment for one work package."""
    ensure_dirs()
    path = NARRATIVE / f"zh_en_{stem}.md"
    path.write_text(
        f"# {stem}\n\n## 中文\n\n{zh.strip()}\n\n## English\n\n{en.strip()}\n",
        encoding="utf-8",
    )
    return path


def nearest_score_bin(score: float) -> float:
    """Map a continuous score to the nearest five-level FNA risk score."""
    levels = (0.0, 0.3, 0.5, 0.7, 1.0)
    return min(levels, key=lambda value: abs(value - score))


def direction(score: float) -> str:
    """Map a score to benign / uncertain / malignant direction."""
    return SCORE_TO_DIR[nearest_score_bin(float(score))]


def doctor_pred(scores: np.ndarray) -> np.ndarray:
    """Strict doctor positive calls: score > 0.5 (0.5 is abstention)."""
    return np.asarray(scores, dtype=float) > DOCTOR_CUTOFF


def ai_pred(scores: np.ndarray, threshold: float = AI_THRESHOLD) -> np.ndarray:
    """AI positive calls at a fixed probability threshold."""
    return np.asarray(scores, dtype=float) >= threshold


def doctor_ok(truths: np.ndarray, scores: np.ndarray) -> np.ndarray:
    """Strict correctness: abstention (0.5) is never correct."""
    scores = np.asarray(scores, dtype=float)
    abstained = np.isclose(scores, DOCTOR_CUTOFF)
    return ~abstained & (doctor_pred(scores) == truths)


def ai_ok(truths: np.ndarray, scores: np.ndarray, threshold: float = AI_THRESHOLD) -> np.ndarray:
    """AI correctness at the stated threshold."""
    return ai_pred(scores, threshold) == truths


def binary_metrics(
    truths: np.ndarray,
    predictions: np.ndarray,
    *,
    abstained: np.ndarray | None = None,
) -> dict[str, float | int | None]:
    """Accuracy/sens/spec/PPV/NPV with optional abstention mask."""
    truths = np.asarray(truths, dtype=int)
    predictions = np.asarray(predictions, dtype=bool)
    if abstained is None:
        diagnostic = np.ones(len(truths), dtype=bool)
    else:
        diagnostic = ~np.asarray(abstained, dtype=bool)
    tp = int(np.sum(diagnostic & (truths == 1) & predictions))
    tn = int(np.sum(diagnostic & (truths == 0) & ~predictions))
    fp = int(np.sum(diagnostic & (truths == 0) & predictions))
    fn = int(np.sum(diagnostic & (truths == 1) & ~predictions))
    total = int(len(truths))
    diagnostic_n = int(np.sum(diagnostic))

    def rate(num: int, den: int) -> float | None:
        return num / den if den else None

    return {
        "n": total,
        "diagnostic_n": diagnostic_n,
        "accuracy": rate(int(np.sum(diagnostic & (predictions == truths))), total),
        "sensitivity": rate(tp, tp + fn),
        "specificity": rate(tn, tn + fp),
        "ppv": rate(tp, tp + fp),
        "npv": rate(tn, tn + fn),
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
    }


def auc_score(truths: np.ndarray, scores: np.ndarray) -> float | None:
    """Mann–Whitney AUC with average ranks for ties."""
    truths = np.asarray(truths, dtype=int)
    scores = np.asarray(scores, dtype=float)
    pos = scores[truths == 1]
    neg = scores[truths == 0]
    if len(pos) == 0 or len(neg) == 0:
        return None
    return float(np.mean(pos[:, None] > neg) + 0.5 * np.mean(pos[:, None] == neg))


def confusion_delta(
    truths: np.ndarray,
    baseline_pred: np.ndarray,
    new_pred: np.ndarray,
) -> dict[str, int]:
    """Count TP/FP changes of new predictions relative to baseline."""
    truths = np.asarray(truths, dtype=int)
    baseline_pred = np.asarray(baseline_pred, dtype=bool)
    new_pred = np.asarray(new_pred, dtype=bool)
    base_tp = (truths == 1) & baseline_pred
    base_fp = (truths == 0) & baseline_pred
    new_tp = (truths == 1) & new_pred
    new_fp = (truths == 0) & new_pred
    return {
        "delta_tp": int(np.sum(new_tp) - np.sum(base_tp)),
        "delta_fp": int(np.sum(new_fp) - np.sum(base_fp)),
        "delta_tn": int(np.sum((truths == 0) & ~new_pred) - np.sum((truths == 0) & ~baseline_pred)),
        "delta_fn": int(np.sum((truths == 1) & ~new_pred) - np.sum((truths == 1) & ~baseline_pred)),
    }


def majority_score(expert_row: np.ndarray) -> float:
    """Four-reader majority consensus score (matches expert_stack.py rules)."""
    from collections import Counter

    from app.services.fna import (
        ANSWER_CERTAIN_BENIGN,
        ANSWER_CERTAIN_MALIGNANT,
        ANSWER_LIKELY_BENIGN,
        ANSWER_LIKELY_MALIGNANT,
        ANSWER_UNCERTAIN,
        MALIGNANCY_SCORE_BY_ANSWER,
    )

    score_to_answer = {score: answer for answer, score in MALIGNANCY_SCORE_BY_ANSWER.items()}
    malignant = frozenset((ANSWER_LIKELY_MALIGNANT, ANSWER_CERTAIN_MALIGNANT))
    benign = frozenset((ANSWER_CERTAIN_BENIGN, ANSWER_LIKELY_BENIGN))

    def to_answer(score: float) -> str:
        nearest = min(score_to_answer, key=lambda value: abs(value - score))
        return score_to_answer[nearest]

    answers = tuple(to_answer(float(score)) for score in expert_row)
    counts = Counter(answers)
    top = counts.most_common()
    if top[0][1] >= 3:
        return float(MALIGNANCY_SCORE_BY_ANSWER[top[0][0]])
    mal_n = sum(1 for answer in answers if answer in malignant)
    ben_n = sum(1 for answer in answers if answer in benign)
    if mal_n > ben_n:
        winner = Counter(a for a in answers if a in malignant).most_common(1)[0][0]
        return float(MALIGNANCY_SCORE_BY_ANSWER[winner])
    if ben_n > mal_n:
        winner = Counter(a for a in answers if a in benign).most_common(1)[0][0]
        return float(MALIGNANCY_SCORE_BY_ANSWER[winner])
    return float(MALIGNANCY_SCORE_BY_ANSWER[ANSWER_UNCERTAIN])


def load_cohort() -> Cohort:
    """Load paired Web-2000 stack scores and join team case-level fields."""
    score_rows = read_csv_dicts(STACK_SCORES)
    case_rows = {row["question_id"]: row for row in read_csv_dicts(EXPERT_CASE)}
    question_ids: list[str] = []
    truths: list[int] = []
    ai: list[float] = []
    experts: list[list[float]] = []
    team: list[float] = []
    difficulty: list[str] = []
    centers: list[str] = []
    feedback: list[bool] = []

    # Optional center/feedback from individual case lift (first expert row per qid)
    lift_meta: dict[str, dict[str, str]] = {}
    if AI_DOCTOR_CASE.exists():
        for row in read_csv_dicts(AI_DOCTOR_CASE):
            lift_meta.setdefault(row["question_id"], row)

    for row in score_rows:
        qid = row["question_id"]
        case = case_rows.get(qid, {})
        meta = lift_meta.get(qid, {})
        question_ids.append(qid)
        truths.append(int(float(row["truth"])))
        ai.append(float(row["ai_bal_p1"]))
        experts.append([float(row[col]) for col in EXPERT_COLS])
        team_score = case.get("expert_stack_oof")
        if team_score is None or team_score == "":
            team.append(majority_score(np.asarray(experts[-1], dtype=float)))
        else:
            team.append(float(team_score))
        difficulty.append(case.get("difficulty") or "unknown")
        centers.append(meta.get("source_center") or "")
        feedback.append(meta.get("image_feedback", "0") in {"1", "true", "True"})

    return Cohort(
        question_ids=tuple(question_ids),
        truths=np.asarray(truths, dtype=int),
        ai=np.asarray(ai, dtype=float),
        experts=np.asarray(experts, dtype=float),
        team=np.asarray(team, dtype=float),
        difficulty=tuple(difficulty),
        centers=tuple(centers),
        feedback=np.asarray(feedback, dtype=bool),
    )


def consensus_label(expert_row: np.ndarray) -> str:
    """Pre-specified consensus strength: unanimous / majority_clear / split."""
    dirs = [direction(score) for score in expert_row]
    non_uncertain = [item for item in dirs if item != "uncertain"]
    if len(set(dirs)) == 1:
        return "unanimous"
    if not non_uncertain:
        return "split"
    from collections import Counter

    counts = Counter(non_uncertain)
    top_dir, top_n = counts.most_common(1)[0]
    total_directed = sum(counts.values())
    # 3–4 directed votes same way, or all four same non-uncertain after ignoring uncertain
    if top_n >= 3:
        return "majority_clear"
    if top_n == 2 and total_directed == 2 and dirs.count("uncertain") == 2:
        # two same + two uncertain → weak majority
        return "majority_clear" if top_dir else "split"
    if top_n >= 3 or (top_n == len(non_uncertain) and top_n >= 3):
        return "majority_clear"
    # 3 same including mapping: if three of four including uncertains agree on direction labels
    full_counts = Counter(dirs)
    if full_counts.most_common(1)[0][1] >= 3:
        return "majority_clear"
    if full_counts.most_common(1)[0][1] == 4:
        return "unanimous"
    return "split"


def refine_consensus(expert_row: np.ndarray) -> str:
    """Pre-specified consensus strata with usable cell sizes.

    - solid_consensus: all four map to the same non-uncertain five-level bin
    - partial_agreement: no malignant-vs-benign conflict and no abstention, but bins differ
      (e.g. 0.0 vs 0.3 on the same side)
    - any_uncertain: at least one 0.5 abstention, without opposite-direction conflict
    - conflict: at least one malignant-direction and one benign-direction vote
    """
    bins = [nearest_score_bin(float(score)) for score in expert_row]
    malignant_n = sum(1 for value in bins if value > 0.5)
    benign_n = sum(1 for value in bins if value < 0.5)
    uncertain_n = sum(1 for value in bins if value == 0.5)
    if malignant_n > 0 and benign_n > 0:
        return "conflict"
    if uncertain_n > 0:
        return "any_uncertain"
    if len(set(bins)) == 1:
        return "solid_consensus"
    return "partial_agreement"


def low_confidence_mask(scores: np.ndarray, question_ids: Sequence[str], coverage: float) -> np.ndarray:
    """Select the lowest-confidence fraction by abs(score-0.5), stable by question_id."""
    scores = np.asarray(scores, dtype=float)
    n = len(scores)
    count = int(math.ceil(n * coverage))
    order = np.lexsort((np.asarray(question_ids), np.abs(scores - AI_THRESHOLD)))
    selected = np.zeros(n, dtype=bool)
    selected[order[:count]] = True
    return selected


def apply_low_confidence_route(
    truths: np.ndarray,
    human_scores: np.ndarray,
    ai_scores: np.ndarray,
    question_ids: Sequence[str],
    coverage: float,
) -> dict[str, Any]:
    """Route a fixed low-confidence share of human scores to AI decisions."""
    selected = low_confidence_mask(human_scores, question_ids, coverage)
    base_pred = doctor_pred(human_scores)
    base_ok = doctor_ok(truths, human_scores)
    new_pred = base_pred.copy()
    new_pred[selected] = ai_pred(ai_scores[selected])
    new_scores = human_scores.copy()
    new_scores[selected] = ai_scores[selected]
    new_ok = np.zeros(len(truths), dtype=bool)
    # after routing, selected cases use AI threshold rules (no abstention)
    abstained = np.isclose(human_scores, DOCTOR_CUTOFF) & ~selected
    new_ok[~selected] = base_ok[~selected]
    new_ok[selected] = ai_ok(truths[selected], ai_scores[selected])
    rescue = int(np.sum(~base_ok & new_ok))
    harm = int(np.sum(base_ok & ~new_ok))
    metrics = binary_metrics(truths, new_pred, abstained=abstained)
    metrics.update(
        {
            "auc": auc_score(truths, new_scores),
            "assisted_n": int(np.sum(selected)),
            "coverage": float(np.mean(selected)),
            "rescue": rescue,
            "harm": harm,
            "net_gain": rescue - harm,
            "malignant_rescue": int(np.sum((truths == 1) & ~base_ok & new_ok)),
            "benign_harm": int(np.sum((truths == 0) & base_ok & ~new_ok)),
            "benign_rescue": int(np.sum((truths == 0) & ~base_ok & new_ok)),
            "malignant_harm": int(np.sum((truths == 1) & base_ok & ~new_ok)),
        }
    )
    return metrics


def save_figure(figure: Any, stem: str) -> tuple[Path, Path, Path]:
    """Export PDF/SVG/PNG for a matplotlib figure."""
    ensure_dirs()
    base = FIGURES / stem
    paths = (base.with_suffix(".pdf"), base.with_suffix(".svg"), base.with_suffix(".png"))
    figure.savefig(paths[0], bbox_inches="tight")
    figure.savefig(paths[1], bbox_inches="tight")
    figure.savefig(paths[2], dpi=300, bbox_inches="tight")
    return paths


def apply_plot_style(plt: Any) -> None:
    """Compact, Nature-compatible matplotlib defaults."""
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "SimHei", "Microsoft YaHei"],
            "font.size": 8,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
        }
    )


def bootstrap_ci(
    values: np.ndarray,
    *,
    n_boot: int = BOOTSTRAP_N,
    seed: int = BOOTSTRAP_SEED,
    alpha: float = 0.05,
) -> tuple[float, float, float]:
    """Percentile bootstrap CI for a vector of case-level contributions or scores mean."""
    rng = np.random.default_rng(seed)
    values = np.asarray(values, dtype=float)
    if len(values) == 0:
        return (float("nan"), float("nan"), float("nan"))
    stats = []
    n = len(values)
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        stats.append(float(np.mean(values[idx])))
    arr = np.asarray(stats)
    return (
        float(np.mean(values)),
        float(np.quantile(arr, alpha / 2)),
        float(np.quantile(arr, 1 - alpha / 2)),
    )


def update_manifest(package: str, status: str, details: Mapping[str, Any] | None = None) -> Path:
    """Merge one work-package status into the enrichment manifest."""
    ensure_dirs()
    path = OUT_ROOT / "manifest.json"
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
    else:
        payload = {
            "schema_version": 1,
            "project": "ai_team_enriched",
            "inputs": {
                "stack_scores": str(STACK_SCORES),
                "stack_sha256_16": file_sha256(STACK_SCORES),
                "expert_case": str(EXPERT_CASE),
                "expert_case_sha256_16": file_sha256(EXPERT_CASE),
            },
            "packages": {},
        }
    payload["packages"][package] = {"status": status, **(details or {})}
    return write_json(path, payload)
