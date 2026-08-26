# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy"]
# ///
"""Publication figures — Nature-grade English multi-panel plots."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

import matplotlib as mpl
import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

if TYPE_CHECKING:
    from scripts.pub_stratified_analysis import PubRecord, StratumReport

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "output" / "pub"
SUPP_DIR = OUT_DIR / "supplementary"

# Paper-inspired clinical palette: warm neutrals with restrained teal/cyan,
# coral, yellow and lilac accents.  ponytail: one shared palette keeps the
# main and extended figures visually aligned; split it only if semantics diverge.
PALETTE = {
    "ink": "#222222",
    "blue_main": "#6B8EC4",
    "blue_secondary": "#95B7D4",
    "blue_soft": "#C4DCE5",
    "teal": "#2AA89B",
    "lilac": "#A894C0",
    "violet": "#856B9B",
    "gold": "#F2DF70",
    "peach": "#E7B48A",
    "green_soft": "#A7CC99",
    "green_mid": "#6AB08C",
    "rose": "#E36B57",
    "rose_soft": "#F0B2A3",
    "neutral_light": "#ECE9E0",
    "neutral_mid": "#94948F",
    "neutral_dark": "#4D4B46",
    "grid": "#E6E4DE",
}

GROUP_COLORS = {
    "初级(<10年)": PALETTE["blue_soft"],
    "高级(≥10年)": PALETTE["blue_main"],
    "初级": PALETTE["blue_secondary"],
    "中级": PALETTE["teal"],
    "高级": PALETTE["blue_main"],
    "三甲医院": PALETTE["blue_main"],
    "其他医院": PALETTE["neutral_mid"],
    "广西": PALETTE["blue_secondary"],
    "江西": PALETTE["teal"],
    "山东": PALETTE["rose_soft"],
    "陕西": PALETTE["gold"],
    "ThyroPADA": PALETTE["rose"],
}

# Short tick labels for dense Nature panels.
# Years-of-practice keeps Junior/Senior; professional title uses Primary /
# Intermediate / Advanced so the two strata never share junior/senior wording.
LABEL_EN: dict[str, str] = {
    "初级(<10年)": "Junior",
    "高级(≥10年)": "Senior",
    "初级": "Primary",
    "中级": "Intermediate",
    "高级": "Advanced",
    "三甲医院": "Class III-A",
    "其他医院": "Other hospitals",
    "广西": "Guangxi",
    "江西": "Jiangxi",
    "山东": "Shandong",
    "陕西": "Shaanxi",
    "北京": "Beijing",
    "福建": "Fujian",
    "其他地区": "Other regions",
    "执业年限": "Years",
    "职称": "Title",
    "医院": "Hospital",
    "地区": "Region",
    "ThyroPADA": "ThyroPADA",
}

LABEL_EN_FULL: dict[str, str] = {
    "初级(<10年)": "Junior (<10 y)",
    "高级(≥10年)": "Senior (≥10 y)",
    "初级": "Primary",
    "中级": "Intermediate",
    "高级": "Advanced",
    "三甲医院": "Class III Grade A",
    "其他医院": "Other hospitals",
    "广西": "Guangxi",
    "江西": "Jiangxi",
    "山东": "Shandong",
    "陕西": "Shaanxi",
    "北京": "Beijing",
    "福建": "Fujian",
    "其他地区": "Other regions",
    "ThyroPADA": "ThyroPADA",
}

# ISO A4 portrait in inches — supplementary pages keep fixed page geometry
# (no bbox_inches="tight") so the PDF is literally A4.
A4_PORTRAIT_IN = (8.27, 11.69)

# Colorblind-safer diverging ordinal (blue → grey → warm)
ANSWER_ORDER = ["确定不是癌", "倾向不是癌", "不确定", "倾向是癌", "确定是癌"]
ANSWER_EN = [
    "Def. benign",
    "Prob. benign",
    "Uncertain",
    "Prob. malignant",
    "Def. malignant",
]
ANSWER_EN_FULL = [
    "Definitely benign",
    "Probably benign",
    "Uncertain",
    "Probably malignant",
    "Definitely malignant",
]
ANSWER_COLORS = [
    "#4B7EA8",
    "#9FC4D7",
    "#D6D8D4",
    "#E4B17C",
    "#D8654E",
]

YEARS_ORDER = ["初级(<10年)", "高级(≥10年)"]
TITLE_ORDER = ["初级", "中级", "高级"]
HOSPITAL_ORDER = ["三甲医院", "其他医院"]
HOSPITAL_ORDER_PUB = ["三甲医院", "其他医院"]
REGION_ORDER = ["江西", "广西", "山东", "陕西"]

# Short English labels for center-level forest (keeps CJK out of axis ticks).
CENTER_LABEL_EN: dict[str, str] = {
    "烟台毓璜顶医院": "Yantai Yuhuangding",
    "桂林医科大学第一附属医院": "Guilin Med U 1st",
    "桂林医科大学第二附属医院": "Guilin Med U 2nd",
    "桂林医学院第二附属医院": "Guilin Med Coll 2nd",
    "九江学院附属医院": "Jiujiang Univ Affil.",
    "南昌大学第二附属医院": "Nanchang U 2nd Affil.",
    "延安市人民医院": "Yan'an People's",
    "江西省妇幼保健院": "Jiangxi Maternity",
    "兵器工业总医院": "Ordnance Industry Gen.",
    "西安北环医院": "Xi'an Beihuan",
    "西北大学第一医院": "Northwest U 1st",
    "赣医一附院": "Gannan Med U 1st",
    "南昌": "Nanchang (unspec.)",
    "井冈山大学附属医院": "Jinggangshan U Affil.",
    "龙南市第一人民医院": "Longnan 1st People's",
    "北京天坛医院": "Beijing Tiantan",
    "核工业四一七医院": "Nuclear Ind. 417",
    "福建医科大学附属第二医院": "Fujian Med U 2nd",
    "金湖县人民医院": "Jinhu County People's",
    "上海市同仁医院": "Shanghai Tongren",
}

SECONDARY_METRICS = [
    ("Accuracy", "accuracy", "accuracy_ci"),
    ("Sensitivity", "sensitivity", "sensitivity_ci"),
    ("Specificity", "specificity", "specificity_ci"),
    ("PPV", "ppv", None),
    ("NPV", "npv", None),
]

HEAT_CMAP = LinearSegmentedColormap.from_list(
    "nature_heat",
    ["#F3F0E8", "#D9E9E6", "#9CCFC5", "#5CA69D", "#2E6E73"],
)


def label_en(name: str, *, full: bool = False) -> str:
    table = LABEL_EN_FULL if full else LABEL_EN
    return table.get(name, name)


def setup_nature_style() -> None:
    mpl.use("Agg", force=False)
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "Liberation Sans"],
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 7.5,
            "axes.labelsize": 7.5,
            "axes.titlesize": 7.5,
            "legend.fontsize": 6,
            "xtick.labelsize": 6.5,
            "ytick.labelsize": 6.5,
            "axes.linewidth": 0.6,
            "xtick.major.width": 0.6,
            "ytick.major.width": 0.6,
            "xtick.major.size": 2.5,
            "ytick.major.size": 2.5,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "axes.unicode_minus": False,
            "figure.dpi": 150,
            "savefig.dpi": 600,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": PALETTE["ink"],
            "text.color": PALETTE["ink"],
            "axes.labelcolor": PALETTE["ink"],
            "xtick.color": PALETTE["ink"],
            "ytick.color": PALETTE["ink"],
        }
    )


def _panel_label(ax: plt.Axes, letter: str, *, x: float = -0.08, y: float = 1.08) -> None:
    ax.text(
        x,
        y,
        letter,
        transform=ax.transAxes,
        fontsize=8.5,
        fontweight="bold",
        va="bottom",
        ha="left",
        clip_on=False,
    )


def _style_ax(ax: plt.Axes) -> None:
    ax.spines["left"].set_linewidth(0.6)
    ax.spines["bottom"].set_linewidth(0.6)
    ax.tick_params(direction="out", length=2.5, width=0.6, pad=2)


def _add_source_note(fig: plt.Figure, text: str) -> None:
    fig.text(
        0.01,
        0.008,
        text,
        ha="left",
        va="bottom",
        fontsize=5.5,
        color=PALETTE["neutral_mid"],
    )


def save_pub(fig: plt.Figure, stem: Path) -> None:
    stem.parent.mkdir(parents=True, exist_ok=True)
    for ext in (".svg", ".pdf", ".png", ".tiff"):
        path = stem.with_suffix(ext)
        try:
            fig.savefig(path, bbox_inches="tight", dpi=600, facecolor="white", pad_inches=0.02)
        except OSError:
            continue


def save_pub_a4(fig: plt.Figure, stem: Path) -> None:
    """Save a fixed A4 page (portrait). Do not crop with bbox_inches=tight."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    fig.set_size_inches(*A4_PORTRAIT_IN)
    for ext in (".svg", ".pdf", ".png", ".tiff"):
        path = stem.with_suffix(ext)
        try:
            fig.savefig(path, dpi=600, facecolor="white")
        except OSError:
            continue


def _ordered_reports(reports: list[StratumReport], order: list[str]) -> list[StratumReport]:
    by_name = {r.name: r for r in reports}
    return [by_name[n] for n in order if n in by_name]


def _auc_point(report: StratumReport) -> float:
    _, point, _ = report.auc_ci
    if point is None or np.isnan(point):
        point = report.auc
    return float(point or 0)


