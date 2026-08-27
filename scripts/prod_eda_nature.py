# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy", "openpyxl", "scipy"]
# ///
"""生产环境答题数据全面 EDA + Nature 风格出图。

分层维度：
- 执业年限：初级 Y<10 | 高级 Y≥10
- 职称：初级（住院/研究生/无/年限<5）| 中级（主治）| 高级（副高/正高）
- 医院分级：三级大学附属 | 地市中心 | 基层/其他
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib as mpl
import matplotlib.font_manager as fm
import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Patch
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from scipy import stats

from app.services.attempt_metrics import AnswerMetricRow, summarize_attempt_metrics
from app.services.fna import ANSWER_CERTAIN_BENIGN, ANSWER_CERTAIN_MALIGNANT
from app.services.reader_identity import merge_auc_curve_users
from app.services.stratification import (
    classify_hospital_tier,
    classify_title_tier,
    classify_years_binary,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / ".tmp" / "auc_curve_points.json"
USERS_PATH = ROOT / ".tmp" / "prod_users.json"
OUT_DIR = ROOT / "output" / "eda"
MIN_PHYSICIAN_N = 50

SCORE_TO_ANSWER = {
    0.0: "确定不是癌",
    0.3: "倾向不是癌",
    0.5: "不确定",
    0.7: "倾向是癌",
    1.0: "确定是癌",
}
ANSWER_ORDER = ["确定不是癌", "倾向不是癌", "不确定", "倾向是癌", "确定是癌"]
TRUTH_TO_GT = {0: ANSWER_CERTAIN_BENIGN, 1: ANSWER_CERTAIN_MALIGNANT}

PALETTE = {
    "blue_main": "#0F4D92",
    "blue_secondary": "#3775BA",
    "green_2": "#AADCA9",
    "green_3": "#8BCF8B",
    "red_2": "#E9A6A1",
    "red_strong": "#B64342",
    "neutral_light": "#CFCECE",
    "neutral_mid": "#767676",
    "neutral_dark": "#4D4D4D",
    "teal": "#42949E",
    "violet": "#9A4D8E",
    "gold": "#E8B84A",
}

GROUP_COLORS = {
    "初级(<10年)": PALETTE["blue_secondary"],
    "高级(≥10年)": PALETTE["blue_main"],
    "初级": PALETTE["green_3"],
    "中级": PALETTE["teal"],
    "高级": PALETTE["violet"],
    "三级-大学附属": PALETTE["blue_main"],
    "地市-中心医院": PALETTE["gold"],
    "基层/其他": PALETTE["neutral_mid"],
    "其他/未注明": PALETTE["neutral_light"],
}

METRIC_LABELS = ["准确率", "AUC", "敏感度", "特异度", "PPV", "NPV"]


@dataclass
class AnswerRecord:
    username: str
    truth: int
    score: float
    answer: str
    years: int | None
    title: str
    career_stage: str | None
    hospital: str
    years_bin: str
    title_tier: str
    hospital_tier: str


@dataclass
class GroupStats:
    name: str
    n_answers: int = 0
    n_physicians: int = 0
    accuracy: float | None = None
    auc: float | None = None
    sensitivity: float | None = None
    specificity: float | None = None
    ppv: float | None = None
    npv: float | None = None
    uncertain_rate: float = 0.0
    answer_dist: dict[str, float] = field(default_factory=dict)
    mean_score_benign: float | None = None
    mean_score_malignant: float | None = None
    overcall_benign: float | None = None
    undercall_malignant: float | None = None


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
            "axes.titlesize": 7.5,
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


def load_users() -> dict[str, dict]:
    if not USERS_PATH.exists():
        return {}
    users = json.loads(USERS_PATH.read_text(encoding="utf-8"))
    return {u["username"]: u for u in users if u.get("username")}


def collect_records() -> list[AnswerRecord]:
    if not DATA_PATH.exists():
        raise SystemExit(f"缺少 {DATA_PATH}，先运行 python -m scripts.fetch_prod_auc_points")
    users = load_users()
    raw = merge_auc_curve_users(json.loads(DATA_PATH.read_text(encoding="utf-8")))
    records: list[AnswerRecord] = []
    for item in raw:
        username = item["username"]
        u = users.get(username, {})
        years = u.get("license_years")
        title = (u.get("physician_title") or "").strip()
        career = u.get("career_stage")
        hospital = (u.get("work_hospital") or "").strip()
        years_bin = classify_years_binary(years)
        title_tier = classify_title_tier(title, career, years)
        hospital_tier = classify_hospital_tier(hospital)
        for att in item.get("attempts", []):
            for p in att.get("points") or []:
                score = float(p["score"])
                answer = SCORE_TO_ANSWER.get(score)
                if answer is None:
                    continue
                records.append(
                    AnswerRecord(
                        username=username,
                        truth=int(p["truth"]),
                        score=score,
                        answer=answer,
                        years=years,
                        title=title,
                        career_stage=career,
                        hospital=hospital,
                        years_bin=years_bin,
                        title_tier=title_tier,
                        hospital_tier=hospital_tier,
                    )
                )
    return records


def records_to_metric_rows(records: list[AnswerRecord]) -> list[AnswerMetricRow]:
    rows: list[AnswerMetricRow] = []
    for r in records:
        gt = TRUTH_TO_GT.get(r.truth)
        if gt is None:
            continue
        rows.append(AnswerMetricRow(answer_text=r.answer, ground_truth=gt))
    return rows


def summarize_group(records: list[AnswerRecord], name: str) -> GroupStats:
    if not records:
        return GroupStats(name=name)
    metrics = summarize_attempt_metrics(records_to_metric_rows(records))
    n_uncertain = sum(1 for r in records if r.answer == "不确定")
    dist: dict[str, int] = defaultdict(int)
    for r in records:
        dist[r.answer] += 1
    total = len(records)
    benign_scores = [r.score for r in records if r.truth == 0]
    mal_scores = [r.score for r in records if r.truth == 1]
    overcall = sum(1 for r in records if r.truth == 0 and r.score >= 0.7) / len(benign_scores) if benign_scores else None
    undercall = sum(1 for r in records if r.truth == 1 and r.score <= 0.3) / len(mal_scores) if mal_scores else None
    return GroupStats(
        name=name,
        n_answers=total,
        n_physicians=len({r.username for r in records}),
        accuracy=metrics.accuracy,
        auc=metrics.auc,
        sensitivity=metrics.sensitivity,
        specificity=metrics.specificity,
        ppv=metrics.ppv,
        npv=metrics.npv,
        uncertain_rate=n_uncertain / total,
        answer_dist={k: dist.get(k, 0) / total for k in ANSWER_ORDER},
        mean_score_benign=float(np.mean(benign_scores)) if benign_scores else None,
        mean_score_malignant=float(np.mean(mal_scores)) if mal_scores else None,
        overcall_benign=overcall,
        undercall_malignant=undercall,
    )


def group_by(records: list[AnswerRecord], key: str) -> dict[str, list[AnswerRecord]]:
    buckets: dict[str, list[AnswerRecord]] = defaultdict(list)
    for r in records:
        buckets[getattr(r, key)].append(r)
    return dict(buckets)


def qualified_physicians(records: list[AnswerRecord]) -> set[str]:
    counts: dict[str, int] = defaultdict(int)
    for r in records:
        counts[r.username] += 1
    return {u for u, n in counts.items() if n >= MIN_PHYSICIAN_N}


def save_pub(fig: plt.Figure, stem: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for ext in (".svg", ".pdf", ".png"):
        fig.savefig(OUT_DIR / f"{stem}{ext}", bbox_inches="tight", facecolor="white")


def _metric_values(gs: GroupStats) -> list[float | None]:
    return [gs.accuracy, gs.auc, gs.sensitivity, gs.specificity, gs.ppv, gs.npv]


def plot_metrics_bars(
    groups: list[GroupStats],
    *,
    title: str,
    stem: str,
    order: list[str] | None = None,
) -> None:
    if order:
        groups = [g for name in order for g in groups if g.name == name]
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    x = np.arange(len(METRIC_LABELS))
    width = 0.8 / max(len(groups), 1)
    for i, g in enumerate(groups):
        vals = [v * 100 if v is not None and j != 1 else (v if v is not None else np.nan) for j, v in enumerate(_metric_values(g))]
        offset = (i - (len(groups) - 1) / 2) * width
        color = GROUP_COLORS.get(g.name, PALETTE["neutral_mid"])
        bars = ax.bar(x + offset, vals, width, label=f"{g.name} (n={g.n_physicians})", color=color, edgecolor="white", linewidth=0.4)
        for bar, val in zip(bars, vals, strict=True):
            if np.isnan(val):
                continue
            label = f"{val:.1f}" if bar.get_x() + offset + width / 2 == x[1] + offset + width / 2 else f"{val:.0f}"
            if METRIC_LABELS[int(bar.get_x() + width / 2)] == "AUC":
                label = f"{val:.3f}"
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.2, label, ha="center", va="bottom", fontsize=4.5)
    ax.set_xticks(x)
    ax.set_xticklabels(METRIC_LABELS, rotation=25, ha="right")
    ax.set_ylim(0, 108)
    ax.set_ylabel("百分比 / AUC")
    ax.set_title(title, loc="left", fontweight="bold", pad=6)
    ax.legend(loc="upper right", fontsize=5)
    ax.axhline(50, color=PALETTE["neutral_light"], linewidth=0.5, linestyle="--", zorder=0)
    fig.tight_layout()
    save_pub(fig, stem)
    plt.close(fig)


def plot_answer_heatmap(groups: list[GroupStats], *, title: str, stem: str, order: list[str]) -> None:
    groups = [g for name in order for g in groups if g.name == name]
    mat = np.array([[g.answer_dist.get(a, 0) * 100 for a in ANSWER_ORDER] for g in groups])
    fig, ax = plt.subplots(figsize=(3.6, 1.6 + 0.35 * len(groups)))
    im = ax.imshow(mat, aspect="auto", cmap=plt.cm.YlGnBu, vmin=0, vmax=max(40, mat.max()))
    ax.set_xticks(range(len(ANSWER_ORDER)))
    ax.set_xticklabels([a.replace("不是癌", "\n不是癌").replace("是癌", "\n是癌") for a in ANSWER_ORDER], fontsize=5.5)
    ax.set_yticks(range(len(groups)))
    ax.set_yticklabels([f"{g.name} ({g.n_physicians}人)" for g in groups])
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            ax.text(j, i, f"{mat[i, j]:.1f}", ha="center", va="center", fontsize=5, color=PALETTE["neutral_dark"])
    ax.set_title(title, loc="left", fontweight="bold", pad=6)
    cbar = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cbar.set_label("占比 (%)", fontsize=6)
    fig.tight_layout()
    save_pub(fig, stem)
    plt.close(fig)


def plot_score_violin(records: list[AnswerRecord], *, group_key: str, title: str, stem: str, order: list[str]) -> None:
    buckets = group_by(records, group_key)
    fig, axes = plt.subplots(1, 2, figsize=(3.8, 2.2), sharey=True)
    for ax, truth, label in zip(axes, (0, 1), ("良性 (GT=0)", "恶性 (GT=1)"), strict=True):
        data = []
        labels = []
        for name in order:
            scores = [r.score for r in buckets.get(name, []) if r.truth == truth]
            if scores:
                data.append(scores)
                labels.append(name)
        if not data:
            continue
        parts = ax.violinplot(data, showmeans=True, showmedians=False, widths=0.75)
        for i, body in enumerate(parts["bodies"]):
            body.set_facecolor(GROUP_COLORS.get(labels[i], PALETTE["neutral_light"]))
            body.set_alpha(0.85)
            body.set_edgecolor(PALETTE["neutral_dark"])
            body.set_linewidth(0.5)
        parts["cmeans"].set_color(PALETTE["red_strong"])
        parts["cmeans"].set_linewidth(1)
        for part in ("cbars", "cmins", "cmaxes"):
            if part in parts:
                parts[part].set_color(PALETTE["neutral_dark"])
                parts[part].set_linewidth(0.5)
        ax.set_xticks(range(1, len(labels) + 1))
        ax.set_xticklabels(labels, rotation=15, ha="right", fontsize=5.5)
        ax.set_title(label, fontsize=6.5)
        ax.set_ylim(-0.05, 1.05)
        ax.set_yticks([0, 0.3, 0.5, 0.7, 1.0])
    axes[0].set_ylabel("恶性倾向评分")
    fig.suptitle(title, x=0.02, ha="left", fontweight="bold", fontsize=7.5)
    fig.tight_layout()
    save_pub(fig, stem)
    plt.close(fig)


def plot_strategy_panel(years_stats: list[GroupStats], title_stats: list[GroupStats], hospital_stats: list[GroupStats]) -> None:
    fig = plt.figure(figsize=(7.2, 4.8))
    gs = gridspec.GridSpec(2, 3, figure=fig, hspace=0.45, wspace=0.35)

    def _strategy_ax(ax, groups: list[GroupStats], title: str, order: list[str]):
        groups = [g for n in order for g in groups if g.name == n]
        x = np.arange(len(groups))
        w = 0.35
        over = [(g.overcall_benign or 0) * 100 for g in groups]
        under = [(g.undercall_malignant or 0) * 100 for g in groups]
        unc = [g.uncertain_rate * 100 for g in groups]
        ax.bar(x - w / 2, over, w, label="良性过度呼叫", color=PALETTE["red_2"], edgecolor="white", linewidth=0.3)
        ax.bar(x + w / 2, under, w, label="恶性漏判", color=PALETTE["blue_secondary"], edgecolor="white", linewidth=0.3)
        ax2 = ax.twinx()
        ax2.plot(x, unc, "o-", color=PALETTE["violet"], markersize=4, linewidth=1, label="不确定率")
        ax2.set_ylim(0, max(unc) * 1.35 if unc else 10)
        ax.set_xticks(x)
        ax.set_xticklabels([g.name for g in groups], rotation=20, ha="right", fontsize=5.5)
        ax.set_ylabel("策略偏差 (%)", fontsize=6)
        ax2.set_ylabel("不确定 (%)", fontsize=6, color=PALETTE["violet"])
        ax.set_title(title, loc="left", fontweight="bold", fontsize=7)
        ax.spines["top"].set_visible(False)
        ax2.spines["top"].set_visible(False)

    ax0 = fig.add_subplot(gs[0, 0])
    _strategy_ax(ax0, years_stats, "a  执业年限分层", ["初级(<10年)", "高级(≥10年)"])
    ax1 = fig.add_subplot(gs[0, 1])
    _strategy_ax(ax1, title_stats, "b  职称分层", ["初级", "中级", "高级"])
    ax2 = fig.add_subplot(gs[0, 2])
    _strategy_ax(ax2, hospital_stats, "c  医院分级", ["三级-大学附属", "地市-中心医院", "基层/其他"])

    ax3 = fig.add_subplot(gs[1, :])
    all_groups = [
        ("年限-初级", years_stats, "初级(<10年)"),
        ("年限-高级", years_stats, "高级(≥10年)"),
        ("职称-初级", title_stats, "初级"),
        ("职称-中级", title_stats, "中级"),
        ("职称-高级", title_stats, "高级"),
        ("医院-三级", hospital_stats, "三级-大学附属"),
        ("医院-地市", hospital_stats, "地市-中心医院"),
        ("医院-基层", hospital_stats, "基层/其他"),
    ]
    labels = [a for a, _, _ in all_groups]
    benign_means = []
    mal_means = []
    for _, group_stats, name in all_groups:
        g = next((x for x in group_stats if x.name == name), None)
        benign_means.append((g.mean_score_benign or 0) if g else 0)
        mal_means.append((g.mean_score_malignant or 0) if g else 0)
    x = np.arange(len(labels))
    ax3.bar(x - 0.18, benign_means, 0.36, label="良性均值评分", color=PALETTE["green_2"], edgecolor="white")
    ax3.bar(x + 0.18, mal_means, 0.36, label="恶性均值评分", color=PALETTE["red_strong"], edgecolor="white")
    ax3.set_xticks(x)
    ax3.set_xticklabels(labels, rotation=30, ha="right", fontsize=5.5)
    ax3.set_ylim(0, 1.05)
    ax3.set_ylabel("平均恶性倾向评分")
    ax3.set_title("d  各分层答题评分偏移（良性 vs 恶性）", loc="left", fontweight="bold", fontsize=7)
    ax3.legend(loc="upper right", fontsize=5, ncol=2)

    handles = [
        Patch(facecolor=PALETTE["red_2"], label="良性过度呼叫 (≥倾向是癌)"),
        Patch(facecolor=PALETTE["blue_secondary"], label="恶性漏判 (≤倾向不是癌)"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=2, fontsize=5.5, bbox_to_anchor=(0.5, -0.02))
    save_pub(fig, "eda_strategy_composite")
    plt.close(fig)


def plot_cohort_overview(records: list[AnswerRecord], users: dict[str, dict]) -> None:
    docs = [u for u in users.values() if u.get("role") == "doctor" and u.get("is_active")]
    qual = qualified_physicians(records)
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.3))

    def count_panel(ax, key_fn, title, order):
        counts = defaultdict(int)
        for u in docs:
            if u["username"] not in qual:
                continue
            counts[key_fn(u)] += 1
        vals = [counts.get(k, 0) for k in order]
        colors = [GROUP_COLORS.get(k, PALETTE["neutral_mid"]) for k in order]
        bars = ax.bar(range(len(order)), vals, color=colors, edgecolor="white", linewidth=0.4)
        for bar, v in zip(bars, vals, strict=True):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.1, str(v), ha="center", fontsize=6)
        ax.set_xticks(range(len(order)))
        ax.set_xticklabels(order, rotation=20, ha="right", fontsize=5.5)
        ax.set_title(title, loc="left", fontweight="bold", fontsize=7)
        ax.set_ylabel("医师数 (N≥50)")

    count_panel(axes[0], lambda u: classify_years_binary(u.get("license_years")), "a  执业年限", ["初级(<10年)", "高级(≥10年)"])
    count_panel(axes[1], lambda u: classify_title_tier(u.get("physician_title", ""), u.get("career_stage"), u.get("license_years")), "b  职称分层", ["初级", "中级", "高级"])
    count_panel(axes[2], lambda u: classify_hospital_tier(u.get("work_hospital", "")), "c  医院分级", ["三级-大学附属", "地市-中心医院", "基层/其他", "其他/未注明"])
    fig.suptitle(f"生产环境答题队列概览（合格医师 n={len(qual)}，总答题 {len(records):,}）", x=0.02, ha="left", fontweight="bold", fontsize=8)
    fig.tight_layout()
    save_pub(fig, "eda_cohort_overview")
    plt.close(fig)


def plot_composite_dashboard(
    years_stats: list[GroupStats],
    title_stats: list[GroupStats],
    hospital_stats: list[GroupStats],
) -> None:
    fig = plt.figure(figsize=(7.2, 5.2))
    gs = gridspec.GridSpec(2, 2, figure=fig, hspace=0.5, wspace=0.35)

    def metric_heatmap(ax, groups, order, title):
        groups = [g for n in order for g in groups if g.name == n]
        mat = np.array([[v * 100 if v is not None and j != 1 else (v if v is not None else np.nan) for j, v in enumerate(_metric_values(g))] for g in groups])
        ax.imshow(mat, aspect="auto", cmap=plt.cm.PuBu, vmin=50, vmax=95)
        ax.set_xticks(range(len(METRIC_LABELS)))
        ax.set_xticklabels(METRIC_LABELS, rotation=30, ha="right", fontsize=5.5)
        ax.set_yticks(range(len(groups)))
        ax.set_yticklabels([f"{g.name}\n({g.n_physicians}人/{g.n_answers:,}题)" for g in groups], fontsize=5.5)
        for i in range(mat.shape[0]):
            for j in range(mat.shape[1]):
                val = mat[i, j]
                if np.isnan(val):
                    continue
                txt = f"{val:.3f}" if METRIC_LABELS[j] == "AUC" else f"{val:.0f}"
                ax.text(j, i, txt, ha="center", va="center", fontsize=5, color="white" if val > 82 else PALETTE["neutral_dark"])
        ax.set_title(title, loc="left", fontweight="bold", fontsize=7)

    metric_heatmap(fig.add_subplot(gs[0, 0]), years_stats, ["初级(<10年)", "高级(≥10年)"], "a  执业年限 — 诊断指标")
    metric_heatmap(fig.add_subplot(gs[0, 1]), title_stats, ["初级", "中级", "高级"], "b  职称 — 诊断指标")
    metric_heatmap(fig.add_subplot(gs[1, 0]), hospital_stats, ["三级-大学附属", "地市-中心医院", "基层/其他"], "c  医院分级 — 诊断指标")

    ax = fig.add_subplot(gs[1, 1])
    order = ["初级(<10年)", "高级(≥10年)", "初级", "中级", "高级"]
    combined = years_stats + title_stats
    unc = [g.uncertain_rate * 100 for g in combined if g.name in order]
    names = [g.name for g in combined if g.name in order]
    colors = [GROUP_COLORS.get(n, PALETTE["neutral_mid"]) for n in names]
    bars = ax.barh(range(len(names)), unc, color=colors, edgecolor="white")
    for bar, v in zip(bars, unc, strict=True):
        ax.text(v + 0.3, bar.get_y() + bar.get_height() / 2, f"{v:.1f}%", va="center", fontsize=5)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=5.5)
    ax.set_xlabel("不确定率 (%)")
    ax.set_title("d  不确定答题比例", loc="left", fontweight="bold", fontsize=7)
    ax.invert_yaxis()

    save_pub(fig, "eda_dashboard_composite")
    plt.close(fig)


def mann_whitney(a: list[float], b: list[float]) -> tuple[float, float]:
    if len(a) < 5 or len(b) < 5:
        return float("nan"), float("nan")
    stat, p = stats.mannwhitneyu(a, b, alternative="two-sided")
    return float(stat), float(p)


def write_excel(
    *,
    years_stats: list[GroupStats],
    title_stats: list[GroupStats],
    hospital_stats: list[GroupStats],
    records: list[AnswerRecord],
    tests: dict[str, str],
) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "生产环境_EDA_分层分析.xlsx"
    wb = Workbook()
    thin = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="0F4D92")
    header_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)

    def write_group_sheet(ws, groups: list[GroupStats], sheet_name: str):
        ws.title = sheet_name[:31]
        headers = ["分层", "医师数", "答题数", *METRIC_LABELS, "不确定率", "良性过度呼叫", "恶性漏判", "良性均分", "恶性均分"]
        ws.append(headers)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        for g in groups:
            row = [
                g.name,
                g.n_physicians,
                g.n_answers,
                g.accuracy,
                g.auc,
                g.sensitivity,
                g.specificity,
                g.ppv,
                g.npv,
                g.uncertain_rate,
                g.overcall_benign,
                g.undercall_malignant,
                g.mean_score_benign,
                g.mean_score_malignant,
            ]
            ws.append(row)
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.border = border
                cell.font = Font(name="Arial", size=10)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 14

    ws1 = wb.active
    write_group_sheet(ws1, years_stats, "执业年限")
    write_group_sheet(wb.create_sheet(), title_stats, "职称分层")
    write_group_sheet(wb.create_sheet(), hospital_stats, "医院分级")

    ws4 = wb.create_sheet("答题分布")
    ws4.append(["分层维度", "组名", *ANSWER_ORDER])
    for dim, groups in (
        ("执业年限", years_stats),
        ("职称", title_stats),
        ("医院", hospital_stats),
    ):
        for g in groups:
            ws4.append([dim, g.name, *[g.answer_dist.get(a, 0) for a in ANSWER_ORDER]])

    ws5 = wb.create_sheet("统计检验")
    ws5.append(["比较", "说明"])
    for k, v in tests.items():
        ws5.append([k, v])

    wb.save(path)
    return path


def run_eda() -> dict:
    setup_nature_style()
    records = collect_records()
    users = load_users()
    qual = qualified_physicians(records)
    qual_records = [r for r in records if r.username in qual]

    years_buckets = group_by(qual_records, "years_bin")
    title_buckets = group_by(qual_records, "title_tier")
    hospital_buckets = group_by(qual_records, "hospital_tier")

    years_order = ["初级(<10年)", "高级(≥10年)"]
    title_order = ["初级", "中级", "高级"]
    hospital_order = ["三级-大学附属", "地市-中心医院", "基层/其他", "其他/未注明"]

    years_stats = [summarize_group(years_buckets.get(k, []), k) for k in years_order if k in years_buckets]
    title_stats = [summarize_group(title_buckets.get(k, []), k) for k in title_order if k in title_buckets]
    hospital_stats = [summarize_group(hospital_buckets.get(k, []), k) for k in hospital_order if k in hospital_buckets]

    # Statistical tests
    tests: dict[str, str] = {}
    j_scores = [r.score for r in qual_records if r.years_bin == "初级(<10年)"]
    s_scores = [r.score for r in qual_records if r.years_bin == "高级(≥10年)"]
    _, p_years = mann_whitney(j_scores, s_scores)
    tests["执业年限 评分分布"] = f"Mann-Whitney U, p={p_years:.4g}" if not np.isnan(p_years) else "样本不足"

    j_unc = [1 if r.answer == "不确定" else 0 for r in qual_records if r.years_bin == "初级(<10年)"]
    s_unc = [1 if r.answer == "不确定" else 0 for r in qual_records if r.years_bin == "高级(≥10年)"]
    if j_unc and s_unc:
        _, p_unc = stats.mannwhitneyu(j_unc, s_unc, alternative="two-sided")
        tests["执业年限 不确定率"] = f"Mann-Whitney U, p={p_unc:.4g}"

    # Figures
    plot_cohort_overview(qual_records, users)
    plot_composite_dashboard(years_stats, title_stats, hospital_stats)
    plot_strategy_panel(years_stats, title_stats, hospital_stats)
    plot_metrics_bars(years_stats, title="执业年限分层 — 诊断性能", stem="eda_metrics_years", order=years_order)
    plot_metrics_bars(title_stats, title="职称分层 — 诊断性能", stem="eda_metrics_title", order=title_order)
    plot_metrics_bars(hospital_stats, title="医院分级 — 诊断性能", stem="eda_metrics_hospital", order=hospital_order[:3])
    plot_answer_heatmap(years_stats, title="执业年限 — 五档答题分布 (%)", stem="eda_answerdist_years", order=years_order)
    plot_answer_heatmap(title_stats, title="职称分层 — 五档答题分布 (%)", stem="eda_answerdist_title", order=title_order)
    plot_answer_heatmap(hospital_stats, title="医院分级 — 五档答题分布 (%)", stem="eda_answerdist_hospital", order=hospital_order[:3])
    plot_score_violin(qual_records, group_key="years_bin", title="执业年限 — 评分分布", stem="eda_violin_years", order=years_order)
    plot_score_violin(qual_records, group_key="title_tier", title="职称分层 — 评分分布", stem="eda_violin_title", order=title_order)
    plot_score_violin(qual_records, group_key="hospital_tier", title="医院分级 — 评分分布", stem="eda_violin_hospital", order=hospital_order[:3])

    excel_path = write_excel(
        years_stats=years_stats,
        title_stats=title_stats,
        hospital_stats=hospital_stats,
        records=qual_records,
        tests=tests,
    )

    summary = {
        "qualified_physicians": len(qual),
        "total_answers": len(qual_records),
        "years": {g.name: {"n": g.n_physicians, "auc": g.auc, "accuracy": g.accuracy, "uncertain_rate": g.uncertain_rate} for g in years_stats},
        "title": {g.name: {"n": g.n_physicians, "auc": g.auc, "accuracy": g.accuracy, "uncertain_rate": g.uncertain_rate} for g in title_stats},
        "hospital": {g.name: {"n": g.n_physicians, "auc": g.auc, "accuracy": g.accuracy, "uncertain_rate": g.uncertain_rate} for g in hospital_stats},
        "excel": str(excel_path),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "eda_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="生产环境 EDA + Nature 出图")
    parser.parse_args()
    summary = run_eda()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
