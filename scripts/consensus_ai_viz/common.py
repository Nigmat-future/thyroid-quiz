"""Shared loaders, metrics, and export helpers for consensus–AI figures.

Team scores are always four-reader majority consensus recomputed from the four
expert columns. SoftMean and learned Expert Stack scores are never used.
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

ROOT: Final = Path(__file__).resolve().parents[2]
OUT_ROOT: Final = ROOT / "output" / "consensus_ai_viz"
TABLES: Final = OUT_ROOT / "tables"
FIGURES: Final = OUT_ROOT / "figures"
NARRATIVE: Final = OUT_ROOT / "narrative"

STACK_SCORES: Final = ROOT / ".tmp" / "stack_four_ai_scores.csv"
DB_PATH: Final = ROOT / "data" / "thyroid_quiz.db"
STORAGE_ROOT: Final = ROOT / "storage"

EXPERTS: Final = (
    ("Reader A", "s_赵华"),
    ("Reader B", "s_霍媛媛"),
    ("Reader C", "s_袁莉"),
    ("Reader D", "s_范萍"),
)
EXPERT_NAMES: Final = tuple(name for name, _ in EXPERTS)
EXPERT_COLS: Final = tuple(col for _, col in EXPERTS)
EXPERT_NAME_MAP: Final = {
    "Reader A": "赵华",
    "Reader B": "霍媛媛",
    "Reader C": "袁莉",
    "Reader D": "范萍",
}

TEAM_LABEL: Final = "Consensus"
AI_LABEL: Final = "ThyroPADA"
TEAM: Final = "#4C72B0"
AI: Final = "#C44E52"
ASSISTED: Final = "#55A868"
MUTED: Final = "#6E6E6E"
INK: Final = "#222222"
LIGHT: Final = "#E8ECF0"

AI_THRESHOLD: Final = 0.5
DOCTOR_CUTOFF: Final = 0.5
BOOTSTRAP_SEED: Final = 20_260_716
BOOTSTRAP_N: Final = 2_000
ROUTE_COVERAGE: Final = 0.10


@dataclass(frozen=True, slots=True)
class ConsensusCohort:
    """Paired Web-2000 scores with majority-consensus team answers."""

    question_ids: tuple[str, ...]
    truths: np.ndarray
    ai: np.ndarray
    experts: np.ndarray  # (n, 4)
    team: np.ndarray
    difficulty: tuple[str, ...]
    centers: tuple[str, ...]
    feedback: np.ndarray
    image_paths: tuple[str | None, ...]


def ensure_dirs() -> None:
    """Create output directories."""
    for path in (TABLES, FIGURES, NARRATIVE, OUT_ROOT):
        path.mkdir(parents=True, exist_ok=True)


def read_csv_dicts(path: Path) -> list[dict[str, str]]:
    """Load a UTF-8 CSV, tolerating BOM."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str] | None = None) -> Path:
    """Write dict rows to CSV."""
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
    """Write a bilingual narrative fragment."""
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