def _auc_yerr(report: StratumReport, point: float) -> tuple[float, float]:
    lo, _, hi = report.auc_ci
    if np.isnan(lo) or np.isnan(hi):
        return 0.0, 0.0
    return max(0.0, point - lo), max(0.0, hi - point)


def _pct_yerr(lo: float | None, hi: float | None, point_pct: float) -> tuple[float, float]:
    """Wilson / rate CIs are stored as fractions [0,1]; plotted values are percentages."""
    if lo is None or hi is None or np.isnan(lo) or np.isnan(hi):
        return 0.0, 0.0
    lo_pct = lo * 100.0 if lo <= 1.0 + 1e-9 else lo
    hi_pct = hi * 100.0 if hi <= 1.0 + 1e-9 else hi
    return max(0.0, point_pct - lo_pct), max(0.0, hi_pct - point_pct)


def _errorbar(ax: plt.Axes, x: float, y: float, err_lo: float, err_hi: float) -> None:
    if err_lo <= 0 and err_hi <= 0:
        return
    ax.errorbar(
        x,
        y,
        yerr=[[err_lo], [err_hi]],
        fmt="none",
        ecolor=PALETTE["ink"],
        elinewidth=0.7,
        capsize=2.2,
        capthick=0.7,
        zorder=5,
    )


def _annotate_bars(
    ax: plt.Axes,
    bars,
    *,
    values: list[float] | None = None,
    fmt: str = "{:.0f}",
    fontsize: float = 5,
    yerr_hi: list[float] | None = None,
    dy: float | None = None,
    rotation: float = 0,
    inside: bool = False,
) -> None:
    """Label vertical bars with their values."""
    ylim = ax.get_ylim()
    span = ylim[1] - ylim[0]
    auto_dy = dy if dy is not None else span * 0.015
    for i, bar in enumerate(bars):
        height = bar.get_height()
        if values is not None:
            val = values[i]
        else:
            val = height
        if val is None or (isinstance(val, float) and np.isnan(val)):
            continue
        x = bar.get_x() + bar.get_width() / 2
        extra = yerr_hi[i] if yerr_hi is not None else 0.0
        if inside and height > span * 0.12:
            y = height * 0.5
            va = "center"
            color = "white"
        else:
            y = height + extra + auto_dy
            va = "bottom"
            color = PALETTE["ink"]
        ax.text(
            x,
            y,
            fmt.format(val),
            ha="center",
            va=va,
            fontsize=fontsize,
            color=color,
            rotation=rotation,
            zorder=6,
            clip_on=False,
        )


def format_pvalue(p: float | None, *, digits: int = 3) -> str:
    """Compact Nature-style p-value label."""
    if p is None:
        return "n.a."
    try:
        value = float(p)
    except (TypeError, ValueError):
        return "n.a."
    if value != value:  # NaN
        return "n.a."
    if value < 0.001:
        return "P<0.001"
    return f"P={value:.{digits}f}"


def _sig_bracket(
    ax,
    x1: float,
    x2: float,
    y: float,
    text: str,
    *,
    tip: float = 0.012,
    fontsize: float = 4.6,
) -> None:
    """Draw a significance bracket between two x positions at height y."""
    ax.plot(
        [x1, x1, x2, x2],
        [y, y + tip, y + tip, y],
        color=PALETTE["ink"],
        linewidth=0.55,
        solid_capstyle="butt",
        clip_on=False,
        zorder=5,
    )
    ax.text(
        0.5 * (x1 + x2),
        y + tip + 0.002,
        text,
        ha="center",
        va="bottom",
        fontsize=fontsize,
        color=PALETTE["ink"],
        clip_on=False,
        zorder=6,
    )


def format_ptrend(p: float | None) -> str:
    """Label for an ordinal trend test on the AUC panel."""
    raw = format_pvalue(p)
    if raw.startswith("P="):
        return f"P_trend={raw[2:]}"
    if raw.startswith("P<"):
        return f"P_trend<{raw[2:]}"
    return f"P_trend={raw}"


def _annotate_auc_pvalues(
    ax,
    ordered: list[StratumReport],
    auc_vals: list[float],
    *,
    human_pairs: list[dict] | None = None,
    thyropada_pairs: list[dict] | None = None,
    trend_p: float | None = None,
) -> float:
    """Annotate AUC panel with a single ordered-group P_trend (preferred) or legacy pairs."""
    del thyropada_pairs  # pairwise ThyroPADA callouts removed from figures
    name_to_x = {report.name: float(i) for i, report in enumerate(ordered)}
    y_hi = max(auc_vals) if auc_vals else 0.9
    cursor = min(0.995, y_hi + 0.045)
    tip = 0.010 if len(ordered) <= 3 else 0.008

    # Bracket spans physician strata only; ThyroPADA is an external reference bar.
    xs = [
        name_to_x[r.name]
        for r in ordered
        if r.name in name_to_x and r.name != "ThyroPADA"
    ]
    if trend_p is not None and len(xs) >= 2:
        _sig_bracket(
            ax,
            min(xs),
            max(xs),
            cursor,
            format_ptrend(trend_p),
            tip=tip,
            fontsize=5.0,
        )
        cursor += tip + 0.032
        return max(cursor + 0.02, y_hi + 0.10)

    pairs = list(human_pairs or [])

    def span_key(pair: dict) -> tuple[int, float]:
        a = name_to_x.get(str(pair.get("group_a")))
        b = name_to_x.get(str(pair.get("group_b")))
        if a is None or b is None:
            return (99, 99.0)
        return (int(abs(b - a)), float(min(a, b)))

    for pair in sorted(pairs, key=span_key):
        a_name = str(pair.get("group_a"))
        b_name = str(pair.get("group_b"))
        if a_name not in name_to_x or b_name not in name_to_x:
            continue
        x1, x2 = name_to_x[a_name], name_to_x[b_name]
        p_disp = pair.get("p_adj", pair.get("p"))
        _sig_bracket(ax, x1, x2, cursor, format_pvalue(p_disp), tip=tip)
        cursor += tip + 0.028

    return max(cursor + 0.02, y_hi + 0.10)


def _draw_performance_data_table(ax, ordered: list[StratumReport]) -> None:
    """Compact English data table for the AUC panel groups."""
    ax.set_axis_off()
    headers = ["Group", "AUC", "95% CI", "Phys.", "Items"]
    cells: list[list[str]] = []
    for report in ordered:
        auc = _auc_point(report)
        lo, _, hi = report.auc_ci
        if report.name == "ThyroPADA" or any(np.isnan(v) for v in (lo, hi)):
            ci_txt = "—"
        else:
            ci_txt = f"{lo:.3f}–{hi:.3f}"
        phys = "—" if report.name == "ThyroPADA" else str(report.n_physicians)
        cells.append(
            [
                label_en(report.name),
                f"{auc:.3f}",
                ci_txt,
                phys,
                f"{report.n_answers:,}",
            ]
        )

    table = ax.table(
        cellText=cells,
        colLabels=headers,
        loc="center",
        cellLoc="center",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(5.2)
    table.scale(1.0, 1.35)
    for (row, _col), cell in table.get_celld().items():
        cell.set_linewidth(0.4)
        cell.set_edgecolor(PALETTE["grid"])
        if row == 0:
            cell.set_facecolor("#F2F2F2")
            cell.set_text_props(fontweight="bold", color=PALETTE["ink"])
        else:
            name = ordered[row - 1].name
            if name == "ThyroPADA":
                cell.set_facecolor("#FCEDEA")
            else:
                cell.set_facecolor("white")
    ax.set_title("Summary data", loc="left", fontsize=7, pad=3, color=PALETTE["neutral_dark"])
    _panel_label(ax, "b", x=-0.08, y=1.05)


def plot_performance_dimension(
    reports: list[StratumReport],
    order: list[str],
    *,
    figure_title: str,
    panel_label: str,
    stem: Path,
    human_auc_pairs: list[dict] | None = None,
    thyropada_auc_pairs: list[dict] | None = None,
    trend_p: float | None = None,
) -> Path:
    """Compact performance figure: six grouped metrics, no summary table or footnote."""
    del panel_label
    del human_auc_pairs
    del thyropada_auc_pairs
    setup_nature_style()
    ordered = _ordered_reports(reports, order)
    if not ordered:
        raise ValueError(f"No reports for {stem.name}")

    n_groups = len(ordered)
    metric_specs: list[tuple[str, str, str | None, bool]] = [
        ("AUC", "auc", None, True),
        ("Accuracy", "accuracy", "accuracy_ci", False),
        ("Sensitivity", "sensitivity", "sensitivity_ci", False),
        ("Specificity", "specificity", "specificity_ci", False),
        ("PPV", "ppv", None, False),
        ("NPV", "npv", None, False),
    ]
    n_metrics = len(metric_specs)

    fig = plt.figure(figsize=(7.2, 2.55))
    ax = fig.add_subplot(111)
    x = np.arange(n_metrics)
    width = 0.72 / max(n_groups, 1)

    for i, report in enumerate(ordered):
        vals: list[float] = []
        yerr_lo: list[float] = []
        yerr_hi: list[float] = []
        for _label, attr, ci_attr, is_auc in metric_specs:
            if is_auc:
                val = _auc_point(report) * 100.0
                err_lo, err_hi = _auc_yerr(report, _auc_point(report))
                vals.append(val)
                yerr_lo.append(err_lo * 100.0)
                yerr_hi.append(err_hi * 100.0)
            else:
                val = (getattr(report, attr) or 0) * 100.0
                vals.append(val)
                if ci_attr and hasattr(report, ci_attr):
                    lo, hi = getattr(report, ci_attr)
                    el, eh = _pct_yerr(lo, hi, val)
                else:
                    el, eh = 0.0, 0.0
                yerr_lo.append(el)
                yerr_hi.append(eh)
        offset = (i - (n_groups - 1) / 2) * width
        color = GROUP_COLORS.get(report.name, PALETTE["neutral_mid"])
        bars = ax.bar(
            x + offset,
            vals,
            width,
            label=label_en(report.name, full=True),
            color=color,
            edgecolor="white",
            linewidth=0.4,
            zorder=3,
        )
        for j, bar in enumerate(bars):
            _errorbar(
                ax,
                bar.get_x() + bar.get_width() / 2,
                vals[j],
                yerr_lo[j],
                yerr_hi[j],
            )
        _annotate_bars(
            ax,
            bars,
            values=vals,
            fmt="{:.0f}",
            fontsize=5.2,
            yerr_hi=yerr_hi,
            dy=1.5,
        )

    ax.set_xticks(x)
    ax.set_xticklabels([m[0] for m in metric_specs], fontsize=7)
    ax.set_ylim(0, 118)
    ax.set_ylabel("Value (%)")
    _panel_label(ax, "a", x=-0.04, y=1.04)
    _style_ax(ax)
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.02),
        ncol=min(n_groups, 5),
        fontsize=6,
        frameon=False,
        handlelength=1.0,
        columnspacing=1.1,
        borderaxespad=0.0,
    )
    if trend_p is not None:
        physician_groups = sum(report.name != "ThyroPADA" for report in ordered)
        first_center = (-(n_groups - 1) / 2) * width
        last_center = (physician_groups - 1 - (n_groups - 1) / 2) * width
        bracket_left = x[0] + first_center - width / 2
        bracket_right = x[0] + last_center + width / 2
        ax.plot(
            [bracket_left, bracket_left, bracket_right, bracket_right],
            [104, 106, 106, 104],
            color=PALETTE["ink"],
            linewidth=0.6,
            label="_ptrend_bracket",
            clip_on=False,
        )
        ax.text(
            (bracket_left + bracket_right) / 2,
            109,
            format_ptrend(trend_p),
            ha="center",
            va="bottom",
            fontsize=6.5,
            color=PALETTE["ink"],
        )

    fig.suptitle(figure_title, x=0.01, y=0.995, ha="left", fontweight="bold", fontsize=8.5)
    fig.subplots_adjust(left=0.07, right=0.985, top=0.82, bottom=0.14)
    save_pub(fig, stem)
    plt.close(fig)
    return stem

