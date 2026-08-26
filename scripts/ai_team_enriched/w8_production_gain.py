"""W8: Production-physician AI gain gradient vs four experts."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from app.services.stratification import (
    classify_hospital_tier,
    classify_title_tier,
    classify_years_binary,
)
from scripts.ai_team_enriched.common import (
    ANSWERS_EXPORT,
    EXPERT_NAMES,
    STACK_SCORES,
    TABLES,
    apply_plot_style,
    ensure_dirs,
    read_csv_dicts,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def _safe_float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _load_ai_map() -> dict[str, float]:
    return {row["question_id"]: float(row["ai_bal_p1"]) for row in read_csv_dicts(STACK_SCORES)}


def _doctor_correct(score: float, truth: int) -> bool:
    if math.isclose(score, 0.5):
        return False
    pred = score > 0.5
    return pred == bool(truth)


def _ai_correct(score: float, truth: int) -> bool:
    return (score >= 0.5) == bool(truth)


def run() -> dict[str, Any]:
    """Physician-level baseline vs replace_uncertain / low_conf_10 gain on matched cases."""
    ensure_dirs()
    ai_map = _load_ai_map()
    if not ANSWERS_EXPORT.exists():
        update_manifest("W8", "partial", {"reason": "answers_export missing"})
        return {"status": "partial"}

    # tolerant read
    rows_raw: list[dict[str, str]] = []
    with ANSWERS_EXPORT.open("rb") as handle:
        raw = handle.read().replace(b"\x00", b"")
    text = raw.decode("utf-8", errors="replace")
    import csv
    from io import StringIO

    reader = csv.DictReader(StringIO(text))
    for row in reader:
        rows_raw.append(row)

    # dedupe username x question_id keep max attempt_id
    best: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows_raw:
        if row.get("task_code") not in (None, "", "fna_binary_5class") and row.get("task_code") != "fna_binary_5class":
            # keep if looks like fna or empty
            if "fna" not in (row.get("task_code") or "").lower() and "FNA" not in (row.get("task_name") or ""):
                continue
        qid = str(row.get("question_id") or "")
        user = row.get("username") or row.get("display_name") or ""
        if not qid or qid not in ai_map:
            continue
        score = _safe_float(row.get("doctor_malignancy_score"))
        truth = row.get("truth_binary")
        if score is None or truth not in {"0", "1"}:
            continue
        key = (user, qid)
        attempt = _safe_float(row.get("attempt_id")) or 0
        prev = best.get(key)
        if prev is None or attempt >= (_safe_float(prev.get("attempt_id")) or 0):
            best[key] = row

    by_user: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (user, qid), row in best.items():
        score = float(row["doctor_malignancy_score"])
        truth = int(row["truth_binary"])
        ai = ai_map[qid]
        by_user[user].append(
            {
                "question_id": qid,
                "score": score,
                "truth": truth,
                "ai": ai,
                "title": row.get("physician_title") or "",
                "years": row.get("license_years") or "",
                "hospital": row.get("work_hospital") or "",
                "career_stage": row.get("career_stage") or "",
                "display_name": row.get("display_name") or user,
            }
        )

    physician_rows: list[dict[str, Any]] = []
    for user, cases in by_user.items():
        if len(cases) < 50:
            continue
        truths = np.asarray([c["truth"] for c in cases], dtype=int)
        scores = np.asarray([c["score"] for c in cases], dtype=float)
        ai = np.asarray([c["ai"] for c in cases], dtype=float)
        base_ok = np.asarray([_doctor_correct(s, t) for s, t in zip(scores, truths, strict=True)])
        # replace uncertain
        rep_ok = base_ok.copy()
        unc = np.isclose(scores, 0.5)
        rep_ok[unc] = np.asarray([_ai_correct(a, t) for a, t in zip(ai[unc], truths[unc], strict=True)])
        # low conf 10%
        n = len(cases)
        count = int(math.ceil(n * 0.10))
        order = np.argsort(np.abs(scores - 0.5))
        selected = np.zeros(n, dtype=bool)
        selected[order[:count]] = True
        low_ok = base_ok.copy()
        low_ok[selected] = np.asarray(
            [_ai_correct(a, t) for a, t in zip(ai[selected], truths[selected], strict=True)]
        )
        title = cases[0]["title"]
        years_raw = cases[0]["years"]
        try:
            years = int(float(years_raw)) if years_raw not in ("", None) else None
        except ValueError:
            years = None
        hospital = cases[0]["hospital"]
        is_expert = cases[0]["display_name"] in EXPERT_NAMES or user in EXPERT_NAMES
        physician_rows.append(
            {
                "username": user,
                "display_name": cases[0]["display_name"],
                "n": n,
                "baseline_accuracy": float(np.mean(base_ok)),
                "replace_uncertain_accuracy": float(np.mean(rep_ok)),
                "replace_uncertain_net_gain": int(np.sum(rep_ok) - np.sum(base_ok)),
                "low_conf_10_accuracy": float(np.mean(low_ok)),
                "low_conf_10_net_gain": int(np.sum(low_ok) - np.sum(base_ok)),
                "title_tier": classify_title_tier(title, cases[0]["career_stage"], years),
                "years_bin": classify_years_binary(years),
                "hospital_tier": classify_hospital_tier(hospital),
                "is_web2000_expert": int(is_expert),
            }
        )

    write_csv(TABLES / "production_physician_ai_gain.csv", physician_rows)

    strata_rows: list[dict[str, Any]] = []
    for key in ("title_tier", "years_bin", "hospital_tier"):
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in physician_rows:
            groups[str(row[key])].append(row)
        for g, items in sorted(groups.items()):
            strata_rows.append(
                {
                    "stratum_type": key,
                    "stratum": g,
                    "n_physicians": len(items),
                    "mean_baseline_acc": float(np.mean([r["baseline_accuracy"] for r in items])),
                    "mean_replace_uncertain_net": float(
                        np.mean([r["replace_uncertain_net_gain"] for r in items])
                    ),
                    "mean_low_conf_10_net": float(np.mean([r["low_conf_10_net_gain"] for r in items])),
                    "median_replace_uncertain_net": float(
                        np.median([r["replace_uncertain_net_gain"] for r in items])
                    ),
                }
            )
    write_csv(TABLES / "gain_gradient_by_stratum.csv", strata_rows)

    apply_plot_style(plt)
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.4), constrained_layout=True)
    if physician_rows:
        base = [r["baseline_accuracy"] for r in physician_rows]
        net = [r["replace_uncertain_net_gain"] for r in physician_rows]
        axes[0].scatter(base, net, s=22, color="#4C72B0", alpha=0.85)
        axes[0].axhline(0, color="#999", lw=0.8)
        axes[0].set_xlabel("Baseline strict accuracy")
        axes[0].set_ylabel("Net gain: replace uncertain with AI")
        axes[0].set_title("Gain vs baseline (production physicians)")
        # title tier bars (English labels for portable fonts)
        title_map = {"初级": "Junior", "中级": "Mid", "高级": "Senior", "未知": "Unknown"}
        title_rows = [r for r in strata_rows if r["stratum_type"] == "title_tier"]
        axes[1].bar(
            [title_map.get(r["stratum"], r["stratum"]) for r in title_rows],
            [r["mean_replace_uncertain_net"] for r in title_rows],
            color="#E69F00",
        )
        axes[1].set_ylabel("Mean net gain (replace uncertain)")
        axes[1].set_title("By title tier")
        axes[1].tick_params(axis="x", rotation=20)
    fig.suptitle("W8 Deployment gradient: weaker baselines gain more from AI", fontsize=9)
    paths = save_figure(fig, "fig_gain_gradient")
    plt.close(fig)

    n_phys = len(physician_rows)
    mean_net = float(np.mean([r["replace_uncertain_net_gain"] for r in physician_rows])) if physician_rows else None
    corr = None
    mean_low = None
    if physician_rows:
        corr = float(
            np.corrcoef(
                [r["baseline_accuracy"] for r in physician_rows],
                [r["replace_uncertain_net_gain"] for r in physician_rows],
            )[0, 1]
        )
        mean_low = float(np.mean([r["low_conf_10_net_gain"] for r in physician_rows]))
    # Per-100-answer net for fairer comparison across unequal volumes
    per100 = [
        100 * r["replace_uncertain_net_gain"] / r["n"] for r in physician_rows if r["n"]
    ]
    mean_per100 = float(np.mean(per100)) if per100 else None
    corr_per100 = None
    if physician_rows and per100:
        corr_per100 = float(
            np.corrcoef(
                [r["baseline_accuracy"] for r in physician_rows],
                per100,
            )[0, 1]
        )
    zh = (
        f"在 answers_export 与 Web-2000 AI 分匹配、且答题≥50 的医生中（n={n_phys}），"
        f"用 AI 替换“不确定”的人均净增益约 {mean_net:.1f} 例（约 {mean_per100:.1f}/100 题）；"
        f"同策略下 low_conf_10 人均净增益约 {mean_low:.1f} 例。"
        f"基线准确率与绝对净增益 r≈{corr:.2f}，与每百题净增益 r≈{corr_per100:.2f}。"
        f"与 ExpertStack 仅 10% 窄路由净正对照：生产单读者从“不确定替代”获得的绝对收益远大于团队级窄路由。"
        f"部署含义：单读者不确定替代是主收益场景；专家团只需窄带宽第二意见。"
    )
    en = (
        f"Among production physicians matched to Web-2000 AI scores with ≥50 answers (n={n_phys}), "
        f"mean net gain from replacing uncertain answers with AI is ≈{mean_net:.1f} cases "
        f"(≈{mean_per100:.1f} per 100 answers); mean low_conf_10 net gain is ≈{mean_low:.1f}. "
        f"Correlation of baseline accuracy with absolute net gain is r≈{corr:.2f}, "
        f"and with per-100-answer net gain r≈{corr_per100:.2f}. "
        f"Compared with ExpertStack’s narrow 10% route, single-reader uncertain substitution yields far larger absolute gains. "
        f"Deployment: prioritise uncertain-case substitution for individual readers; keep expert-team AI as narrow second opinion."
    )
    write_narrative("deployment_gradient", zh, en)
    details = {
        "n_physicians": n_phys,
        "mean_replace_uncertain_net": mean_net,
        "corr_baseline_vs_net": corr,
        "figures": [str(p) for p in paths],
    }
    update_manifest("W8", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
