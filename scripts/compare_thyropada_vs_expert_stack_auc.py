"""Compare majority-consensus Expert Stack AUC vs ThyroPADA on Web-2000.

Uses DeLong's test for correlated ROC AUCs (two-sided), plus a stratified
paired bootstrap for the AUC difference and a bootstrap two-sided p-value.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import norm
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCORES = ROOT / "output" / "integrated" / "expert_stack_oof_scores.csv"
DEFAULT_OUT = ROOT / "output" / "integrated" / "thyropada_vs_expert_stack_auc.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scores", type=Path, default=DEFAULT_SCORES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--bootstrap", type=int, default=5_000)
    parser.add_argument("--seed", type=int, default=20_260_716)
    args = parser.parse_args()

    truths, ai, team = _load(args.scores)
    result = compare(truths, ai, team, bootstrap=args.bootstrap, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _print(result)
    print(f"[ok] wrote {args.out}")
    return 0


def compare(
    truths: np.ndarray,
    ai_scores: np.ndarray,
    team_scores: np.ndarray,
    *,
    bootstrap: int,
    seed: int,
) -> dict[str, Any]:
    """Return point estimates, DeLong p-value, and paired-bootstrap summaries."""
    team_auc = float(roc_auc_score(truths, team_scores))
    ai_auc = float(roc_auc_score(truths, ai_scores))
    delta = ai_auc - team_auc
    delong = delong_test(truths, team_scores, ai_scores)
    boot = paired_bootstrap_delta(
        truths, team_scores, ai_scores, iterations=bootstrap, seed=seed
    )
    return {
        "cohort": "Web-2000 paired",
        "n": int(len(truths)),
        "malignant": int(np.sum(truths == 1)),
        "benign": int(np.sum(truths == 0)),
        "expert_stack": {
            "method": "majority consensus of four readers",
            "auc": team_auc,
            "auc_ci95_bootstrap": boot["team_ci"],
        },
        "thyropada": {
            "score_column": "ai_bal_p1",
            "auc": ai_auc,
            "auc_ci95_bootstrap": boot["ai_ci"],
        },
        "difference": {
            "auc_thyropada_minus_expert_stack": delta,
            "auc_ci95_bootstrap": boot["delta_ci"],
            "bootstrap_two_sided_p": boot["p_value"],
            "bootstrap_iterations": bootstrap,
            "bootstrap_seed": seed,
        },
        "delong": delong,
        "interpretation_zh": (
            f"ThyroPADA AUC = {ai_auc:.3f}，专家团多数一致 AUC = {team_auc:.3f}，"
            f"差值 = {delta:+.3f}（ThyroPADA - 专家团）。"
            f"DeLong 双侧 P = {delong['p_value']:.4g}；"
            f"配对自助法双侧 P = {boot['p_value']:.4g}。"
        ),
    }


def delong_test(truths: np.ndarray, scores_a: np.ndarray, scores_b: np.ndarray) -> dict[str, float]:
    """Two-sided DeLong test of H0: AUC(A) = AUC(B) for paired scores."""
    aucs, cov = _delong_aucs_and_covariance(truths, np.vstack([scores_a, scores_b]))
    diff = float(aucs[1] - aucs[0])
    var = float(cov[0, 0] + cov[1, 1] - 2.0 * cov[0, 1])
    if var <= 0 or not math.isfinite(var):
        z = float("nan")
        p = float("nan")
    else:
        z = diff / math.sqrt(var)
        p = float(2.0 * norm.sf(abs(z)))
    return {
        "auc_a_expert_stack": float(aucs[0]),
        "auc_b_thyropada": float(aucs[1]),
        "auc_diff_b_minus_a": diff,
        "se_diff": math.sqrt(var) if var > 0 else float("nan"),
        "z": z,
        "p_value": p,
        "test": "DeLong (two-sided)",
    }


def paired_bootstrap_delta(
    truths: np.ndarray,
    team_scores: np.ndarray,
    ai_scores: np.ndarray,
    *,
    iterations: int,
    seed: int,
) -> dict[str, Any]:
    """Stratified case-level bootstrap of AUCs and ΔAUC = AI − team."""
    rng = np.random.default_rng(seed)
    positives = np.flatnonzero(truths == 1)
    negatives = np.flatnonzero(truths == 0)
    samples = np.empty((iterations, 3), dtype=float)
    for index in range(iterations):
        selected = np.concatenate(
            (
                rng.choice(positives, size=len(positives), replace=True),
                rng.choice(negatives, size=len(negatives), replace=True),
            )
        )
        team_auc = roc_auc_score(truths[selected], team_scores[selected])
        ai_auc = roc_auc_score(truths[selected], ai_scores[selected])
        samples[index] = (team_auc, ai_auc, ai_auc - team_auc)
    lo, hi = np.quantile(samples, (0.025, 0.975), axis=0)
    observed = float(roc_auc_score(truths, ai_scores) - roc_auc_score(truths, team_scores))
    # Two-sided p against H0: delta = 0 using bootstrap centering.
    centered = samples[:, 2] - samples[:, 2].mean()
    p = float(np.mean(np.abs(centered) >= abs(observed)))
    return {
        "team_ci": [float(lo[0]), float(hi[0])],
        "ai_ci": [float(lo[1]), float(hi[1])],
        "delta_ci": [float(lo[2]), float(hi[2])],
        "p_value": max(p, 1.0 / iterations),
    }


def _delong_aucs_and_covariance(
    truths: np.ndarray, predictions: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Fast DeLong AUCs and covariance for k paired predictors (k × n)."""
    # predictions shape: (k, n)
    order = np.argsort(truths)
    truths = truths[order]
    predictions = predictions[:, order]
    pos = truths == 1
    neg = ~pos
    m = int(np.sum(pos))
    n = int(np.sum(neg))
    if m == 0 or n == 0:
        raise ValueError("need both classes for DeLong")
    # Place positives first after sorting? truths sorted ascending → negatives first.
    tx = predictions[:, :n]
    ty = predictions[:, n:]
    k = predictions.shape[0]
    v10 = np.empty((k, m), dtype=float)
    v01 = np.empty((k, n), dtype=float)
    aucs = np.empty(k, dtype=float)
    for r in range(k):
        # Structural components: for each positive, fraction of negatives ranked below.
        # DeLong structural components SX / SY.
        # Use midranks via pairwise comparisons with ties averaged.
        sx = np.empty(m, dtype=float)
        sy = np.empty(n, dtype=float)
        for i in range(m):
            yi = ty[r, i]
            gt = np.sum(tx[r] < yi)
            eq = np.sum(tx[r] == yi)
            sx[i] = (gt + 0.5 * eq) / n
        for j in range(n):
            xj = tx[r, j]
            gt = np.sum(ty[r] > xj)
            eq = np.sum(ty[r] == xj)
            sy[j] = (gt + 0.5 * eq) / m
        v10[r] = sx
        v01[r] = sy
        aucs[r] = float(np.mean(sx))
    s10 = np.cov(v10, bias=True)
    s01 = np.cov(v01, bias=True)
    cov = s10 / m + s01 / n
    if k == 1:
        cov = np.asarray([[float(cov)]])
        s10 = np.asarray([[float(s10)]])
        s01 = np.asarray([[float(s01)]])
    return aucs, cov


def _load(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = tuple(csv.DictReader(handle))
    truths = np.asarray([int(row["truth"]) for row in rows], dtype=int)
    ai = np.asarray([float(row["ai_bal_p1"]) for row in rows], dtype=float)
    team = np.asarray([float(row["expert_stack_oof"]) for row in rows], dtype=float)
    return truths, ai, team


def _print(result: dict[str, Any]) -> None:
    print(result["interpretation_zh"])
    d = result["delong"]
    print(
        f"DeLong: ΔAUC = {d['auc_diff_b_minus_a']:+.4f}, "
        f"SE = {d['se_diff']:.4f}, z = {d['z']:.3f}, P = {d['p_value']:.4g}"
    )
    diff = result["difference"]
    print(
        f"Bootstrap 95% CI for ΔAUC: "
        f"[{diff['auc_ci95_bootstrap'][0]:+.4f}, {diff['auc_ci95_bootstrap'][1]:+.4f}]; "
        f"P = {diff['bootstrap_two_sided_p']:.4g}"
    )


if __name__ == "__main__":
    raise SystemExit(main())