def _with_thyropada(
    reports: list[StratumReport],
    order: list[str],
    *,
    thyropada: StratumReport | None,
) -> tuple[list[StratumReport], list[str]]:
    """Append pooled ThyroPADA as a comparator bar beside physician strata."""
    out_reports = list(reports)
    out_order = list(order)
    if thyropada is not None:
        out_reports.append(thyropada)
        out_order.append("ThyroPADA")
    return out_reports, out_order


def plot_figure2_performance_years(
    stratum_reports_by_dim: dict[str, list[StratumReport]],
    *,
    thyropada: StratumReport | None = None,
    human_auc_pairs: list[dict] | None = None,
    thyropada_auc_pairs: list[dict] | None = None,
    trend_p: float | None = None,
) -> Path:
    del human_auc_pairs, thyropada_auc_pairs
    reports, order = _with_thyropada(
        stratum_reports_by_dim.get("执业年限", []),
        YEARS_ORDER,
        thyropada=thyropada,
    )
    return plot_performance_dimension(
        reports,
        order,
        figure_title="Diagnostic performance by years of practice",
        panel_label="",
        stem=OUT_DIR / "figure2_performance_years",
        trend_p=trend_p,
    )


def plot_figure2_performance_title(
    stratum_reports_by_dim: dict[str, list[StratumReport]],
    *,
    thyropada: StratumReport | None = None,
    human_auc_pairs: list[dict] | None = None,
    thyropada_auc_pairs: list[dict] | None = None,
    trend_p: float | None = None,
) -> Path:
    del human_auc_pairs, thyropada_auc_pairs
    reports, order = _with_thyropada(
        stratum_reports_by_dim.get("职称", []),
        TITLE_ORDER,
        thyropada=thyropada,
    )
    return plot_performance_dimension(
        reports,
        order,
        figure_title="Diagnostic performance by professional rank",
        panel_label="",
        stem=OUT_DIR / "figure2_performance_title",
        trend_p=trend_p,
    )


def plot_figure2_performance_region(
    stratum_reports_by_dim: dict[str, list[StratumReport]],
    *,
    thyropada: StratumReport | None = None,
    human_auc_pairs: list[dict] | None = None,
    thyropada_auc_pairs: list[dict] | None = None,
    trend_p: float | None = None,
) -> Path:
    del human_auc_pairs, thyropada_auc_pairs
    reports, order = _with_thyropada(
        stratum_reports_by_dim.get("地区", []),
        REGION_ORDER,
        thyropada=thyropada,
    )
    return plot_performance_dimension(
        reports,
        order,
        figure_title="Diagnostic performance by geographic region",
        panel_label="",
        stem=OUT_DIR / "figure2_performance_region",
        trend_p=trend_p,
    )


def plot_figure2_performance_hospital(
    stratum_reports_by_dim: dict[str, list[StratumReport]],
    *,
    thyropada: StratumReport | None = None,
    human_auc_pairs: list[dict] | None = None,
    thyropada_auc_pairs: list[dict] | None = None,
) -> Path:
    """Legacy hospital-tier panel (exploratory); main text uses region."""
    reports, order = _with_thyropada(
        stratum_reports_by_dim.get("医院", []),
        HOSPITAL_ORDER_PUB,
        thyropada=thyropada,
    )
    return plot_performance_dimension(
        reports,
        order,
        figure_title="Diagnostic performance by hospital tier",
        panel_label="",
        stem=OUT_DIR / "figure2_performance_hospital",
        human_auc_pairs=human_auc_pairs,
        thyropada_auc_pairs=thyropada_auc_pairs,
    )


def plot_figure2_center_forest(
    center_reports: list[StratumReport],
    *,
    thyropada: StratumReport | None = None,
) -> Path:
    """Center-level AUC forest with ThyroPADA as a vertical reference."""
    setup_nature_style()
    rows = [r for r in center_reports if r.auc is not None]
    if not rows:
        raise ValueError("No center reports for figure2_center_forest")

    n = len(rows)
    fig_h = max(3.6, 0.95 + n * 0.28)
    fig, ax = plt.subplots(figsize=(7.2, fig_h))
    y_pos = np.arange(n)

    for i, report in enumerate(rows):
        auc = float(report.auc or 0.0)
        lo, _, hi = report.auc_ci
        color = PALETTE["blue_main"] if report.n_physicians >= 2 else PALETTE["neutral_mid"]
        ax.plot(
            auc,
            i,
            "o",
            color=color,
            markersize=4.4,
            zorder=3,
            markeredgecolor="white",
            markeredgewidth=0.35,
        )
        if not (np.isnan(lo) or np.isnan(hi)):
            ax.plot([lo, hi], [i, i], "-", color=color, linewidth=1.15, zorder=2, solid_capstyle="round")

    thy_auc = float(thyropada.auc) if thyropada is not None and thyropada.auc is not None else None
    if thy_auc is not None:
        ax.axvline(
            thy_auc,
            color=PALETTE["rose"],
            linewidth=1.35,
            linestyle=(0, (4, 2)),
            zorder=1,
            label=f"ThyroPADA ({thy_auc:.3f})",
        )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(
        [
            f"{CENTER_LABEL_EN.get(r.name, r.name)}  (n={r.n_physicians}, {r.n_answers:,})"
            for r in rows
        ],
        fontsize=5.6,
    )
    ax.set_xlabel("AUC (95% CI)")
    ax.set_xlim(0.45, 1.02)
    ax.axvline(0.5, color=PALETTE["neutral_light"], linewidth=0.55, linestyle=(0, (3, 2)), zorder=0)
    ax.invert_yaxis()
    ax.set_title("Per-center pooled AUC", loc="left", fontsize=7, pad=4, color=PALETTE["neutral_dark"])
    _panel_label(ax, "a", x=-0.34, y=1.02)
    _style_ax(ax)
    legend_handles = [
        Patch(facecolor=PALETTE["blue_main"], edgecolor="white", label="≥2 physicians (cluster CI)"),
        Patch(facecolor=PALETTE["neutral_mid"], edgecolor="white", label="1 physician (item CI)"),
    ]
    if thy_auc is not None:
        legend_handles.append(
            Patch(facecolor=PALETTE["rose"], edgecolor="white", label=f"ThyroPADA ({thy_auc:.3f})")
        )
    ax.legend(handles=legend_handles, loc="lower right", fontsize=5.3, frameon=False)
    fig.suptitle(
        "Diagnostic performance by hospital center",
        x=0.01,
        ha="left",
        fontweight="bold",
        fontsize=8,
        y=0.995,
    )
    _add_source_note(
        fig,
        "Each row is one work hospital. Multi-physician centers: physician-clustered bootstrap 95% CI; "
        "single-physician centers: item bootstrap 95% CI. Dashed red: pooled ThyroPADA on Web-2000 "
        "(external reference, not center-matched).",
    )
    fig.subplots_adjust(left=0.38, right=0.98, top=0.90, bottom=0.12)
    stem = OUT_DIR / "figure2_center_forest"
    save_pub(fig, stem)
    plt.close(fig)
    return stem


