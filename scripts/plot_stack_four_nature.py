# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "numpy", "matplotlib", "scikit-learn"]
# ///
"""Nature-style figures: four-physician stacking strategies vs AI."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib as mpl
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.gridspec import GridSpec
from sklearn.metrics import roc_curve as sk_roc_curve

ROOT = Path(__file__).resolve().parents[1]
SCORES = ROOT / ".tmp" / "stack_four_ai_scores.csv"
METRICS = ROOT / ".tmp" / "stack_four_metrics.json"
OUT_DIR = ROOT / "output" / "stack_four_nature"

NATURE_COLORS = [
    "#4C72B0",
    "#DD8452",
    "#55A868",
    "#C44E52",
    "#8172B3",
    "#937860",
    "#DA8BC3",
    "#8C8C8C",
    "#CCB974",
    "#64B5CD",
]

INDIVIDUALS = ["Ind_赵华", "Ind_霍媛媛", "Ind_袁莉", "Ind_范萍"]
STACKING = ["SoftMean", "SoftMedian", "MajVote5", "BinMaj", "MaxConf", "TrimMean", "Unanimous"]
DISPLAY = {
    "Ind_赵华": "Zhao",
    "Ind_霍媛媛": "Huo",
    "Ind_袁莉": "Yuan",
    "Ind_范萍": "Fan",
    "SoftMean": "Soft mean",
    "SoftMedian": "Soft median",
    "MajVote5": "Majority (5-class)",
    "BinMaj": "Binary majority",
    "MaxConf": "Max confidence",
    "TrimMean": "Trimmed mean",
    "Unanimous": "Unanimous",
    "StackBest": "Stack-best",
    "AI_bal_gbm45": "ThyroPADA",
    "AI_model61": "AI model61",
    "OracleBest": "Oracle (upper bound)",
}
SCORE_COL = {
    "Ind_赵华": "s_赵华",
    "Ind_霍媛媛": "s_霍媛媛",
    "Ind_袁莉": "s_袁莉",
    "Ind_范萍": "s_范萍",
    "SoftMean": "SoftMean",
    "SoftMedian": "SoftMedian",
    "MajVote5": "MajVote5",
    "BinMaj": "BinMaj",
    "MaxConf": "MaxConf",
    "TrimMean": "TrimMean",
    "Unanimous": "Unanimous",
    "OracleBest": "OracleBest",
    "AI_bal_gbm45": "ai_bal_p1",
    "AI_model61": "ai_m61_p1",
}


def setup_nature_style() -> None:
    cjk = "Microsoft YaHei"
    for candidate in ("Microsoft YaHei", "SimHei", "Arial Unicode MS", "Noto Sans CJK SC"):
        if any(candidate.lower() in f.name.lower() for f in fm.fontManager.ttflist):
            cjk = candidate
            break
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": [cjk, "Arial", "Helvetica", "DejaVu Sans"],
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 7,
            "axes.labelsize": 7,
            "axes.titlesize": 8,
            "legend.fontsize": 5.5,
            "xtick.labelsize": 6,
            "ytick.labelsize": 6,
            "axes.linewidth": 0.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "axes.unicode_minus": False,
            "figure.dpi": 150,
            "savefig.dpi": 600,
        }
    )


def save_pub(fig: plt.Figure, stem: Path) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for ext in (".png", ".pdf", ".svg"):
        fig.savefig(stem.with_suffix(ext), bbox_inches="tight", facecolor="white")
    print(f"saved {stem.name}.png/.pdf/.svg")


def label(name: str) -> str:
    return DISPLAY.get(name, name)


def load_data() -> tuple[pd.DataFrame, dict]:
    if not SCORES.exists() or not METRICS.exists():
        raise SystemExit("先运行 python scripts/stack_four_vs_ai.py")
    df = pd.read_csv(SCORES)
    meta = json.loads(METRICS.read_text(encoding="utf-8"))
    return df, meta


def roc_xy(y: np.ndarray, scores: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    fpr, tpr, _ = sk_roc_curve(y, scores)
    # auc from metrics preferred later
    from sklearn.metrics import auc as sk_auc

    return fpr, tpr, float(sk_auc(fpr, tpr))


def fig1_roc(df: pd.DataFrame, meta: dict) -> None:
    setup_nature_style()
    y = df["truth"].to_numpy(dtype=int)
    metrics = meta["metrics"]
    stack_best = meta["stack_best"]

    fig = plt.figure(figsize=(7.2, 3.8))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.05, 1.0], wspace=0.18)
    ax = fig.add_subplot(gs[0, 0])
    ax_leg = fig.add_subplot(gs[0, 1])
    ax_leg.axis("off")

    ax.plot([0, 1], [0, 1], linestyle=(0, (4, 3)), color="#B0B0B0", linewidth=0.7, zorder=0)

    legend_rows: list[tuple[str, str, float]] = []

    # individuals — pale
    for i, name in enumerate(INDIVIDUALS):
        col = SCORE_COL[name]
        fpr, tpr, _ = roc_xy(y, df[col].to_numpy())
        color = NATURE_COLORS[i]
        ax.plot(fpr, tpr, "-", color=color, linewidth=0.8, alpha=0.35, zorder=1)
        legend_rows.append(("ind", label(name), metrics[name]["auc"]))

    # stacking
    for i, name in enumerate(STACKING):
        col = SCORE_COL[name]
        fpr, tpr, _ = roc_xy(y, df[col].to_numpy())
        lw = 1.6 if name == stack_best else 1.0
        ax.plot(
            fpr,
            tpr,
            "-",
            color=NATURE_COLORS[(i + 4) % len(NATURE_COLORS)],
            linewidth=lw,
            alpha=0.95,
            zorder=3,
        )
        legend_rows.append(("stack", label(name), metrics[name]["auc"]))

    # AI
    fpr, tpr, _ = roc_xy(y, df["ai_bal_p1"].to_numpy())
    ax.plot(fpr, tpr, "-", color="#C44E52", linewidth=2.0, zorder=5)
    legend_rows.append(("ai", label("AI_bal_gbm45"), metrics["AI_bal_gbm45"]["auc"]))

    fpr, tpr, _ = roc_xy(y, df["ai_m61_p1"].to_numpy())
    ax.plot(fpr, tpr, "--", color="#8C8C8C", linewidth=1.2, zorder=4)
    legend_rows.append(("ai", label("AI_model61"), metrics["AI_model61"]["auc"]))

    # Oracle
    fpr, tpr, _ = roc_xy(y, df["OracleBest"].to_numpy())
    ax.plot(fpr, tpr, ":", color="#555555", linewidth=1.0, zorder=2)
    legend_rows.append(("oracle", label("OracleBest"), metrics["OracleBest"]["auc"]))

    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("False positive rate (1 − specificity)")
    ax.set_ylabel("True positive rate (sensitivity)")
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_aspect("equal", adjustable="box")
    ax.set_title("ROC: stacked readers vs AI", loc="left", fontsize=8)

    # legend panel
    y0 = 0.98
    dy = 0.055
    ax_leg.text(0.02, y0, "Method (AUC)", fontsize=6.5, fontweight="bold", va="top")
    y0 -= dy
    color_map = {
        "Zhao": NATURE_COLORS[0],
        "Huo": NATURE_COLORS[1],
        "Yuan": NATURE_COLORS[2],
        "Fan": NATURE_COLORS[3],
    }
    for kind, name, auc in legend_rows:
        if kind == "ind":
            c = color_map.get(name, "#888")
            ax_leg.plot([0.02, 0.10], [y0, y0], color=c, lw=0.8, alpha=0.45)
        elif kind == "stack":
            ax_leg.plot([0.02, 0.10], [y0, y0], color="#4C72B0", lw=1.2)
        elif name == "ThyroPADA":
            ax_leg.plot([0.02, 0.10], [y0, y0], color="#C44E52", lw=2.0)
        elif name.startswith("AI model"):
            ax_leg.plot([0.02, 0.10], [y0, y0], color="#8C8C8C", lw=1.2, ls="--")
        else:
            ax_leg.plot([0.02, 0.10], [y0, y0], color="#555", lw=1.0, ls=":")
        mark = " *" if name == label(stack_best) else ""
        ax_leg.text(
            0.12,
            y0,
            f"{name}{mark}  {auc:.3f}",
            va="center",
            fontsize=5.2,
        )
        y0 -= dy
    ax_leg.text(
        0.02,
        0.02,
        "* Stack-best by AUC among deployable stacking\n"
        "Oracle peeks at labels (not deployable)\n"
        "Four readers = one stacked unit (non-independent)",
        fontsize=4.8,
        color="#555555",
        va="bottom",
    )
    ax_leg.set_xlim(0, 1)
    ax_leg.set_ylim(0, 1)

    save_pub(fig, OUT_DIR / "fig1_roc")
    plt.close(fig)


def fig2_bars(meta: dict) -> None:
    setup_nature_style()
    metrics = meta["metrics"]
    names = INDIVIDUALS + STACKING + ["AI_bal_gbm45", "AI_model61"]
    keys = ["auc", "accuracy", "sensitivity", "specificity"]
    titles = ["AUC", "Accuracy", "Sensitivity", "Specificity"]

    fig, axes = plt.subplots(2, 2, figsize=(7.2, 5.0))
    x = np.arange(len(names))
    for ax, key, title in zip(axes.ravel(), keys, titles, strict=True):
        vals = [metrics[n][key] or 0 for n in names]
        colors = []
        for n in names:
            if n.startswith("Ind_"):
                colors.append("#A0AEC0")
            elif n.startswith("AI_bal"):
                colors.append("#C44E52")
            elif n.startswith("AI_model"):
                colors.append("#8C8C8C")
            elif n == meta["stack_best"]:
                colors.append("#4C72B0")
            else:
                colors.append("#70A1C9")
        ax.bar(x, vals, color=colors, width=0.72, edgecolor="none")
        ax.set_ylabel(title)
        ax.set_ylim(0, 1.05)
        ax.set_xticks(x)
        ax.set_xticklabels([label(n) for n in names], rotation=55, ha="right", fontsize=5)
        ax.axhline(0.5, color="#DDDDDD", lw=0.5, zorder=0)
    fig.suptitle("Operating metrics at score threshold 0.5 (FNA direction for discrete)", fontsize=8, y=0.995)
    fig.tight_layout()
    save_pub(fig, OUT_DIR / "fig2_metric_bars")
    plt.close(fig)


def fig3_lollipop(meta: dict) -> None:
    setup_nature_style()
    metrics = meta["metrics"]
    names = INDIVIDUALS + STACKING + ["StackBest", "AI_bal_gbm45", "AI_model61", "OracleBest"]
    # unique order by AUC desc (StackBest duplicates source — keep once as alias row)
    rows = []
    seen = set()
    for n in names:
        if n == "StackBest":
            src = metrics["StackBest"].get("source", meta["stack_best"])
            display = f"Stack-best ({label(src)})"
            key = "StackBest"
        else:
            display = label(n)
            key = n
        if key in seen and key != "StackBest":
            continue
        seen.add(key)
        rows.append((display, metrics[n]["auc"] or 0, n))
    rows.sort(key=lambda r: r[1])

    fig, ax = plt.subplots(figsize=(3.5, 4.8))
    y = np.arange(len(rows))
    for i, (disp, auc, raw) in enumerate(rows):
        if raw.startswith("AI_bal"):
            c = "#C44E52"
        elif raw.startswith("AI_model") or raw == "OracleBest":
            c = "#8C8C8C"
        elif raw == "StackBest" or raw == meta["stack_best"]:
            c = "#4C72B0"
        elif raw.startswith("Ind_"):
            c = "#A0AEC0"
        else:
            c = "#70A1C9"
        ax.hlines(i, 0.5, auc, color=c, lw=1.0)
        ax.plot(auc, i, "o", color=c, ms=4.5)
        ax.text(auc + 0.008, i, f"{auc:.3f}", va="center", fontsize=5.2, color="#333")
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=6)
    ax.set_xlabel("AUC")
    ax.set_xlim(0.5, 1.02)
    ax.set_title("AUC ranking", loc="left", fontsize=8)
    fig.tight_layout()
    save_pub(fig, OUT_DIR / "fig3_auc_lollipop")
    plt.close(fig)


def fig4_operating_points(meta: dict) -> None:
    setup_nature_style()
    metrics = meta["metrics"]
    names = INDIVIDUALS + STACKING + ["AI_bal_gbm45", "AI_model61"]
    fig, ax = plt.subplots(figsize=(3.6, 3.6))
    for n in names:
        m = metrics[n]
        sens = m["sensitivity"] or 0
        spec = m["specificity"] or 0
        ppv = m["ppv"] or 0.2
        if n.startswith("AI_bal"):
            c, ms, z = "#C44E52", 55, 5
        elif n.startswith("AI_model"):
            c, ms, z = "#8C8C8C", 40, 4
        elif n.startswith("Ind_"):
            c, ms, z = "#A0AEC0", 28, 2
        elif n == meta["stack_best"]:
            c, ms, z = "#4C72B0", 50, 5
        else:
            c, ms, z = "#70A1C9", 36, 3
        ax.scatter(spec, sens, s=30 + 120 * ppv, c=c, alpha=0.85, edgecolors="white", linewidths=0.4, zorder=z)
        ax.annotate(label(n), (spec, sens), textcoords="offset points", xytext=(3, 3), fontsize=4.8, color="#333")
    ax.set_xlabel("Specificity")
    ax.set_ylabel("Sensitivity")
    ax.set_xlim(0.55, 1.02)
    ax.set_ylim(0.55, 1.02)
    ax.set_aspect("equal", adjustable="box")
    ax.set_title("Sensitivity–specificity (marker ∝ PPV)", loc="left", fontsize=8)
    fig.tight_layout()
    save_pub(fig, OUT_DIR / "fig4_operating_scatter")
    plt.close(fig)


def fig5_heatmap(df: pd.DataFrame) -> None:
    setup_nature_style()
    cols = [
        "s_赵华",
        "s_霍媛媛",
        "s_袁莉",
        "s_范萍",
        "SoftMean",
        "SoftMedian",
        "MajVote5",
        "BinMaj",
        "MaxConf",
        "TrimMean",
        "Unanimous",
        "ai_bal_p1",
        "ai_m61_p1",
    ]
    labels = [
        "Zhao",
        "Huo",
        "Yuan",
        "Fan",
        "Soft mean",
        "Soft median",
        "Maj5",
        "BinMaj",
        "MaxConf",
        "Trim",
        "Unan.",
        "ThyroPADA",
        "AI m61",
    ]
    mat = df[cols].to_numpy(dtype=float)
    # Spearman via rank corr
    ranks = np.apply_along_axis(lambda a: pd.Series(a).rank().to_numpy(), 0, mat)
    corr = np.corrcoef(ranks, rowvar=False)

    fig, ax = plt.subplots(figsize=(4.8, 4.2))
    im = ax.imshow(corr, vmin=0.5, vmax=1.0, cmap="YlGnBu")
    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=55, ha="right", fontsize=5.5)
    ax.set_yticklabels(labels, fontsize=5.5)
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, f"{corr[i, j]:.2f}", ha="center", va="center", fontsize=4.2, color="#222")
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.ax.tick_params(labelsize=5.5)
    cbar.set_label("Spearman ρ", fontsize=6)
    ax.set_title("Score concordance across strategies", loc="left", fontsize=8)
    # show spines for heatmap
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_linewidth(0.4)
    fig.tight_layout()
    save_pub(fig, OUT_DIR / "fig5_strategy_heatmap")
    plt.close(fig)


def fig6_table(meta: dict) -> None:
    setup_nature_style()
    metrics = meta["metrics"]
    names = INDIVIDUALS + STACKING + ["StackBest", "AI_bal_gbm45", "AI_model61", "OracleBest"]
    headers = ["Method", "n", "Acc", "AUC", "Sens", "Spec", "PPV", "NPV"]
    cell_text = []
    for n in names:
        m = metrics[n]
        disp = label(n)
        if n == "StackBest":
            disp = f"Stack-best ({label(m.get('source', meta['stack_best']))})"
        def fmt(v, pct=False):
            if v is None:
                return "—"
            return f"{100 * v:.1f}" if pct else f"{v:.3f}"
        cell_text.append(
            [
                disp,
                str(m["n"]),
                fmt(m["accuracy"], True),
                fmt(m["auc"]),
                fmt(m["sensitivity"], True),
                fmt(m["specificity"], True),
                fmt(m["ppv"], True),
                fmt(m["npv"], True),
            ]
        )

    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    ax.axis("off")
    table = ax.table(
        cellText=cell_text,
        colLabels=headers,
        loc="center",
        cellLoc="center",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(5.5)
    table.scale(1.0, 1.25)
    for (r, c), cell in table.get_celld().items():
        cell.set_linewidth(0.4)
        cell.set_edgecolor("#CCCCCC")
        if r == 0:
            cell.set_facecolor("#F2F4F7")
            cell.set_text_props(fontweight="bold")
        elif cell_text[r - 1][0] == "ThyroPADA":
            cell.set_facecolor("#FCEEEE")
        elif cell_text[r - 1][0].startswith("Stack-best"):
            cell.set_facecolor("#EEF3FA")
        if c == 0:
            cell.set_text_props(ha="left")
    ax.set_title(
        "Diagnostic metrics (n=2000; Acc/Sens/Spec/PPV/NPV in %; threshold 0.5)",
        loc="left",
        fontsize=8,
        pad=8,
    )
    fig.text(
        0.01,
        0.02,
        "Four physicians analysed as one stacked reader unit (non-independent). "
        "OracleBest peeks at labels. AI models: ThyroPADA vs model61.",
        fontsize=5,
        color="#555555",
    )
    save_pub(fig, OUT_DIR / "fig6_metrics_table")
    plt.close(fig)


def fig_main(df: pd.DataFrame, meta: dict) -> None:
    """Compact 2x2 composite for main text."""
    setup_nature_style()
    y = df["truth"].to_numpy(dtype=int)
    metrics = meta["metrics"]
    stack_best = meta["stack_best"]

    fig = plt.figure(figsize=(7.2, 6.2))
    gs = GridSpec(2, 2, figure=fig, hspace=0.32, wspace=0.28)

    # A ROC
    ax = fig.add_subplot(gs[0, 0])
    ax.plot([0, 1], [0, 1], ls=(0, (4, 3)), color="#B0B0B0", lw=0.7)
    for i, name in enumerate(INDIVIDUALS):
        fpr, tpr, _ = roc_xy(y, df[SCORE_COL[name]].to_numpy())
        ax.plot(fpr, tpr, color=NATURE_COLORS[i], lw=0.7, alpha=0.3)
    for i, name in enumerate(STACKING):
        fpr, tpr, _ = roc_xy(y, df[SCORE_COL[name]].to_numpy())
        ax.plot(
            fpr,
            tpr,
            color=NATURE_COLORS[(i + 4) % len(NATURE_COLORS)],
            lw=1.4 if name == stack_best else 0.9,
            alpha=0.9,
        )
    fpr, tpr, _ = roc_xy(y, df["ai_bal_p1"].to_numpy())
    ax.plot(fpr, tpr, color="#C44E52", lw=1.8, label=f"ThyroPADA ({metrics['AI_bal_gbm45']['auc']:.3f})")
    fpr, tpr, _ = roc_xy(y, df["ai_m61_p1"].to_numpy())
    ax.plot(fpr, tpr, color="#8C8C8C", lw=1.0, ls="--", label=f"AI m61 ({metrics['AI_model61']['auc']:.3f})")
    fpr, tpr, _ = roc_xy(y, df[SCORE_COL[stack_best]].to_numpy())
    ax.plot(
        fpr,
        tpr,
        color="#4C72B0",
        lw=1.5,
        label=f"Stack-best ({metrics[stack_best]['auc']:.3f})",
    )
    ax.set_xlabel("FPR")
    ax.set_ylabel("TPR")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal", adjustable="box")
    ax.legend(loc="lower right", fontsize=5)
    ax.set_title("a  ROC", loc="left", fontsize=8)

    # B AUC bars subset
    ax = fig.add_subplot(gs[0, 1])
    names = [stack_best, "AI_bal_gbm45", "AI_model61"] + INDIVIDUALS
    vals = [metrics[n]["auc"] for n in names]
    colors = ["#4C72B0", "#C44E52", "#8C8C8C"] + ["#A0AEC0"] * 4
    ax.barh(range(len(names)), vals, color=colors, height=0.7)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels([label(n) if n != stack_best else f"Stack-best ({label(n)})" for n in names], fontsize=6)
    ax.set_xlabel("AUC")
    ax.set_xlim(0.85, 1.0)
    ax.set_title("b  AUC (focus)", loc="left", fontsize=8)

    # C operating
    ax = fig.add_subplot(gs[1, 0])
    for n in INDIVIDUALS + STACKING + ["AI_bal_gbm45", "AI_model61"]:
        m = metrics[n]
        c = (
            "#C44E52"
            if n.startswith("AI_bal")
            else "#8C8C8C"
            if n.startswith("AI_model")
            else "#4C72B0"
            if n == stack_best
            else "#A0AEC0"
            if n.startswith("Ind_")
            else "#70A1C9"
        )
        ax.scatter(m["specificity"], m["sensitivity"], c=c, s=28, alpha=0.85)
    ax.set_xlabel("Specificity")
    ax.set_ylabel("Sensitivity")
    ax.set_title("c  Operating points", loc="left", fontsize=8)

    # D heatmap small
    ax = fig.add_subplot(gs[1, 1])
    cols = ["s_赵华", "s_袁莉", "SoftMean", "MajVote5", "ai_bal_p1"]
    labs = ["Zhao", "Yuan", "SoftMean", "Maj5", "ThyroPADA"]
    ranks = np.apply_along_axis(lambda a: pd.Series(a).rank().to_numpy(), 0, df[cols].to_numpy())
    corr = np.corrcoef(ranks, rowvar=False)
    im = ax.imshow(corr, vmin=0.6, vmax=1.0, cmap="YlGnBu")
    ax.set_xticks(range(len(labs)))
    ax.set_yticks(range(len(labs)))
    ax.set_xticklabels(labs, rotation=40, ha="right", fontsize=5.5)
    ax.set_yticklabels(labs, fontsize=5.5)
    for i in range(len(labs)):
        for j in range(len(labs)):
            ax.text(j, i, f"{corr[i, j]:.2f}", ha="center", va="center", fontsize=5)
    ax.set_title("d  Concordance (Spearman)", loc="left", fontsize=8)
    fig.colorbar(im, ax=ax, fraction=0.05, pad=0.02)

    fig.suptitle(
        "Stacked four-physician unit vs ThyroPADA on Web-2000",
        fontsize=9,
        y=0.995,
    )
    save_pub(fig, OUT_DIR / "fig_main")
    plt.close(fig)


def main() -> int:
    df, meta = load_data()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fig1_roc(df, meta)
    fig2_bars(meta)
    fig3_lollipop(meta)
    fig4_operating_points(meta)
    fig5_heatmap(df)
    fig6_table(meta)
    fig_main(df, meta)
    print(f"[done] figures in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