def majority_score(expert_row: np.ndarray) -> float:
    """Four-reader majority consensus with binary malignancy tie-break."""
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

    def rate(num: int, den: int) -> float | None:
        return num / den if den else None

    return {
        "n": total,
        "diagnostic_n": int(np.sum(diagnostic)),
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
    """Count confusion changes of new predictions relative to baseline."""
    truths = np.asarray(truths, dtype=int)
    baseline_pred = np.asarray(baseline_pred, dtype=bool)
    new_pred = np.asarray(new_pred, dtype=bool)
    return {
        "delta_tp": int(np.sum((truths == 1) & new_pred) - np.sum((truths == 1) & baseline_pred)),
        "delta_fp": int(np.sum((truths == 0) & new_pred) - np.sum((truths == 0) & baseline_pred)),
        "delta_tn": int(np.sum((truths == 0) & ~new_pred) - np.sum((truths == 0) & ~baseline_pred)),
        "delta_fn": int(np.sum((truths == 1) & ~new_pred) - np.sum((truths == 1) & ~baseline_pred)),
    }


def refine_consensus(expert_row: np.ndarray) -> str:
    """Partition cases into solid / partial / uncertain / conflict strata."""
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


def difficulty_labels(experts: np.ndarray, question_ids: Sequence[str]) -> tuple[str, ...]:
    """Stable terciles of mean |score-0.5| across four readers."""
    distances = np.mean(np.abs(experts - 0.5), axis=1)
    labels = np.empty(len(question_ids), dtype="<U4")
    order = np.lexsort((np.asarray(question_ids), distances))
    n = len(question_ids)
    for rank, index in enumerate(order):
        labels[index] = ("hard", "mid", "easy")[min(2, 3 * rank // n)]
    return tuple(str(label) for label in labels)


def low_confidence_mask(scores: np.ndarray, question_ids: Sequence[str], coverage: float) -> np.ndarray:
    """Select the lowest-confidence fraction by abs(score-0.5)."""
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
    """Route a fixed low-confidence share of consensus scores to AI decisions."""
    selected = low_confidence_mask(human_scores, question_ids, coverage)
    base_pred = doctor_pred(human_scores)
    base_ok = doctor_ok(truths, human_scores)
    new_pred = base_pred.copy()
    new_pred[selected] = ai_pred(ai_scores[selected])
    new_scores = human_scores.copy()
    new_scores[selected] = ai_scores[selected]
    new_ok = np.zeros(len(truths), dtype=bool)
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
            "selected": selected,
            "rescue": rescue,
            "harm": harm,
            "net_gain": rescue - harm,
            "malignant_rescue": int(np.sum((truths == 1) & ~base_ok & new_ok)),
            "benign_harm": int(np.sum((truths == 0) & base_ok & ~new_ok)),
            "benign_rescue": int(np.sum((truths == 0) & ~base_ok & new_ok)),
            "malignant_harm": int(np.sum((truths == 1) & base_ok & ~new_ok)),
            "base_ok": base_ok,
            "new_ok": new_ok,
            "new_pred": new_pred,
            "new_scores": new_scores,
        }
    )
    return metrics


def _load_image_meta() -> dict[str, dict[str, str | None]]:
    """Map question_id -> image_path and optional source_center from SQLite."""
    if not DB_PATH.exists():
        return {}
    con = sqlite3.connect(DB_PATH)
    try:
        rows = con.execute("SELECT id, image_path, note FROM questions").fetchall()
    finally:
        con.close()
    meta: dict[str, dict[str, str | None]] = {}
    for qid, image_path, note in rows:
        center = None
        if note:
            try:
                payload = json.loads(note)
                if isinstance(payload, dict):
                    center = payload.get("source_center")
            except json.JSONDecodeError:
                center = None
        meta[str(qid)] = {"image_path": image_path, "source_center": center}
    return meta


def load_cohort() -> ConsensusCohort:
    """Load Web-2000 with team = majority consensus of four readers only."""
    if not STACK_SCORES.exists():
        raise FileNotFoundError(f"missing scores: {STACK_SCORES}")
    score_rows = read_csv_dicts(STACK_SCORES)
    image_meta = _load_image_meta()

    question_ids: list[str] = []
    truths: list[int] = []
    ai: list[float] = []
    experts: list[list[float]] = []
    team: list[float] = []
    centers: list[str] = []
    feedback: list[bool] = []
    image_paths: list[str | None] = []

    for row in score_rows:
        qid = row["question_id"]
        expert_row = [float(row[col]) for col in EXPERT_COLS]
        meta = image_meta.get(qid, {})
        question_ids.append(qid)
        truths.append(int(float(row["truth"])))
        ai.append(float(row["ai_bal_p1"]))
        experts.append(expert_row)
        team.append(majority_score(np.asarray(expert_row, dtype=float)))
        centers.append(str(meta.get("source_center") or ""))
        image_paths.append(meta.get("image_path"))
        # feedback flag unused unless joined later; keep False by default
        feedback.append(False)

    expert_arr = np.asarray(experts, dtype=float)
    difficulty = difficulty_labels(expert_arr, question_ids)
    return ConsensusCohort(
        question_ids=tuple(question_ids),
        truths=np.asarray(truths, dtype=int),
        ai=np.asarray(ai, dtype=float),
        experts=expert_arr,
        team=np.asarray(team, dtype=float),
        difficulty=difficulty,
        centers=tuple(centers),
        feedback=np.asarray(feedback, dtype=bool),
        image_paths=tuple(image_paths),
    )


def resolve_image(rel_path: str | None) -> Path | None:
    """Resolve a storage-relative image path if the file exists."""
    if not rel_path:
        return None
    path = STORAGE_ROOT / rel_path
    return path if path.exists() else None


def apply_plot_style(plt: Any) -> None:
    """Compact Nature-compatible matplotlib defaults."""
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Microsoft YaHei", "SimHei", "Arial", "Helvetica", "DejaVu Sans"],
            "font.size": 8,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "axes.titleweight": "bold",
        }
    )


def save_figure(figure: Any, stem: str) -> tuple[Path, Path, Path]:
    """Export PDF/SVG/PNG for a matplotlib figure."""
    ensure_dirs()
    base = FIGURES / stem
    paths = (base.with_suffix(".pdf"), base.with_suffix(".svg"), base.with_suffix(".png"))
    figure.savefig(paths[0], bbox_inches="tight", facecolor="white")
    figure.savefig(paths[1], bbox_inches="tight", facecolor="white")
    figure.savefig(paths[2], dpi=300, bbox_inches="tight", facecolor="white")
    return paths


def update_manifest(package: str, status: str, details: Mapping[str, Any] | None = None) -> Path:
    """Merge one figure-package status into the consensus viz manifest."""
    ensure_dirs()
    path = OUT_ROOT / "manifest.json"
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
    else:
        payload = {
            "schema_version": 1,
            "project": "consensus_ai_viz",
            "team_definition": "four-reader majority consensus (never SoftMean / never learned stack)",
            "packages": {},
        }
    payload["packages"][package] = {"status": status, **(details or {})}
    return write_json(path, payload)