def plot_figure2_center_forest_polished(
    center_reports: list[StratumReport],
    *,
    thyropada: StratumReport | None = None,
    stem: Path | None = None,
    show_metadata: bool = True,
) -> Path:
    """Render a publication-ready center forest without changing the legacy figure.

    The data and CI definitions are identical to :func:`plot_figure2_center_forest`.
    This version separates hospital labels from the forest, adds a point-estimate
    column, and moves the external ThyroPADA reference into a direct annotation.
    Set ``show_metadata=False`` for a minimal AUC-only presentation.
    """
    setup_nature_style()
    rows = [r for r in center_reports if r.auc is not None]
    if not rows:
        raise ValueError("No center reports for polished center forest")

    n = len(rows)
    default_stem = (
        OUT_DIR / "figure2_center_forest_polished"
        if show_metadata
        else OUT_DIR / "figure2_center_forest_auc_focus"
    )
    stem = stem or default_stem
    focus_color = "#435C84"
    multi_color = "#435C84"
    single_color = "#9AA4AA"
    benchmark_color = "#C94F4F"
    stripe_color = "#F6F8FA"
    meta_color = "#68757E"

    fig = plt.figure(figsize=(10.6, max(5.1, 1.45 + n * 0.34)))
    grid = fig.add_gridspec(
        1,
        3,
        width_ratios=[2.55, 5.9, 0.62],
        left=0.055,
        right=0.985,
        top=0.84,
        bottom=0.11,
        wspace=0.025,
    )
    ax_lab = fig.add_subplot(grid[0, 0])
    ax = fig.add_subplot(grid[0, 1], sharey=ax_lab)
    ax_val = fig.add_subplot(grid[0, 2], sharey=ax_lab)

    for i in range(n):
        if i % 2 == 0:
            for panel in (ax_lab, ax, ax_val):
                panel.axhspan(i - 0.47, i + 0.47, color=stripe_color, zorder=0)

    y_pos = np.arange(n)
    for i, report in enumerate(rows):
        auc = float(report.auc)
        lo, _, hi = report.auc_ci
        color = (
            (multi_color if report.n_physicians >= 2 else single_color)
            if show_metadata
            else focus_color
        )
        label = CENTER_LABEL_EN.get(report.name, report.name)
        if show_metadata:
            physician_word = "physician" if report.n_physicians == 1 else "physicians"
            ax_lab.text(
                0.0,
                i - 0.11,
                label,
                fontsize=7.2,
                fontweight="bold" if report.n_physicians >= 2 else "normal",
                color=PALETTE["neutral_dark"],
                va="center",
                ha="left",
            )
            ax_lab.text(
                0.0,
                i + 0.18,
                f"n={report.n_physicians} {physician_word} · {report.n_answers:,} answers",
                fontsize=5.5,
                color=meta_color,
                va="center",
                ha="left",
            )
            ax_lab.scatter(
                [0.985],
                [i],
                s=20,
                color=color,
                edgecolors="white",
                linewidths=0.5,
                zorder=3,
            )
        else:
            ax_lab.text(
                0.0,
                i,
                label,
                fontsize=7.4,
                color=PALETTE["neutral_dark"],
                va="center",
                ha="left",
            )

        if not (np.isnan(lo) or np.isnan(hi)):
            ax.plot(
                [lo, hi],
                [i, i],
                color=color,
                linewidth=2.4,
                solid_capstyle="round",
                zorder=2,
            )
        ax.scatter(
            [auc],
            [i],
            s=48,
            color=color,
            edgecolors="white",
            linewidths=0.9,
            zorder=3,
        )
        ax_val.text(
            0.50,
            i,
            f"{auc:.2f}",
            fontsize=6.8,
            fontweight="bold" if not show_metadata or report.n_physicians >= 2 else "normal",
            color=color,
            va="center",
            ha="center",
        )

    thy_auc = float(thyropada.auc) if thyropada is not None and thyropada.auc is not None else None
    if thy_auc is not None:
        ax.axvline(
            thy_auc,
            color=benchmark_color,
            linewidth=2.0,
            linestyle=(0, (4, 2)),
            zorder=1,
        )
        if show_metadata:
            ax.text(
                thy_auc,
                -0.75,
                f"ThyroPADA benchmark\n{thy_auc:.3f}",
                color=benchmark_color,
                fontsize=6.1,
                fontweight="bold",
                ha="center",
                va="bottom",
                clip_on=False,
            )

    ax.axvline(0.5, color="#D6DEE3", linewidth=0.8, linestyle=(0, (3, 2)), zorder=0)
    ax.set_xlim(0.45, 1.0)
    ax.set_xticks(np.arange(0.5, 1.01, 0.1))
    ax.set_xlabel("AUC (95% CI)", labelpad=5)
    ax.set_ylim(n - 0.5, -1.0)
    ax.grid(axis="x", color="#E8EDF0", linewidth=0.45, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", left=False, labelleft=False)
    ax.yaxis.set_ticks(y_pos)
    ax_lab.set_xlim(0.0, 1.0)
    ax_lab.set_ylim(n - 0.5, -1.0)
    ax_lab.axis("off")
    ax_val.set_xlim(0.0, 1.0)
    ax_val.set_ylim(n - 0.5, -1.0)
    ax_val.axis("off")

    ax_lab.text(
        0.0,
        -0.82,
        "WORK HOSPITAL",
        fontsize=5.8,
        fontweight="bold",
        color=PALETTE["neutral_mid"],
        va="bottom",
        ha="left",
    )
    ax.text(
        0.0,
        1.055,
        "Pooled AUC (95% CI)",
        transform=ax.transAxes,
        fontsize=7.8,
        fontweight="bold",
        color=PALETTE["neutral_dark"],
        va="bottom",
        ha="left",
    )
    ax_val.text(
        0.50,
        -0.82,
        "POINT\nAUC",
        fontsize=5.8,
        fontweight="bold",
        color=PALETTE["neutral_mid"],
        va="bottom",
        ha="center",
    )
    _style_ax(ax)

    legend_handles: list[Line2D] = []
    if show_metadata:
        legend_handles.extend(
            [
                Line2D(
                    [0],
                    [0],
                    color=multi_color,
                    marker="o",
                    markersize=4.8,
                    linewidth=2.0,
                    markeredgecolor="white",
                    markeredgewidth=0.6,
                    label="≥2 physicians · clustered CI",
                ),
                Line2D(
                    [0],
                    [0],
                    color=single_color,
                    marker="o",
                    markersize=4.8,
                    linewidth=2.0,
                    markeredgecolor="white",
                    markeredgewidth=0.6,
                    label="1 physician · item CI",
                ),
            ]
        )
    if thy_auc is not None:
        legend_handles.append(
            Line2D(
                [0],
                [0],
                color=benchmark_color,
                linewidth=2.0,
                linestyle=(0, (4, 2)),
                label=f"ThyroPADA ({thy_auc:.3f})",
            )
        )
    if legend_handles:
        fig.legend(
            handles=legend_handles,
            loc="upper right",
            bbox_to_anchor=(0.985, 0.965),
            ncol=3 if show_metadata else 1,
            fontsize=6.2,
            frameon=False,
            handlelength=2.0,
            columnspacing=1.2,
        )
    title = "Center-level diagnostic performance" if show_metadata else "Center-level AUC"
    subtitle = (
        "Hospital centers ranked by point estimate; ThyroPADA is shown as an external benchmark."
        if show_metadata
        else "Hospital centers ranked by pooled AUC; points show estimates and horizontal bars show 95% CIs."
    )
    fig.text(
        0.055,
        0.975,
        title,
        fontsize=10.5,
        fontweight="bold",
        color=PALETTE["ink"],
        va="top",
        ha="left",
    )
    fig.text(
        0.055,
        0.938,
        subtitle,
        fontsize=6.7,
        color=meta_color,
        va="top",
        ha="left",
    )
    _add_source_note(
        fig,
        (
            "CI: physician-clustered bootstrap for multi-physician centers; "
            "item bootstrap for single-physician centers. "
            "ThyroPADA benchmark is pooled on Web-2000 and is not center-matched."
            if show_metadata
            else "Horizontal bars show 95% CIs; ThyroPADA is a pooled external benchmark on Web-2000."
        ),
    )
    save_pub(fig, stem)
    plt.close(fig)
    return stem


def plot_figure2_center_bar_auc(
    center_reports: list[StratumReport],
    *,
    thyropada: StratumReport | None = None,
    stem: Path | None = None,
) -> Path:
    """Render a horizontal bar chart focused on center-level AUC estimates."""
    setup_nature_style()
    rows = [r for r in center_reports if r.auc is not None]
    if not rows:
        raise ValueError("No center reports for center AUC bar chart")

    n = len(rows)
    stem = stem or OUT_DIR / "figure2_center_bar_auc"
    bar_color = "#435C84"
    benchmark_color = "#C94F4F"
    stripe_color = "#F6F8FA"
    meta_color = "#68757E"
    fig = plt.figure(figsize=(10.6, max(5.1, 1.45 + n * 0.34)))
    grid = fig.add_gridspec(
        1,
        3,
        width_ratios=[2.55, 5.9, 0.62],
        left=0.055,
        right=0.985,
        top=0.84,
        bottom=0.11,
        wspace=0.025,
    )
    ax_lab = fig.add_subplot(grid[0, 0])
    ax = fig.add_subplot(grid[0, 1], sharey=ax_lab)
    ax_val = fig.add_subplot(grid[0, 2], sharey=ax_lab)

    for i in range(n):
        if i % 2 == 0:
            for panel in (ax_lab, ax, ax_val):
                panel.axhspan(i - 0.47, i + 0.47, color=stripe_color, zorder=0)

    y_pos = np.arange(n)
    chance_auc = 0.5
    for i, report in enumerate(rows):
        auc = float(report.auc)
        lo, _, hi = report.auc_ci
        label = CENTER_LABEL_EN.get(report.name, report.name)
        ax_lab.text(
            0.0,
            i,
            label,
            fontsize=7.4,
            color=PALETTE["neutral_dark"],
            va="center",
            ha="left",
        )
        ax.barh(
            i,
            max(auc - chance_auc, 0.0),
            left=chance_auc,
            height=0.54,
            color=bar_color,
            alpha=0.92,
            edgecolor="white",
            linewidth=0.65,
            zorder=2,
        )
        if not (np.isnan(lo) or np.isnan(hi)):
            ax.errorbar(
                auc,
                i,
                xerr=np.array([[max(0.0, auc - lo)], [max(0.0, hi - auc)]]),
                fmt="none",
                ecolor="#2F4052",
                elinewidth=1.2,
                capsize=2.2,
                capthick=0.8,
                zorder=4,
            )
        ax.scatter(
            [auc],
            [i],
            s=42,
            color=bar_color,
            edgecolors="white",
            linewidths=0.9,
            zorder=5,
        )
        ax_val.text(
            0.50,
            i,
            f"{auc:.2f}",
            fontsize=6.8,
            fontweight="bold",
            color=bar_color,
            va="center",
            ha="center",
        )

    thy_auc = float(thyropada.auc) if thyropada is not None and thyropada.auc is not None else None
    if thy_auc is not None:
        ax.axvline(
            thy_auc,
            color=benchmark_color,
            linewidth=2.0,
            linestyle=(0, (4, 2)),
            zorder=1,
        )
    ax.axvline(0.5, color="#D6DEE3", linewidth=0.8, linestyle=(0, (3, 2)), zorder=0)
    ax.set_xlim(0.45, 1.0)
    ax.set_xticks(np.arange(0.5, 1.01, 0.1))
    ax.set_xlabel("AUC (95% CI)", labelpad=5)
    ax.set_ylim(n - 0.5, -1.0)
    ax.grid(axis="x", color="#E8EDF0", linewidth=0.45, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", left=False, labelleft=False)
    ax.yaxis.set_ticks(y_pos)
    ax_lab.set_xlim(0.0, 1.0)
    ax_lab.set_ylim(n - 0.5, -1.0)
    ax_lab.axis("off")
    ax_val.set_xlim(0.0, 1.0)
    ax_val.set_ylim(n - 0.5, -1.0)
    ax_val.axis("off")

    ax_lab.text(
        0.0,
        -0.82,
        "WORK HOSPITAL",
        fontsize=5.8,
        fontweight="bold",
        color=PALETTE["neutral_mid"],
        va="bottom",
        ha="left",
    )
    ax.text(
        0.0,
        1.055,
        "AUC above chance (0.5)",
        transform=ax.transAxes,
        fontsize=7.8,
        fontweight="bold",
        color=PALETTE["neutral_dark"],
        va="bottom",
        ha="left",
    )
    ax_val.text(
        0.50,
        -0.82,
        "POINT\nAUC",
        fontsize=5.8,
        fontweight="bold",
        color=PALETTE["neutral_mid"],
        va="bottom",
        ha="center",
    )
    _style_ax(ax)

    legend_handles = [
        Patch(facecolor=bar_color, edgecolor="white", label="Center AUC above chance"),
    ]
    if thy_auc is not None:
        legend_handles.append(
            Line2D(
                [0],
                [0],
                color=benchmark_color,
                linewidth=2.0,
                linestyle=(0, (4, 2)),
                label=f"ThyroPADA ({thy_auc:.3f})",
            )
        )
    fig.legend(
        handles=legend_handles,
        loc="upper right",
        bbox_to_anchor=(0.985, 0.965),
        ncol=2,
        fontsize=6.2,
        frameon=False,
        handlelength=2.0,
        columnspacing=1.2,
    )
    fig.text(
        0.055,
        0.975,
        "Center-level AUC",
        fontsize=10.5,
        fontweight="bold",
        color=PALETTE["ink"],
        va="top",
        ha="left",
    )
    fig.text(
        0.055,
        0.938,
        "Hospital centers ranked by pooled AUC; bars start at chance (AUC=0.5).",
        fontsize=6.7,
        color=meta_color,
        va="top",
        ha="left",
    )
    _add_source_note(
        fig,
        "Bars start at chance (AUC=0.5); error bars denote 95% CIs. "
        "ThyroPADA is a pooled external benchmark on Web-2000.",
    )
    save_pub(fig, stem)
    plt.close(fig)
    return stem


def plot_figure2_performance(stratum_reports_by_dim: dict[str, list[StratumReport]]) -> Path:
    """Legacy alias — years-only; prefer dimension-specific functions."""
    return plot_figure2_performance_years(stratum_reports_by_dim)


def _cohort_dimension_payload(
    records: list[PubRecord],
    *,
    attr: str,
    order: list[str],
) -> dict:
    buckets_u: dict[str, set[str]] = defaultdict(set)
    buckets_r: dict[str, list[PubRecord]] = defaultdict(list)
    for r in records:
        buckets_u[getattr(r, attr)].add(r.username)
        buckets_r[getattr(r, attr)].append(r)
    names = [k for k in order if buckets_u.get(k)]
    if not names:
        raise ValueError(f"No groups for cohort attribute {attr}")

    phys_n = [len(buckets_u[k]) for k in names]
    volumes = [len(buckets_r[k]) for k in names]
    mal_pcts = [
        sum(1 for r in buckets_r[k] if r.truth == 1) / len(buckets_r[k]) * 100 for k in names
    ]
    dist_mat = []
    for k in names:
        grp = buckets_r[k]
        dist_mat.append([sum(1 for r in grp if r.answer == a) / len(grp) * 100 for a in ANSWER_ORDER])
    return {
        "attr": attr,
        "names": names,
        "phys_n": phys_n,
        "volumes": volumes,
        "mal_pcts": mal_pcts,
        "dist_mat": dist_mat,
        "colors": [GROUP_COLORS.get(k, PALETTE["neutral_mid"]) for k in names],
        "short": [label_en(k) for k in names],
        "n_phys": sum(phys_n),
        "n_ans": sum(volumes),
    }


def _draw_cohort_row(
    axes: tuple[plt.Axes, plt.Axes, plt.Axes],
    payload: dict,
    *,
    letters: tuple[str, str, str] = ("a", "b", "c"),
    show_legend: bool = True,
    tick_size: float = 6.5,
    title_size: float = 7,
) -> None:
    """Draw physician count / volume / five-class mix into three axes."""
    ax_a, ax_b, ax_c = axes
    names = payload["names"]
    phys_n = payload["phys_n"]
    volumes = payload["volumes"]
    mal_pcts = payload["mal_pcts"]
    dist_mat = payload["dist_mat"]
    colors = payload["colors"]
    short = payload["short"]
    x = np.arange(len(names))

    bars = ax_a.bar(x, phys_n, color=colors, edgecolor="white", linewidth=0.45, width=0.62, zorder=3)
    _annotate_bars(ax_a, bars, values=[float(v) for v in phys_n], fmt="{:.0f}", fontsize=6.5)
    ax_a.set_xticks(x)
    ax_a.set_xticklabels(short, fontsize=tick_size)
    ax_a.set_ylim(0, max(phys_n) * 1.28)
    ax_a.set_ylabel("Physicians (n)")
    ax_a.set_title("Physician count", loc="left", fontsize=title_size, pad=3, color=PALETTE["neutral_dark"])
    ax_a.yaxis.set_major_locator(mpl.ticker.MaxNLocator(integer=True, nbins=5))
    _panel_label(ax_a, letters[0])
    _style_ax(ax_a)

    bars = ax_b.bar(x, volumes, color=colors, edgecolor="white", linewidth=0.45, width=0.62, zorder=3)
    y_top = max(volumes) * 1.28
    ax_b.set_ylim(0, y_top)
    for bar, v, _mal in zip(bars, volumes, mal_pcts, strict=True):
        cx = bar.get_x() + bar.get_width() / 2
        ax_b.text(
            cx,
            v + y_top * 0.02,
            f"{v / 1000:.1f}k",
            ha="center",
            va="bottom",
            fontsize=6,
            color=PALETTE["ink"],
            fontweight="medium",
        )
    ax_b.set_xticks(x)
    ax_b.set_xticklabels(short, fontsize=tick_size)
    ax_b.set_ylabel("Answered items")
    ax_b.set_title("Answer volume", loc="left", fontsize=title_size, pad=3, color=PALETTE["neutral_dark"])
    ax_b.yaxis.set_major_formatter(
        mpl.ticker.FuncFormatter(lambda v, _: f"{v / 1000:.0f}k" if v >= 1000 else f"{v:.0f}")
    )
    _panel_label(ax_b, letters[1])
    _style_ax(ax_b)

    bottom = np.zeros(len(names))
    for j, (ans_en, color) in enumerate(zip(ANSWER_EN, ANSWER_COLORS, strict=True)):
        vals = [dist_mat[i][j] for i in range(len(names))]
        bars = ax_c.bar(
            x,
            vals,
            bottom=bottom,
            color=color,
            edgecolor="white",
            linewidth=0.3,
            width=0.68,
            label=ans_en,
            zorder=3,
        )
        for bar, v, b0 in zip(bars, vals, bottom, strict=True):
            if v > 0:
                ax_c.text(
                    bar.get_x() + bar.get_width() / 2,
                    b0 + v / 2,
                    f"{v:.0f}",
                    ha="center",
                    va="center",
                    fontsize=5 if v >= 9 else 4.2 if v >= 4 else 3.8,
                    color="white" if v >= 14 else PALETTE["ink"],
                    zorder=4,
                )
        bottom = bottom + np.array(vals)
    ax_c.set_xticks(x)
    ax_c.set_xticklabels(short, fontsize=tick_size)
    ax_c.set_ylim(0, 100)
    ax_c.set_ylabel("Response mix (%)")
    ax_c.set_title("Five-class mix", loc="left", fontsize=title_size, pad=3, color=PALETTE["neutral_dark"])
    _panel_label(ax_c, letters[2])
    _style_ax(ax_c)
    if show_legend:
        ax_c.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.16),
            ncol=3,
            fontsize=5,
            frameon=False,
            handlelength=0.9,
            columnspacing=0.8,
        )


