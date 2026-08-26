"""W1: Error typology and asymmetric complementarity (AI vs Expert team)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.ai_team_enriched.common import (
    AI_DOCTOR_CASE,
    EXPERT_NAMES,
    TABLES,
    ai_ok,
    apply_plot_style,
    doctor_ok,
    ensure_dirs,
    load_cohort,
    read_csv_dicts,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def _quadrant(team_ok: bool, ai_correct: bool) -> str:
    if team_ok and ai_correct:
        return "both"
    if team_ok and not ai_correct:
        return "team_only"
    if (not team_ok) and ai_correct:
        return "ai_only"
    return "neither"


def compute_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build case-level typology rows for ExpertStack and individual readers."""
    cohort = load_cohort()
    rows: list[dict[str, Any]] = []
    # Expert stack
    t_ok = doctor_ok(cohort.truths, cohort.team)
    a_ok = ai_ok(cohort.truths, cohort.ai)
    for i, qid in enumerate(cohort.question_ids):
        q = _quadrant(bool(t_ok[i]), bool(a_ok[i]))
        rows.append(
            {
                "reader": "ExpertStack",
                "question_id": qid,
                "truth": int(cohort.truths[i]),
                "difficulty": cohort.difficulty[i],
                "quadrant": q,
                "center": cohort.centers[i],
                "feedback": int(cohort.feedback[i]),
            }
        )

    # Individual experts from lift CSV when available
    if AI_DOCTOR_CASE.exists():
        for row in read_csv_dicts(AI_DOCTOR_CASE):
            if row["reader"] not in EXPERT_NAMES:
                continue
            d_ok = row["doctor_correct"] == "1"
            a_correct = row["ai_correct"] == "1"
            rows.append(
                {
                    "reader": row["reader"],
                    "question_id": row["question_id"],
                    "truth": int(row["truth"]),
                    "difficulty": row["difficulty"],
                    "quadrant": _quadrant(d_ok, a_correct),
                    "center": row.get("source_center", ""),
                    "feedback": int(row.get("image_feedback", "0") in {"1", "true", "True"}),
                }
            )
    else:
        for j, name in enumerate(EXPERT_NAMES):
            d_ok = doctor_ok(cohort.truths, cohort.experts[:, j])
            for i, qid in enumerate(cohort.question_ids):
                rows.append(
                    {
                        "reader": name,
                        "question_id": qid,
                        "truth": int(cohort.truths[i]),
                        "difficulty": cohort.difficulty[i],
                        "quadrant": _quadrant(bool(d_ok[i]), bool(a_ok[i])),
                        "center": cohort.centers[i],
                        "feedback": int(cohort.feedback[i]),
                    }
                )

    summary: list[dict[str, Any]] = []
    readers = sorted({row["reader"] for row in rows}, key=lambda r: (r != "ExpertStack", r))
    for reader in readers:
        subset = [row for row in rows if row["reader"] == reader]
        for truth in (0, 1, "all"):
            block = subset if truth == "all" else [row for row in subset if row["truth"] == truth]
            for difficulty in ("all", "easy", "mid", "hard"):
                part = (
                    block
                    if difficulty == "all"
                    else [row for row in block if row["difficulty"] == difficulty]
                )
                counts = Counter(row["quadrant"] for row in part)
                n = len(part)
                summary.append(
                    {
                        "reader": reader,
                        "truth": truth if truth != "all" else "all",
                        "difficulty": difficulty,
                        "n": n,
                        "both": counts.get("both", 0),
                        "team_only": counts.get("team_only", 0),
                        "ai_only": counts.get("ai_only", 0),
                        "neither": counts.get("neither", 0),
                        "ai_only_rate": counts.get("ai_only", 0) / n if n else None,
                        "team_only_rate": counts.get("team_only", 0) / n if n else None,
                    }
                )
    return rows, summary


def rescue_harm_by_truth() -> list[dict[str, Any]]:
    """Decompose discordance into malignant rescue vs benign protection roles."""
    _, summary = compute_rows()
    out: list[dict[str, Any]] = []
    for reader in sorted({row["reader"] for row in summary}):
        mal = next(
            r
            for r in summary
            if r["reader"] == reader and r["truth"] == 1 and r["difficulty"] == "all"
        )
        ben = next(
            r
            for r in summary
            if r["reader"] == reader and r["truth"] == 0 and r["difficulty"] == "all"
        )
        out.append(
            {
                "reader": reader,
                "malignant_n": mal["n"],
                "malignant_ai_only": mal["ai_only"],
                "malignant_team_only": mal["team_only"],
                "benign_n": ben["n"],
                "benign_ai_only": ben["ai_only"],
                "benign_team_only": ben["team_only"],
                "role_ai": "malignant_rescue_dominant"
                if mal["ai_only"] >= ben["ai_only"]
                else "benign_rescue_dominant",
                "role_team": "benign_protection_dominant"
                if ben["team_only"] >= mal["team_only"]
                else "malignant_protection_dominant",
            }
        )
    return out


