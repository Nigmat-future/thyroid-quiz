"""Fig01: Ultrasound case plate for asymmetric complementarity."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from PIL import Image

from scripts.consensus_ai_viz.common import (
    AI,
    AI_LABEL,
    TEAM,
    TEAM_LABEL,
    TABLES,
    ai_ok,
    apply_plot_style,
    doctor_ok,
    ensure_dirs,
    load_cohort,
    resolve_image,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)

N_PER_CELL = 3


def _pick(
    mask: np.ndarray,
    *,
    score: np.ndarray,
    descending: bool,
    limit: int,
) -> list[int]:
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    order = np.argsort(score[idx])
    if descending:
        order = order[::-1]
    return [int(i) for i in idx[order][:limit]]


def select_cases() -> list[dict[str, Any]]:
    """Select representative cases for the four complementarity quadrants."""
    cohort = load_cohort()
    team_ok = doctor_ok(cohort.truths, cohort.team)
    a_ok = ai_ok(cohort.truths, cohort.ai)
    groups = (
        (
            "AI-only correct (malignant)",
            ~team_ok & a_ok & (cohort.truths == 1),
            cohort.ai,
            True,
        ),
        (
            "AI-only correct (benign)",
            ~team_ok & a_ok & (cohort.truths == 0),
            1.0 - cohort.ai,
            True,
        ),
        (
            "Consensus-only correct (benign)",
            team_ok & ~a_ok & (cohort.truths == 0),
            1.0 - cohort.team,
            True,
        ),
        (
            "Both wrong",
            ~team_ok & ~a_ok,
            np.abs(cohort.ai - 0.5),
            False,
        ),
    )
    rows: list[dict[str, Any]] = []
    for label, mask, score, descending in groups:
        for rank, index in enumerate(_pick(mask, score=score, descending=descending, limit=N_PER_CELL), start=1):
            rel = cohort.image_paths[index]
            path = resolve_image(rel)
            rows.append(
                {
                    "group": label,
                    "rank": rank,
                    "question_id": cohort.question_ids[index],
                    "truth": int(cohort.truths[index]),
                    "consensus": float(cohort.team[index]),
                    "ai": float(cohort.ai[index]),
                    "difficulty": cohort.difficulty[index],
                    "center": cohort.centers[index],
                    "image_rel": rel or "",
                    "image_exists": bool(path),
                    "index": index,
                    "image_path": str(path) if path else "",
                }
            )
    return rows


def _draw_cell(axis: Axes, row: dict[str, Any] | None, title: str) -> None:
    axis.set_xticks([])
    axis.set_yticks([])
    for spine in axis.spines.values():
        spine.set_visible(True)
        spine.set_linewidth(0.6)
        spine.set_color("#CCCCCC")
    if row is None:
        axis.set_facecolor("#F7F7F7")
        axis.text(0.5, 0.5, "no case", ha="center", va="center", color="#999999")
        axis.set_title(title, fontsize=6.5, color="#666666")
        return
    path = Path(row["image_path"]) if row["image_path"] else None
    if path and path.exists():
        image = np.asarray(Image.open(path).convert("L"))
        axis.imshow(image, cmap="gray", aspect="auto")
    else:
        axis.set_facecolor("#F0F0F0")
        axis.text(0.5, 0.55, "image missing", ha="center", va="center", fontsize=7, color="#888888")
    truth = "M" if row["truth"] == 1 else "B"
    axis.set_title(
        f"{title}\nqid {row['question_id']} · truth {truth}\n"
        f"{TEAM_LABEL} {row['consensus']:.2f} · {AI_LABEL} {row['ai']:.2f}",
        fontsize=5.8,
        color="#333333",
        pad=3,
    )


def run() -> dict[str, Any]:
    """Render the case-plate figure and selection table."""
    ensure_dirs()
    rows = select_cases()
    write_csv(TABLES / "fig01_case_plate_selection.csv", rows)

    apply_plot_style(plt)
    groups = (
        "AI-only correct (malignant)",
        "AI-only correct (benign)",
        "Consensus-only correct (benign)",
        "Both wrong",
    )
    fig, axes = plt.subplots(len(groups), N_PER_CELL, figsize=(8.8, 10.2))
    fig.suptitle(
        "Representative Web-2000 cases: consensus versus ThyroPADA complementarity",
        fontsize=10,
        fontweight="bold",
        y=0.995,
    )
    by_group: dict[str, list[dict[str, Any]]] = {name: [] for name in groups}
    for row in rows:
        by_group[row["group"]].append(row)
    for r, group in enumerate(groups):
        items = by_group[group]
        for c in range(N_PER_CELL):
            row = items[c] if c < len(items) else None
            short = group if c == 0 else ""
            _draw_cell(axes[r, c], row, short if c == 0 else f"#{c + 1}")
            if c == 0:
                axes[r, c].set_ylabel(group.replace(" (", "\n("), fontsize=6.5, color=TEAM if "Consensus" in group else AI)
    fig.text(
        0.01,
        0.01,
        "Team = four-reader majority consensus (not SoftMean / not learned stack). "
        "Strict scoring: consensus 0.5 abstention is never correct.",
        fontsize=5.8,
        color="#666666",
    )
    paths = save_figure(fig, "fig01_case_plate")
    plt.close(fig)

    write_narrative(
        "fig01_case_plate",
        "病例图板展示共识与 ThyroPADA 的不对称互补：AI 单独正确以恶性漏诊救回为主，"
        "共识单独正确以守住良性为主；双方皆错提供失败模式锚点。",
        "The case plate shows asymmetric complementarity: AI-only correct cases are dominated by "
        "rescued malignancies, while consensus-only correct cases mainly protect benign nodules.",
    )
    details = {
        "n_selected": len(rows),
        "with_images": sum(1 for row in rows if row["image_exists"]),
        "figures": [str(p) for p in paths],
    }
    update_manifest("fig01_case_plate", "ok", details)
    return details
