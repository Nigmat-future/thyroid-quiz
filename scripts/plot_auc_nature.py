"""Nature-style ROC curves from production AUC points (see .tmp/auc_curve_points.json)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib as mpl
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt

from app.services.reader_identity import merge_auc_curve_users

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / ".tmp" / "auc_curve_points.json"
OUT_DIR = ROOT / "output" / "physician_metrics"
MIN_ANSWERED = 50

# 生产已按 batch 去重；不再排除 attempt（旧规则曾误删 997 唯一的第 5 批 id=32）
EXCLUDED_ATTEMPTS: set[tuple[str, int]] = set()

# Nature / NMI-inspired: muted, colorblind-friendly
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
    "#1B9E77",
    "#D95F02",
]


def calculate_auc(points: list[tuple[int, float]]) -> float | None:
    positives = [s for t, s in points if t == 1]
    negatives = [s for t, s in points if t == 0]
    if not positives or not negatives:
        return None
    wins = 0.0
    for p in positives:
        for n in negatives:
            if p > n:
                wins += 1.0
            elif p == n:
                wins += 0.5
    return wins / (len(positives) * len(negatives))


def roc_curve(points: list[tuple[int, float]]) -> tuple[list[float], list[float]]:
    scores = [s for _, s in points]
    labels = [t for t, _ in points]
    thresholds = sorted(set(scores), reverse=True)
    fprs: list[float] = [0.0]
    tprs: list[float] = [0.0]
    n_pos = sum(1 for t in labels if t == 1)
    n_neg = sum(1 for t in labels if t == 0)
    for thr in thresholds:
        tp = fp = 0
        for score, label in zip(scores, labels, strict=True):
            pred = 1 if score >= thr else 0
            if pred == 1 and label == 1:
                tp += 1
            elif pred == 1 and label == 0:
                fp += 1
        tprs.append(tp / n_pos if n_pos else 0.0)
        fprs.append(fp / n_neg if n_neg else 0.0)
    tprs.append(1.0)
    fprs.append(1.0)
    return fprs, tprs


def setup_nature_style() -> None:
    """Single-column ~89 mm, 7 pt labels, Helvetica/Arial, vector text."""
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
            "xtick.major.width": 0.6,
            "ytick.major.width": 0.6,
            "xtick.major.size": 3,
            "ytick.major.size": 3,
        }
    )


def collect_points(item: dict) -> list[tuple[int, float]]:
    username = item["username"]
    if "attempts" in item:
        points: list[tuple[int, float]] = []
        for att in item["attempts"]:
            aid = int(att["attempt_id"])
            if (username, aid) in EXCLUDED_ATTEMPTS:
                continue
            for p in att.get("points") or []:
                points.append((int(p["truth"]), float(p["score"])))
        return points
    return [(int(p["truth"]), float(p["score"])) for p in item.get("points") or []]


def load_users(data_path: Path = DATA_PATH) -> list[dict]:
    if not data_path.exists():
        raise SystemExit(f"缺少数据文件: {data_path}，先运行 python -m scripts.fetch_prod_auc_points")
    raw = merge_auc_curve_users(json.loads(data_path.read_text(encoding="utf-8")))
    users_data = []
    for item in raw:
        points = collect_points(item)
        if len(points) < MIN_ANSWERED:
            continue
        auc = calculate_auc(points)
        if auc is None:
            continue
        fprs, tprs = roc_curve(points)
        name = (item.get("display_name") or item["username"]).strip()
        users_data.append(
            {
                "username": item["username"],
                "name": name,
                "answered": len(points),
                "auc": auc,
                "fprs": fprs,
                "tprs": tprs,
            }
        )
    users_data.sort(key=lambda x: -(x["auc"] or 0))
    return users_data


def save_pub(fig, stem: Path) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(stem.with_suffix(".png"), bbox_inches="tight", facecolor="white")
    fig.savefig(stem.with_suffix(".pdf"), bbox_inches="tight", facecolor="white")
    fig.savefig(stem.with_suffix(".svg"), bbox_inches="tight", facecolor="white")
    print(f"saved {stem}.png / .pdf / .svg")


def _legend_panel(ax_leg, entries: list[tuple[str, float, int, str]], chance_color: str) -> None:
    """右侧独立图例区，避免与 ROC 曲线重叠。"""
    ax_leg.set_xlim(0, 1)
    ax_leg.set_ylim(0, 1)
    ax_leg.axis("off")
    line_h = min(0.038, 0.92 / max(len(entries) + 1, 1))
    y = 0.98
    for name, auc, answered, color in entries:
        ax_leg.plot([0.02, 0.10], [y - line_h * 0.35, y - line_h * 0.35], color=color, linewidth=1.2, solid_capstyle="round")
        ax_leg.text(
            0.12,
            y - line_h * 0.35,
            f"{name}  {auc:.3f}  (n={answered})",
            va="center",
            ha="left",
            fontsize=5.2,
        )
        y -= line_h
    ax_leg.plot([0.02, 0.10], [y - line_h * 0.35, y - line_h * 0.35], color=chance_color, linewidth=0.8, linestyle=(0, (4, 3)))
    ax_leg.text(0.12, y - line_h * 0.35, "Chance  0.500", va="center", ha="left", fontsize=5.2, color="#666666")


def plot_roc_all(users_data: list[dict], stem: Path) -> None:
    setup_nature_style()
    n = len(users_data)
    fig = plt.figure(figsize=(7.0, 3.6))  # 双栏：左 ROC + 右图例
    gs = fig.add_gridspec(1, 2, width_ratios=[1.0, 1.05], wspace=0.12)
    ax = fig.add_subplot(gs[0, 0])
    ax_leg = fig.add_subplot(gs[0, 1])

    chance_color = "#B0B0B0"
    ax.plot([0, 1], [0, 1], linestyle=(0, (4, 3)), color=chance_color, linewidth=0.7, zorder=0)

    legend_entries: list[tuple[str, float, int, str]] = []
    for i, item in enumerate(users_data):
        color = NATURE_COLORS[i % len(NATURE_COLORS)]
        ax.plot(
            item["fprs"],
            item["tprs"],
            "-",
            linewidth=0.9,
            color=color,
            alpha=0.88,
            zorder=n - i,
        )
        legend_entries.append((item["name"], item["auc"], item["answered"], color))

    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("False positive rate (1 − specificity)")
    ax.set_ylabel("True positive rate (sensitivity)")
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_aspect("equal", adjustable="box")
    _legend_panel(ax_leg, legend_entries, chance_color)
    fig.subplots_adjust(left=0.08, right=0.98, top=0.98, bottom=0.14, wspace=0.18)
    save_pub(fig, stem)
    plt.close(fig)


def plot_roc_pooled(users_data: list[dict], stem: Path) -> None:
    """全体已提交答题合并一条 ROC + 图例仅显示 pooled AUC。"""
    setup_nature_style()
    raw = merge_auc_curve_users(json.loads(DATA_PATH.read_text(encoding="utf-8")))
    all_pts: list[tuple[int, float]] = []
    for item in raw:
        pts = collect_points(item)
        all_pts.extend(pts)
    auc = calculate_auc(all_pts)
    if auc is None:
        return
    fprs, tprs = roc_curve(all_pts)

    fig, ax = plt.subplots(figsize=(3.5, 3.5))
    ax.plot([0, 1], [0, 1], linestyle=(0, (4, 3)), color="#B0B0B0", linewidth=0.7, zorder=0)
    ax.plot(
        fprs,
        tprs,
        "-",
        color="#4C72B0",
        linewidth=1.4,
        label=f"All physicians (AUC = {auc:.3f}, n = {len(all_pts)})",
    )
    ax.scatter(fprs, tprs, s=10, color="#4C72B0", edgecolors="none", zorder=2)
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("False positive rate (1 − specificity)")
    ax.set_ylabel("True positive rate (sensitivity)")
    ax.set_aspect("equal")
    ax.legend(loc="lower right", handlelength=1.4)
    fig.tight_layout(pad=0.35)
    save_pub(fig, stem)
    plt.close(fig)
    print(f"pooled AUC={auc:.4f} n={len(all_pts)}")


def plot_auc_bars(users_data: list[dict], stem: Path) -> None:
    """横向条形图：各医生 AUC（Nature 简洁版）。"""
    setup_nature_style()
    data = sorted(users_data, key=lambda x: x["auc"], reverse=True)
    names = [d["name"] for d in data]
    aucs = [d["auc"] for d in data]
    ns = [d["answered"] for d in data]

    row_gap = 0.34
    height = max(3.2, row_gap * len(data) + 1.0)
    fig, ax = plt.subplots(figsize=(5.2, height))
    y_pos = range(len(data))
    colors = [NATURE_COLORS[i % len(NATURE_COLORS)] for i in range(len(data))]
    ax.barh(list(y_pos), aucs, height=0.58, color=colors, edgecolor="none")
    ax.set_yticks(list(y_pos))
    ax.set_yticklabels(names, fontsize=6.5)
    ax.set_xlim(0.45, 1.18)
    ax.set_xlabel("AUC (malignancy risk score)")
    ax.axvline(0.5, color="#B0B0B0", linestyle=(0, (4, 3)), linewidth=0.6)
    label_x = 1.20
    for i, (a, n) in enumerate(zip(aucs, ns, strict=True)):
        ax.text(label_x, i, f"{a:.3f}", va="center", ha="left", fontsize=6, fontweight="medium")
        ax.text(label_x + 0.055, i, f"n={n}", va="center", ha="left", fontsize=5, color="#666666")
    ax.invert_yaxis()
    ax.spines["right"].set_visible(False)
    ax.tick_params(axis="x", length=3)
    fig.subplots_adjust(left=0.22, right=0.78, top=0.98, bottom=0.08)
    save_pub(fig, stem)
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description="Nature-style per-physician AUC figures")
    parser.add_argument(
        "--data",
        type=Path,
        default=DATA_PATH,
        help="auc_curve_points JSON（默认 .tmp/auc_curve_points.json）",
    )
    parser.add_argument(
        "--tag",
        type=str,
        default="",
        help="输出后缀，如 no_feedback -> auc_roc_nature_no_feedback",
    )
    args = parser.parse_args()
    tag = f"_{args.tag}" if args.tag else ""
    roc_stem = OUT_DIR / f"auc_roc_nature{tag}"
    bar_stem = OUT_DIR / f"auc_bars_nature{tag}"

    users = load_users(args.data)
    print(f"plotted users (≥{MIN_ANSWERED} answered): {len(users)}")
    for u in users:
        print(f"  {u['name']}: AUC={u['auc']:.3f}, n={u['answered']}")
    plot_roc_all(users, roc_stem)
    plot_auc_bars(users, bar_stem)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