def plot_asymmetric(summary: list[dict[str, Any]]) -> tuple[Path, Path, Path]:
    """Bar figure: AI-only vs team-only by truth for ExpertStack."""
    apply_plot_style(plt)
    stack = [
        row
        for row in summary
        if row["reader"] == "ExpertStack" and row["difficulty"] == "all" and row["truth"] in (0, 1)
    ]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.2), constrained_layout=True)
    labels = ["Benign\n(truth=0)", "Malignant\n(truth=1)"]
    ai_only = [next(r["ai_only"] for r in stack if r["truth"] == t) for t in (0, 1)]
    team_only = [next(r["team_only"] for r in stack if r["truth"] == t) for t in (0, 1)]
    x = np.arange(2)
    width = 0.36
    axes[0].bar(x - width / 2, ai_only, width, color="#C44E52", label="AI-only correct")
    axes[0].bar(x + width / 2, team_only, width, color="#4C72B0", label="Team-only correct")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(labels)
    axes[0].set_ylabel("Discordant correct cases")
    axes[0].set_title("Asymmetric complementarity (ExpertStack)")
    axes[0].legend(fontsize=7)
    for i, (a, t) in enumerate(zip(ai_only, team_only, strict=True)):
        axes[0].text(i - width / 2, a + 3, str(a), ha="center", fontsize=7)
        axes[0].text(i + width / 2, t + 3, str(t), ha="center", fontsize=7)

    # Difficulty for AI-only share among discordant
    hard = [
        row
        for row in summary
        if row["reader"] == "ExpertStack" and row["truth"] == "all" and row["difficulty"] in ("easy", "mid", "hard")
    ]
    order = {"easy": 0, "mid": 1, "hard": 2}
    hard = sorted(hard, key=lambda r: order[r["difficulty"]])
    names = [r["difficulty"] for r in hard]
    ai_r = [r["ai_only"] for r in hard]
    team_r = [r["team_only"] for r in hard]
    y = np.arange(len(names))
    axes[1].hlines(y, np.minimum(ai_r, team_r), np.maximum(ai_r, team_r), color="#B0B0B0", lw=1.2)
    axes[1].scatter(ai_r, y, color="#C44E52", s=40, label="AI-only", zorder=3)
    axes[1].scatter(team_r, y, color="#4C72B0", s=40, label="Team-only", zorder=3)
    axes[1].set_yticks(y)
    axes[1].set_yticklabels(names)
    axes[1].set_xlabel("Discordant correct counts")
    axes[1].set_title("Where discordance concentrates")
    axes[1].legend(fontsize=7)
    fig.suptitle("W1 Asymmetric complementarity: AI rescues cancers; team protects benigns", fontsize=9)
    return save_figure(fig, "fig_asymmetric_complementarity")


def run() -> dict[str, Any]:
    """Execute W1 analyses and write tables, figure, and narrative."""
    ensure_dirs()
    case_rows, summary = compute_rows()
    rescue_rows = rescue_harm_by_truth()
    write_csv(
        TABLES / "error_typology_asymmetric_complementarity.csv",
        summary,
    )
    write_csv(TABLES / "rescue_harm_by_truth.csv", rescue_rows)
    # compact case dump for stack only (full 4 readers is large but useful)
    stack_cases = [row for row in case_rows if row["reader"] == "ExpertStack"]
    write_csv(TABLES / "error_typology_stack_cases.csv", stack_cases)
    paths = plot_asymmetric(summary)
    plt.close("all")

    stack_all = next(
        r
        for r in summary
        if r["reader"] == "ExpertStack" and r["truth"] == "all" and r["difficulty"] == "all"
    )
    stack_mal = next(
        r for r in summary if r["reader"] == "ExpertStack" and r["truth"] == 1 and r["difficulty"] == "all"
    )
    stack_ben = next(
        r for r in summary if r["reader"] == "ExpertStack" and r["truth"] == 0 and r["difficulty"] == "all"
    )
    zh = (
        f"在 Web-2000 配对队列上，ExpertStack 与 ThyroPADA 的不一致正确并不对称："
        f"AI-only 正确 {stack_all['ai_only']} 例中恶性 {stack_mal['ai_only']}、良性 {stack_ben['ai_only']}；"
        f"Team-only 正确 {stack_all['team_only']} 例中恶性 {stack_mal['team_only']}、良性 {stack_ben['team_only']}。"
        f"因此 AI 主要补的是恶性漏诊，专家团主要守的是良性过呼；全量用 AI 替换团队会抹掉大量良性保护。"
    )
    en = (
        f"On the paired Web-2000 cohort, discordant correct answers between ExpertStack and ThyroPADA are asymmetric: "
        f"among {stack_all['ai_only']} AI-only correct cases, {stack_mal['ai_only']} are malignant and {stack_ben['ai_only']} benign; "
        f"among {stack_all['team_only']} team-only correct cases, {stack_mal['team_only']} are malignant and {stack_ben['team_only']} benign. "
        f"AI therefore mainly recovers missed cancers, while the expert team mainly protects benign cases from over-call; "
        f"blanket AI substitution erodes that benign protection."
    )
    write_narrative("asymmetric_complementarity", zh, en)
    details = {
        "n_stack": stack_all["n"],
        "quadrants_stack": {
            "both": stack_all["both"],
            "team_only": stack_all["team_only"],
            "ai_only": stack_all["ai_only"],
            "neither": stack_all["neither"],
        },
        "figures": [str(p) for p in paths],
    }
    update_manifest("W1", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