def _cohort_source_note(records: list[PubRecord], payload: dict) -> str:
    mal_note = ", ".join(
        f"{label_en(k)} {m:.1f}%" for k, m in zip(payload["names"], payload["mal_pcts"], strict=True)
    )
    source = f"Physicians with ≥50 answered items. Malignant ground-truth prevalence: {mal_note}."
    if payload["attr"] == "region":
        excluded = sorted({getattr(r, payload["attr"]) for r in records} - set(payload["names"]))
        if excluded:
            source += (
                " Excluded provinces with <3 physicians: "
                + ", ".join(label_en(x) for x in excluded)
                + "."
            )
    return source


def plot_cohort_dimension(
    records: list[PubRecord],
    *,
    attr: str,
    order: list[str],
    figure_title: str,
    stem: Path,
) -> Path:
    """One-dimension cohort figure: physician n, answer volume, five-class mix by group."""
    setup_nature_style()
    payload = _cohort_dimension_payload(records, attr=attr, order=order)

    fig = plt.figure(figsize=(7.2, 2.85))
    gs = gridspec.GridSpec(1, 3, figure=fig, width_ratios=[1.0, 1.15, 1.35], wspace=0.32)
    axes = (
        fig.add_subplot(gs[0, 0]),
        fig.add_subplot(gs[0, 1]),
        fig.add_subplot(gs[0, 2]),
    )
    _draw_cohort_row(axes, payload)

    fig.suptitle(
        f"{figure_title}  ·  n={payload['n_phys']} physicians, {payload['n_ans']:,} items",
        x=0.01,
        ha="left",
        fontweight="bold",
        fontsize=8,
        y=0.98,
    )
    _add_source_note(fig, _cohort_source_note(records, payload))
    fig.subplots_adjust(left=0.07, right=0.98, top=0.86, bottom=0.22)
    save_pub(fig, stem)
    plt.close(fig)
    return stem


