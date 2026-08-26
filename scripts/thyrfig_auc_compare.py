"""Nature-style figure: ThyroPADA vs majority-consensus Expert Stack AUC.

Claim: On the paired Web-2000 cohort, ThyroPADA discrimination exceeds the
four-reader majority-consensus team score (DeLong two-sided P < 0.01).

Panels:
  a  ROC curves with AUC in the legend
  b  AUC point estimates with paired-bootstrap 95% CIs and DeLong P
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from sklearn.metrics import roc_curve

from scripts.compare_thyropada_vs_expert_stack_auc import (
    DEFAULT_SCORES,
    _load,
    compare,
)
from scripts.integrated.thyrfig_common import AI_COLOR, TEAM_COLOR, save_figure

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "output" / "integrated"
INK = "#222222"
MUTED = "#666666"
LANG = "zh"

COPY = {
    "en": {
        "title": "ThyroPADA outperforms majority-consensus expert stack on AUC",
        "sub": "Paired Web-2000 cohort; Expert Stack = majority consensus of four readers.",
        "team": "Expert Stack",
        "ai": "ThyroPADA",
        "fpr": "False-positive rate",
        "tpr": "True-positive rate",
        "auc": "AUC",
        "auc_ylab": "AUC (95% bootstrap CI)",
        "footnote": (
            "n = {n} (malignant = {m}). ΔAUC = ThyroPADA − Expert Stack. "
            "Error bars: stratified paired bootstrap (5,000). P: DeLong two-sided."
        ),
        "delta": "ΔAUC = {d:+.3f}",
        "p": "DeLong P = {p}",
    },
    "zh": {
        "title": "ThyroPADA 的 AUC 高于专家团多数一致",
        "sub": "Web-2000 配对队列；专家团 = 四名读者多数一致（含良恶二分类平局规则）。",
        "team": "专家团多数一致",
        "ai": "ThyroPADA",
        "fpr": "假阳性率",
        "tpr": "真阳性率",
        "auc": "AUC",
        "auc_ylab": "AUC（95% 自助法置信区间）",
        "footnote": (
            "n = {n}（恶性 = {m}）。ΔAUC = ThyroPADA − 专家团。"
            "误差线：分层配对自助法（5,000 次）。P：DeLong 双侧检验。"
        ),
        "delta": "ΔAUC = {d:+.3f}",
        "p": "DeLong P = {p}",
    },
}


def t(key: str, **kwargs: object) -> str:
    text = COPY[LANG][key]
    return text.format(**kwargs) if kwargs else text


def main() -> int:
    global LANG
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("en", "zh"), default="zh")
    parser.add_argument("--scores", type=Path, default=DEFAULT_SCORES)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--bootstrap", type=int, default=5_000)
    args = parser.parse_args()
    LANG = args.lang

    truths, ai, team = _load(args.scores)
    stats = compare(truths, ai, team, bootstrap=args.bootstrap, seed=20_260_716)
    apply_style()
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.35))
    fig.subplots_adjust(left=0.08, right=0.98, bottom=0.18, top=0.78, wspace=0.32)
    fig.text(0.02, 0.97, t("title"), ha="left", va="top", fontsize=9.5, fontweight="bold", color=INK)
    fig.text(0.02, 0.90, t("sub"), ha="left", va="top", fontsize=7, color=MUTED)
    _draw_roc(axes[0], truths, team, ai, stats)
    _draw_auc(axes[1], stats)
    fig.text(
        0.02,
        0.035,
        t("footnote", n=stats["n"], m=stats["malignant"]),
        ha="left",
        va="bottom",
        fontsize=5.4,
        color=MUTED,
    )
    stem = args.out_dir / f"figure_auc_thyropada_vs_expert_stack_{LANG}"
    paths = save_figure(fig, stem)
    plt.close(fig)
    stats_path = args.out_dir / "thyropada_vs_expert_stack_auc.json"
    stats_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(stats["interpretation_zh"])
    for path in paths:
        print(f"[ok] {path}")
    return 0


def apply_style() -> None:
    fonts = (
        ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "Arial", "DejaVu Sans"]
        if LANG == "zh"
        else ["Arial", "Helvetica", "DejaVu Sans"]
    )
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": fonts,
            "axes.unicode_minus": False,
            "font.size": 7,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
            "axes.linewidth": 0.75,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
        }
    )


def panel(axis: Axes, letter: str) -> None:
    axis.text(-0.14, 1.05, letter, transform=axis.transAxes, fontsize=9, fontweight="bold", color=INK)


def _draw_roc(
    axis: Axes,
    truths: np.ndarray,
    team: np.ndarray,
    ai: np.ndarray,
    stats: dict,
) -> None:
    team_auc = stats["expert_stack"]["auc"]
    ai_auc = stats["thyropada"]["auc"]
    for scores, color, label, auc in (
        (team, TEAM_COLOR, t("team"), team_auc),
        (ai, AI_COLOR, t("ai"), ai_auc),
    ):
        fpr, tpr, _ = roc_curve(truths, scores)
        axis.plot(fpr, tpr, color=color, linewidth=1.6, label=f"{label}  ({auc:.3f})")
    axis.plot((0, 1), (0, 1), color="#B0B0B0", linewidth=0.7, linestyle="--")
    axis.set(xlim=(0, 1), ylim=(0, 1), xlabel=t("fpr"), ylabel=t("tpr"), aspect="equal")
    axis.legend(loc="lower right", fontsize=6)
    panel(axis, "a")


def _draw_auc(axis: Axes, stats: dict) -> None:
    labels = (t("team"), t("ai"))
    values = (stats["expert_stack"]["auc"], stats["thyropada"]["auc"])
    cis = (stats["expert_stack"]["auc_ci95_bootstrap"], stats["thyropada"]["auc_ci95_bootstrap"])
    colors = (TEAM_COLOR, AI_COLOR)
    x = np.arange(2)
    for i, (value, ci, color) in enumerate(zip(values, cis, colors, strict=True)):
        lo, hi = ci
        axis.errorbar(
            i,
            value,
            yerr=np.array([[value - lo], [hi - value]]),
            fmt="o",
            color=color,
            markersize=7,
            capsize=3.5,
            elinewidth=1.2,
            markeredgecolor="white",
            markeredgewidth=0.6,
            zorder=3,
        )
        axis.text(i, hi + 0.008, f"{value:.3f}", ha="center", va="bottom", fontsize=7, color=INK, fontweight="bold")

    # Significance bracket
    y = max(cis[0][1], cis[1][1]) + 0.028
    axis.plot([0, 0, 1, 1], [y - 0.006, y, y, y - 0.006], color=INK, linewidth=0.8)
    p = stats["delong"]["p_value"]
    p_text = f"{p:.3g}" if p >= 0.001 else "<0.001"
    axis.text(0.5, y + 0.004, t("p", p=p_text), ha="center", va="bottom", fontsize=6.5, color=INK)
    delta = stats["difference"]["auc_thyropada_minus_expert_stack"]
    axis.text(
        0.5,
        0.08,
        t("delta", d=delta),
        transform=axis.transAxes,
        ha="center",
        fontsize=6.2,
        color=MUTED,
    )

    axis.set_xticks(x)
    axis.set_xticklabels(labels)
    axis.set_xlim(-0.55, 1.55)
    axis.set_ylim(0.84, 0.98)
    axis.set_ylabel(t("auc_ylab"))
    panel(axis, "b")


if __name__ == "__main__":
    raise SystemExit(main())
