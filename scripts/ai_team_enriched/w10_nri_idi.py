"""W10: NRI and IDI for AI and selective assistance vs ExpertStack."""

from __future__ import annotations

from typing import Any

import numpy as np

from scripts.ai_team_enriched.common import (
    BOOTSTRAP_N,
    BOOTSTRAP_SEED,
    TABLES,
    ai_pred,
    doctor_pred,
    ensure_dirs,
    load_cohort,
    low_confidence_mask,
    update_manifest,
    write_csv,
    write_json,
    write_narrative,
)


def categorical_nri(
    truths: np.ndarray,
    old_pred: np.ndarray,
    new_pred: np.ndarray,
) -> dict[str, float]:
    """Two-category NRI using binary risk classes (high = predicted positive)."""
    truths = np.asarray(truths, dtype=int)
    old_pred = np.asarray(old_pred, dtype=bool)
    new_pred = np.asarray(new_pred, dtype=bool)
    events = truths == 1
    nonevents = ~events
    # up = new high & old low; down = new low & old high
    up_e = np.mean((~old_pred & new_pred)[events]) if np.any(events) else float("nan")
    down_e = np.mean((old_pred & ~new_pred)[events]) if np.any(events) else float("nan")
    up_ne = np.mean((~old_pred & new_pred)[nonevents]) if np.any(nonevents) else float("nan")
    down_ne = np.mean((old_pred & ~new_pred)[nonevents]) if np.any(nonevents) else float("nan")
    nri_events = up_e - down_e
    nri_nonevents = down_ne - up_ne
    return {
        "nri_events": float(nri_events),
        "nri_nonevents": float(nri_nonevents),
        "nri": float(nri_events + nri_nonevents),
        "up_events": float(up_e),
        "down_events": float(down_e),
        "up_nonevents": float(up_ne),
        "down_nonevents": float(down_ne),
    }


def idi(truths: np.ndarray, old_scores: np.ndarray, new_scores: np.ndarray) -> float:
    """Integrated discrimination improvement on continuous scores."""
    truths = np.asarray(truths, dtype=int)
    old_scores = np.asarray(old_scores, dtype=float)
    new_scores = np.asarray(new_scores, dtype=float)
    events = truths == 1
    nonevents = ~events
    old_sep = np.mean(old_scores[events]) - np.mean(old_scores[nonevents])
    new_sep = np.mean(new_scores[events]) - np.mean(new_scores[nonevents])
    return float(new_sep - old_sep)


def bootstrap_stat(
    truths: np.ndarray,
    fn,
    *,
    n_boot: int = BOOTSTRAP_N,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float, float]:
    rng = np.random.default_rng(seed)
    point = fn(np.arange(len(truths)))
    stats = []
    n = len(truths)
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        stats.append(fn(idx))
    arr = np.asarray(stats, dtype=float)
    return float(point), float(np.quantile(arr, 0.025)), float(np.quantile(arr, 0.975))


def run() -> dict[str, Any]:
    """NRI/IDI of AI and low_conf_10 hybrid versus ExpertStack baseline."""
    ensure_dirs()
    cohort = load_cohort()
    team_pred = doctor_pred(cohort.team)
    ai_p = ai_pred(cohort.ai)
    selected = low_confidence_mask(cohort.team, cohort.question_ids, 0.10)
    hybrid_pred = team_pred.copy()
    hybrid_pred[selected] = ai_p[selected]
    hybrid_scores = cohort.team.copy()
    hybrid_scores[selected] = cohort.ai[selected]

    comparisons = [
        ("AI_vs_ExpertStack", team_pred, ai_p, cohort.team, cohort.ai),
        ("low_conf_10_vs_ExpertStack", team_pred, hybrid_pred, cohort.team, hybrid_scores),
    ]
    rows = []
    summary = {}
    for name, old_p, new_p, old_s, new_s in comparisons:
        nri = categorical_nri(cohort.truths, old_p, new_p)
        idi_point = idi(cohort.truths, old_s, new_s)

        def nri_fn(idx, old_p=old_p, new_p=new_p):
            return categorical_nri(cohort.truths[idx], old_p[idx], new_p[idx])["nri"]

        def idi_fn(idx, old_s=old_s, new_s=new_s):
            return idi(cohort.truths[idx], old_s[idx], new_s[idx])

        nri_pt, nri_lo, nri_hi = bootstrap_stat(cohort.truths, nri_fn, n_boot=1000)
        idi_pt, idi_lo, idi_hi = bootstrap_stat(cohort.truths, idi_fn, n_boot=1000)
        row = {
            "comparison": name,
            **nri,
            "nri_boot": nri_pt,
            "nri_ci_low": nri_lo,
            "nri_ci_high": nri_hi,
            "idi": idi_point,
            "idi_ci_low": idi_lo,
            "idi_ci_high": idi_hi,
            "cutpoint": 0.5,
            "n": len(cohort.truths),
            "bootstrap_n": 1000,
            "bootstrap_seed": BOOTSTRAP_SEED,
        }
        rows.append(row)
        summary[name] = row
    write_csv(TABLES / "nri_idi.csv", rows)
    write_json(TABLES / "nri_idi.json", summary)

    ai = summary["AI_vs_ExpertStack"]
    hyb = summary["low_conf_10_vs_ExpertStack"]
    zh = (
        f"相对 ExpertStack，AI 分类 NRI={ai['nri']:.3f}（事件 {ai['nri_events']:.3f}，非事件 {ai['nri_nonevents']:.3f}），"
        f"IDI={ai['idi']:.3f}（95%CI {ai['idi_ci_low']:.3f}–{ai['idi_ci_high']:.3f}）。"
        f"low_conf_10 混合策略 NRI={hyb['nri']:.3f}，IDI={hyb['idi']:.3f}。"
        f"分类 NRI 使用固定 0.5 切点，对工作点敏感，宜作补充而非唯一优劣判据。"
    )
    en = (
        f"Versus ExpertStack, AI categorical NRI={ai['nri']:.3f} "
        f"(events {ai['nri_events']:.3f}, nonevents {ai['nri_nonevents']:.3f}) and IDI={ai['idi']:.3f} "
        f"(95% CI {ai['idi_ci_low']:.3f}–{ai['idi_ci_high']:.3f}). "
        f"Low_conf_10 hybrid NRI={hyb['nri']:.3f}, IDI={hyb['idi']:.3f}. "
        f"Categorical NRI uses a fixed 0.5 cut-point and is operating-point sensitive; treat as supplementary."
    )
    write_narrative("reclassification", zh, en)
    update_manifest("W10", "ok", {"comparisons": list(summary.keys())})
    return summary


if __name__ == "__main__":
    print(run())