def plot_supp_cohort_a4(records: list[PubRecord], *, stem: Path | None = None) -> Path:
    """Supplementary A4 page: years / title / region cohort panels (9 subplots)."""
    setup_nature_style()
    out = stem or (SUPP_DIR / "fig_s_cohort_overview")
    specs = [
        ("years_bin", YEARS_ORDER, "Cohort by years of practice", ("a", "b", "c")),
        ("title_tier", TITLE_ORDER, "Cohort by professional rank", ("d", "e", "f")),
        ("region", REGION_ORDER, "Cohort by geographic region", ("g", "h", "i")),
    ]
    payloads = [
        _cohort_dimension_payload(records, attr=attr, order=order) for attr, order, _, _ in specs
    ]

    fig = plt.figure(figsize=A4_PORTRAIT_IN)
    _page_w, page_h = A4_PORTRAIT_IN
    del _page_w
    outer = gridspec.GridSpec(
        3,
        1,
        figure=fig,
        height_ratios=[1.0, 1.0, 1.08],
        hspace=0.46,
        left=0.09,
        right=0.97,
        top=0.90,
        bottom=0.135,
    )
    source_notes: list[str] = []
    for row_i, ((_attr, _order, row_title, letters), payload) in enumerate(
        zip(specs, payloads, strict=True)
    ):
        inner = gridspec.GridSpecFromSubplotSpec(
            1,
            3,
            subplot_spec=outer[row_i],
            width_ratios=[1.0, 1.15, 1.35],
            wspace=0.34,
        )
        axes = (
            fig.add_subplot(inner[0, 0]),
            fig.add_subplot(inner[0, 1]),
            fig.add_subplot(inner[0, 2]),
        )
        _draw_cohort_row(
            axes,
            payload,
            letters=letters,
            show_legend=False,
            tick_size=6.8,
            title_size=7.4,
        )
        row_top_frac = axes[0].get_position().y1
        fig.text(
            0.09,
            row_top_frac + 0.3 / page_h,
            f"{row_title}  ·  n={payload['n_phys']} physicians, {payload['n_ans']:,} items",
            ha="left",
            va="bottom",
            fontsize=9,
            fontweight="bold",
            color=PALETTE["ink"],
        )
        source_notes.append(_cohort_source_note(records, payload))

    handles = [Patch(facecolor=color, label=label) for label, color in zip(ANSWER_EN, ANSWER_COLORS, strict=True)]
    fig.legend(
        handles=handles,
        loc="lower center",
        bbox_to_anchor=(0.53, 0.062),
        ncol=5,
        fontsize=6.5,
        frameon=False,
        handlelength=1.0,
        columnspacing=1.2,
    )
    fig.suptitle(
        "Supplementary Figure 1  ·  Cohort composition by experience strata",
        x=0.09,
        y=0.975,
        ha="left",
        fontsize=10.5,
        fontweight="bold",
    )
    fig.text(
        0.09,
        0.02,
        source_notes[-1],
        ha="left",
        va="bottom",
        fontsize=5.5,
        color=PALETTE["neutral_mid"],
    )
    save_pub_a4(fig, out)
    plt.close(fig)
    return out


def compose_a4_panel_page(
    panel_paths: list[Path],
    *,
    stem: Path,
    figure_title: str,
    row_titles: list[str] | None = None,
) -> Path:
    """Stack source figure PDFs onto one A4 page as vectors (PyMuPDF show_pdf_page)."""
    import fitz

    if not panel_paths:
        raise ValueError("compose_a4_panel_page requires at least one panel path")

    def _clean_label(text: str) -> str:
        return (
            text.replace("\u00b7", "-")
            .replace("\u2022", "-")
            .replace("\u00a0", " ")
            .replace("\u202f", " ")
            .strip()
        )

    resolved: list[Path] = []
    for path in panel_paths:
        pdf = path.with_suffix(".pdf") if path.suffix.lower() != ".pdf" else path
        if not pdf.exists():
            raise FileNotFoundError(f"Missing panel PDF for A4 compose: {pdf}")
        resolved.append(pdf)

    sources: list[tuple[fitz.Document, float, float]] = []
    try:
        for pdf in resolved:
            doc = fitz.open(pdf)
            rect = doc[0].rect
            sources.append((doc, float(rect.width), float(rect.height)))

        aspects = [h / w for _doc, w, h in sources]
        n = len(sources)

        page_w = A4_PORTRAIT_IN[0] * 72.0
        page_h = A4_PORTRAIT_IN[1] * 72.0
        margin_side = 0.28 * 72.0
        title_top = 0.42 * 72.0
        footer_bottom = 0.22 * 72.0
        gap = (0.18 * 72.0) if n > 1 else 0.0
        row_title_h = 0.18 * 72.0

        has_row_title = [
            bool(row_titles and i < len(row_titles) and row_titles[i]) for i in range(n)
        ]
        title_reserve = sum(row_title_h for flag in has_row_title if flag)

        usable_w = page_w - 2 * margin_side
        available_h = page_h - title_top - footer_bottom
        span_aspect = sum(aspects)
        width = usable_w
        if span_aspect > 0:
            height_budget = available_h - gap * (n - 1) - title_reserve
            width = min(usable_w, max(height_budget, 0.0) / span_aspect)
        row_heights = [a * width for a in aspects]
        used_h = sum(row_heights) + gap * (n - 1) + title_reserve
        spare_h = max(available_h - used_h, 0.0)
        # ponytail: keep vector panels at native aspect; use spare A4 height as rhythm,
        # not distortion. Revisit only if panels become individually recomposable.
        top_pad = spare_h * 0.25
        if n > 1:
            gap += spare_h * 0.25 / (n - 1)
        left = (page_w - width) / 2.0

        out_doc = fitz.open()
        page = out_doc.new_page(width=page_w, height=page_h)
        page.insert_text(
            (margin_side, 0.38 * 72.0),
            _clean_label(figure_title),
            fontsize=10.5,
            fontname="hebo",
        )

        cursor_top = title_top + top_pad
        for i, ((src_doc, _w, _h), h, has_title) in enumerate(
            zip(sources, row_heights, has_row_title, strict=True)
        ):
            if has_title:
                page.insert_text(
                    (left, cursor_top + 10.0),
                    _clean_label(row_titles[i]),  # type: ignore[index]
                    fontsize=7.5,
                    fontname="helv",
                )
                cursor_top += row_title_h
            target = fitz.Rect(left, cursor_top, left + width, cursor_top + h)
            page.show_pdf_page(target, src_doc, 0)
            cursor_top += h + gap

        stem.parent.mkdir(parents=True, exist_ok=True)
        pdf_out = stem.with_suffix(".pdf")
        out_doc.save(pdf_out, garbage=4, deflate=True)

        pix = page.get_pixmap(matrix=fitz.Matrix(150 / 72, 150 / 72), alpha=False)
        pix.save(stem.with_suffix(".png"))
        out_doc.close()
    finally:
        for doc, _w, _h in sources:
            doc.close()
    return stem


def plot_supp_performance_learning_a4(
    *,
    performance_stem: Path | None = None,
    learning_stem: Path | None = None,
    stem: Path | None = None,
) -> Path:
    """A4 page: professional-title performance + learning curve."""
    out = stem or (SUPP_DIR / "fig_s_performance_learning")
    perf = performance_stem or (OUT_DIR / "figure2_performance_title")
    learn = learning_stem or (OUT_DIR / "eda_ext" / "fig_learning_curve")
    return compose_a4_panel_page(
        [perf, learn],
        stem=out,
        figure_title="Supplementary Figure 2 - Performance by professional title and learning",
    )


def plot_supp_strategy_years_title_a4(
    *,
    years_stem: Path | None = None,
    title_stem: Path | None = None,
    stem: Path | None = None,
) -> Path:
    """A4 page: years + title strategy (legacy two-row). Prefer plot_supp_strategy_a4."""
    out = stem or (SUPP_DIR / "fig_s_strategy_years_title")
    return compose_a4_panel_page(
        [
            years_stem or (OUT_DIR / "figure3_strategy_years"),
            title_stem or (OUT_DIR / "figure3_strategy_title"),
        ],
        stem=out,
        figure_title="Supplementary Figure - Answer strategy by years and professional title",
    )


def plot_supp_strategy_region_a4(
    *,
    region_stem: Path | None = None,
    stem: Path | None = None,
) -> Path:
    """A4 page: region strategy alone (legacy). Prefer plot_supp_strategy_a4."""
    out = stem or (SUPP_DIR / "fig_s_strategy_region")
    return compose_a4_panel_page(
        [region_stem or (OUT_DIR / "figure3_strategy_region")],
        stem=out,
        figure_title="Supplementary Figure - Answer strategy by geographic region",
    )


def plot_supp_strategy_a4(
    *,
    years_stem: Path | None = None,
    title_stem: Path | None = None,
    region_stem: Path | None = None,
    stem: Path | None = None,
) -> Path:
    """One A4 page: years / title / region strategy panels stacked."""
    out = stem or (SUPP_DIR / "fig_s_strategy")
    return compose_a4_panel_page(
        [
            years_stem or (OUT_DIR / "figure3_strategy_years"),
            title_stem or (OUT_DIR / "figure3_strategy_title"),
            region_stem or (OUT_DIR / "figure3_strategy_region"),
        ],
        stem=out,
        figure_title="Supplementary Figure 3 - Answer strategy by stratum",
    )


def plot_figure1_cohort_years(records: list[PubRecord], users: dict[str, dict] | None = None) -> Path:
    del users
    return plot_cohort_dimension(
        records,
        attr="years_bin",
        order=YEARS_ORDER,
        figure_title="Cohort by years of practice",
        stem=OUT_DIR / "figure1_cohort_years",
    )


def plot_figure1_cohort_title(records: list[PubRecord], users: dict[str, dict] | None = None) -> Path:
    del users
    return plot_cohort_dimension(
        records,
        attr="title_tier",
        order=TITLE_ORDER,
        figure_title="Cohort by professional rank",
        stem=OUT_DIR / "figure1_cohort_title",
    )


def plot_figure1_cohort_region(records: list[PubRecord], users: dict[str, dict] | None = None) -> Path:
    del users
    return plot_cohort_dimension(
        records,
        attr="region",
        order=REGION_ORDER,
        figure_title="Cohort by geographic region",
        stem=OUT_DIR / "figure1_cohort_region",
    )


def plot_figure1_cohort_hospital(records: list[PubRecord], users: dict[str, dict] | None = None) -> Path:
    """Legacy hospital-tier cohort panel; main text uses region."""
    del users
    return plot_cohort_dimension(
        records,
        attr="hospital_tier",
        order=HOSPITAL_ORDER,
        figure_title="Cohort by hospital tier",
        stem=OUT_DIR / "figure1_cohort_hospital",
    )


def plot_figure1_cohort(records: list[PubRecord], users: dict[str, dict]) -> Path:
    """Legacy alias — years split; prefer dimension-specific functions."""
    return plot_figure1_cohort_years(records, users)


def plot_strategy_dimension(
    reports: list[StratumReport],
    order: list[str],
    *,
    figure_title: str,
    stem: Path,
    thyropada: StratumReport | None = None,
) -> Path:
    """Compact strategy figure: heatmap + over/under + score shift (no footnote)."""
    setup_nature_style()
    by_name = {r.name: r for r in reports}
    physicians = [by_name[n] for n in order if n in by_name]
    if not physicians:
        raise ValueError(f"No reports for {stem.name}")
    with_ai = list(physicians)
    if thyropada is not None:
        with_ai.append(thyropada)

    n_phys = len(physicians)
    n_ai = len(with_ai)
    fig_h = 2.35 if n_phys <= 2 else 2.55 if n_phys <= 3 else 2.75
    fig = plt.figure(figsize=(7.2, fig_h))
    gs = gridspec.GridSpec(1, 3, figure=fig, width_ratios=[1.25, 1.0, 1.05], wspace=0.32)

    def _ticks(n: int) -> tuple[np.ndarray, list[str], float, str]:
        labels = [label_en(r.name) for r in (physicians if n == n_phys else with_ai)]
        rot = 0 if n <= 3 else 25
        ha = "center" if rot == 0 else "right"
        return np.arange(n), labels, rot, ha

    x_ai, labels_ai, rot_ai, ha_ai = _ticks(n_ai)
    labels_phys = [label_en(r.name) for r in physicians]

    # a — five-class heatmap (includes uncertain mix)
    ax_a = fig.add_subplot(gs[0, 0])
    mat = np.array([[r.answer_dist.get(a, 0) * 100 for a in ANSWER_ORDER] for r in physicians])
    vmax = max(40.0, float(np.ceil(mat.max() / 5) * 5) if mat.size else 40.0)
    im = ax_a.imshow(mat, aspect="auto", cmap=HEAT_CMAP, vmin=0, vmax=vmax)
    ax_a.set_xticks(range(len(ANSWER_ORDER)))
    ax_a.set_xticklabels(ANSWER_EN, fontsize=5.8, rotation=30, ha="right")
    ax_a.set_yticks(range(n_phys))
    ax_a.set_yticklabels(labels_phys, fontsize=6.6)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            val = mat[i, j]
            ax_a.text(
                j,
                i,
                f"{val:.0f}" if val >= 10 else f"{val:.1f}",
                ha="center",
                va="center",
                fontsize=5.8,
                color="white" if val > vmax * 0.55 else PALETTE["ink"],
            )
    ax_a.set_title("Response mix (%)", loc="left", fontsize=7.3, pad=2, color=PALETTE["neutral_dark"])
    _panel_label(ax_a, "a", x=-0.16, y=1.06)
    for spine in ax_a.spines.values():
        spine.set_visible(False)
    ax_a.tick_params(length=0)
    cbar = fig.colorbar(im, ax=ax_a, fraction=0.046, pad=0.03)
    cbar.ax.tick_params(labelsize=5.4, length=1.5, width=0.5)
    cbar.outline.set_linewidth(0.4)

    # b — overcall vs undercall
    ax_b = fig.add_subplot(gs[0, 1])
    w = 0.32
    over = [(g.overcall_benign or 0) * 100 for g in with_ai]
    under = [(g.undercall_malignant or 0) * 100 for g in with_ai]
    bars_over = ax_b.bar(
        x_ai - w / 2,
        over,
        w,
        label="Benign overcall",
        color=ANSWER_COLORS[3],
        edgecolor="white",
        linewidth=0.3,
        zorder=3,
    )
    bars_under = ax_b.bar(
        x_ai + w / 2,
        under,
        w,
        label="Malignant undercall",
        color=ANSWER_COLORS[0],
        edgecolor="white",
        linewidth=0.3,
        zorder=3,
    )
    _annotate_bars(ax_b, bars_over, values=over, fmt="{:.0f}", fontsize=5.6)
    _annotate_bars(ax_b, bars_under, values=under, fmt="{:.0f}", fontsize=5.6)
    ax_b.set_xticks(x_ai)
    ax_b.set_xticklabels(labels_ai, rotation=rot_ai, ha=ha_ai, fontsize=6.5)
    ax_b.set_ylim(0, max(max(over), max(under), 1) * 1.35)
    ax_b.set_ylabel("Deviation (%)")
    ax_b.set_title("Overcall / undercall", loc="left", fontsize=7.3, pad=2, color=PALETTE["neutral_dark"])
    _panel_label(ax_b, "b", y=1.06)
    _style_ax(ax_b)
    ax_b.legend(fontsize=5.5, loc="upper right", handlelength=0.9, frameon=False)

    # c — mean scores
    ax_c = fig.add_subplot(gs[0, 2])
    benign_means = [(r.mean_score_benign or 0) for r in with_ai]
    mal_means = [(r.mean_score_malignant or 0) for r in with_ai]
    bars_ben = ax_c.bar(
        x_ai - 0.17,
        benign_means,
        0.34,
        label="Benign",
        color=ANSWER_COLORS[1],
        edgecolor="white",
        linewidth=0.3,
        zorder=3,
    )
    bars_mal = ax_c.bar(
        x_ai + 0.17,
        mal_means,
        0.34,
        label="Malignant",
        color=ANSWER_COLORS[4],
        edgecolor="white",
        linewidth=0.3,
        zorder=3,
    )
    _annotate_bars(ax_c, bars_ben, values=benign_means, fmt="{:.2f}", fontsize=5.6)
    _annotate_bars(ax_c, bars_mal, values=mal_means, fmt="{:.2f}", fontsize=5.6)
    ax_c.set_xticks(x_ai)
    ax_c.set_xticklabels(labels_ai, rotation=rot_ai, ha=ha_ai, fontsize=6.5)
    ax_c.set_ylim(0, 1.22)
    ax_c.set_ylabel("Mean score")
    ax_c.set_title("Score by ground truth", loc="left", fontsize=7.3, pad=2, color=PALETTE["neutral_dark"])
    _panel_label(ax_c, "c", y=1.06)
    _style_ax(ax_c)
    ax_c.legend(fontsize=5.5, loc="upper right", handlelength=0.9, frameon=False)

    fig.suptitle(figure_title, x=0.01, ha="left", fontweight="bold", fontsize=8.5, y=0.995)
    fig.subplots_adjust(left=0.07, right=0.98, top=0.82, bottom=0.22)
    save_pub(fig, stem)
    plt.close(fig)
    return stem


def plot_figure3_strategy_years(
    stratum_reports: dict[str, list[StratumReport]],
    records: list[PubRecord] | None = None,
    *,
    thyropada: StratumReport | None = None,
) -> Path:
    del records
    return plot_strategy_dimension(
        stratum_reports.get("执业年限", []),
        YEARS_ORDER,
        figure_title="Answer strategy by years of practice",
        stem=OUT_DIR / "figure3_strategy_years",
        thyropada=thyropada,
    )


def plot_figure3_strategy_title(
    stratum_reports: dict[str, list[StratumReport]],
    records: list[PubRecord] | None = None,
    *,
    thyropada: StratumReport | None = None,
) -> Path:
    del records
    return plot_strategy_dimension(
        stratum_reports.get("职称", []),
        TITLE_ORDER,
        figure_title="Answer strategy by professional rank",
        stem=OUT_DIR / "figure3_strategy_title",
        thyropada=thyropada,
    )


def plot_figure3_strategy_region(
    stratum_reports: dict[str, list[StratumReport]],
    records: list[PubRecord] | None = None,
    *,
    thyropada: StratumReport | None = None,
) -> Path:
    del records
    return plot_strategy_dimension(
        stratum_reports.get("地区", []),
        REGION_ORDER,
        figure_title="Answer strategy by geographic region",
        stem=OUT_DIR / "figure3_strategy_region",
        thyropada=thyropada,
    )


def plot_figure3_strategy_hospital(
    stratum_reports: dict[str, list[StratumReport]],
    records: list[PubRecord] | None = None,
    *,
    thyropada: StratumReport | None = None,
) -> Path:
    """Legacy hospital-tier strategy panel; main text uses region."""
    del records
    return plot_strategy_dimension(
        stratum_reports.get("医院", []),
        HOSPITAL_ORDER,
        figure_title="Answer strategy by hospital tier",
        stem=OUT_DIR / "figure3_strategy_hospital",
        thyropada=thyropada,
    )


def plot_figure3_strategy(
    stratum_reports: dict[str, list[StratumReport]],
    records: list[PubRecord],
    *,
    thyropada: StratumReport | None = None,
) -> Path:
    """Legacy alias — years split; prefer dimension-specific functions."""
    return plot_figure3_strategy_years(stratum_reports, records, thyropada=thyropada)


def plot_fig_s1_forest(physician_rows: list[dict]) -> Path:
    """Fig S1: per-physician AUC forest plot with 95% CI, colored by title_tier."""
    setup_nature_style()
    rows = sorted(physician_rows, key=lambda r: r.get("auc") or 0, reverse=True)
    n = len(rows)
    fig, ax = plt.subplots(figsize=(5.5, max(3.8, n * 0.20)))

    y_pos = np.arange(n)
    for i, row in enumerate(rows):
        auc = row.get("auc") or 0
        lo, _, hi = row.get("auc_ci", (auc, auc, auc))
        tier = row.get("title_tier", "未知")
        color = GROUP_COLORS.get(tier, PALETTE["neutral_mid"])
        ax.plot(auc, i, "o", color=color, markersize=4.2, zorder=3, markeredgecolor="white", markeredgewidth=0.3)
        if not (np.isnan(lo) or np.isnan(hi)):
            ax.plot([lo, hi], [i, i], "-", color=color, linewidth=1.1, zorder=2, solid_capstyle="round")

    ax.set_yticks(y_pos)
    # Anonymized English IDs — avoids CJK glyph gaps and protects identity
    ax.set_yticklabels(
        [f"P{i + 1:02d}  (n={r.get('n', 0)})" for i, r in enumerate(rows)],
        fontsize=5.5,
    )
    ax.set_xlabel("AUC (95% bootstrap CI)")
    ax.set_xlim(0.45, 1.0)
    ax.axvline(0.5, color=PALETTE["neutral_light"], linewidth=0.55, linestyle=(0, (3, 2)), zorder=0)
    ax.invert_yaxis()
    ax.set_title("Per-physician AUC", loc="left", fontsize=7, pad=4, color=PALETTE["neutral_dark"])
    _panel_label(ax, "a", x=-0.22, y=1.02)
    _style_ax(ax)
    legend_handles = [
        Patch(facecolor=GROUP_COLORS.get(t, PALETTE["neutral_mid"]), edgecolor="white", label=label_en(t, full=True))
        for t in TITLE_ORDER
        if any(r.get("title_tier") == t for r in rows)
    ]
    if legend_handles:
        ax.legend(handles=legend_handles, loc="lower right", fontsize=5.5, title="Title", title_fontsize=6)
    fig.suptitle("Figure S1", x=0.01, ha="left", fontweight="bold", fontsize=8, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    stem = SUPP_DIR / "fig_s1_forest"
    save_pub(fig, stem)
    plt.close(fig)
    return stem


def plot_fig_s2_roc(records: list[PubRecord]) -> Path:
    """Fig S2: pooled ROC curves by years / title / hospital strata."""
    from scripts.plot_auc_nature import calculate_auc, roc_curve

    setup_nature_style()
    dim_specs = [
        ("Years of practice", "years_bin", YEARS_ORDER),
        ("Professional rank", "title_tier", TITLE_ORDER),
        ("Geographic region", "region", REGION_ORDER),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.55))
    chance_color = PALETTE["neutral_light"]
    letters = "abc"

    for ax, letter, (panel_title, key, order) in zip(axes, letters, dim_specs, strict=True):
        buckets: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for r in records:
            buckets[getattr(r, key)].append((r.truth, r.score))
        ax.plot([0, 1], [0, 1], linestyle=(0, (3, 2)), color=chance_color, linewidth=0.6, zorder=0)
        legend_entries: list[tuple[str, float, int, str]] = []
        for name in order:
            pts = buckets.get(name, [])
            if not pts:
                continue
            auc = calculate_auc(pts)
            if auc is None:
                continue
            fprs, tprs = roc_curve(pts)
            color = GROUP_COLORS.get(name, PALETTE["neutral_mid"])
            ax.plot(fprs, tprs, "-", linewidth=1.15, color=color, alpha=0.95, zorder=2)
            legend_entries.append((name, auc, len(pts), color))
        ax.set_xlim(-0.02, 1.02)
        ax.set_ylim(-0.02, 1.02)
        ax.set_aspect("equal", adjustable="box")
        ax.set_xlabel("1 − specificity")
        ax.set_ylabel("Sensitivity")
        ax.set_title(panel_title, loc="left", fontsize=7, pad=3, color=PALETTE["neutral_dark"])
        _panel_label(ax, letter, x=-0.12, y=1.05)
        _style_ax(ax)
        for name, auc, _n_pts, color in legend_entries:
            ax.plot([], [], "-", color=color, linewidth=1.15, label=f"{label_en(name)}  {auc:.3f}")
        ax.legend(fontsize=4.8, loc="lower right", handlelength=1.2, title="AUC", title_fontsize=5)

    fig.suptitle(
        "Figure S2  Pooled ROC curves by stratum",
        x=0.01,
        ha="left",
        fontweight="bold",
        fontsize=8,
        y=0.98,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    stem = SUPP_DIR / "fig_s2_roc"
    save_pub(fig, stem)
    plt.close(fig)
    return stem
