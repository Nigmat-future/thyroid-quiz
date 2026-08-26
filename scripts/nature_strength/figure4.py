"""Render the selective-collaboration dose-response figure."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from scripts.nature_strength.common import (
    AI,
    ASSISTED,
    INK,
    MUTED,
    TEAM,
    add_header,
    add_panel_label,
    apply_style,
    save_figure,
)

POLICY_ORDER: Final = (
    ("team_baseline", "Expert Team"),
    ("low_confidence_10", "Route 10%"),
    ("low_confidence_25", "Route 25%"),
    ("low_confidence_50", "Route 50%"),
    ("fusion_alpha_025", "Fusion a=0.25"),
    ("fusion_alpha_050", "Fusion a=0.50"),
    ("ai_reference", "AI all cases"),
)
ROUTING_ORDER: Final = (
    ("team_baseline", "Expert Team"),
    ("low_confidence_10", "10% route"),
    ("low_confidence_25", "25% route"),
    ("low_confidence_50", "50% route"),
    ("ai_reference", "AI all cases"),
)
PROFILE_ORDER: Final = (
    ("team_baseline", "Expert Team"),
    ("low_confidence_10", "10% route"),
    ("fusion_alpha_025", "Fusion a=0.25"),
    ("ai_reference", "AI all cases"),
)
PROFILE_METRICS: Final = ("Sensitivity", "Specificity", "PPV", "NPV")


@dataclass(frozen=True, slots=True)
class PolicyMetrics:
    """All-case metrics for one fixed collaboration policy."""

    strategy: str
    label: str
    coverage_pct: float
    assisted_n: int
    rescue: int
    harm: int
    net_gain: int
    accuracy_pct: float
    auc_pct: float
    sensitivity_pct: float
    specificity_pct: float
    ppv_pct: float
    npv_pct: float

    def profile_values(self) -> tuple[float, float, float, float]:
        """Return the clinically relevant thresholded metrics in plot order."""
        return (self.sensitivity_pct, self.specificity_pct, self.ppv_pct, self.npv_pct)


def render_figure4_selective_collaboration(
    strategy_metrics_path: Path,
    out_dir: Path,
) -> tuple[Path, ...]:
    """Render policy dose-response, case effects, and clinical profiles."""
    policies = _load_all_case_metrics(strategy_metrics_path)
    apply_style()
    fig = plt.figure(figsize=(7.205, 5.25))
    add_header(
        fig,
        "Targeted AI routing yields larger net gains than broad deployment",
        (
            "Routing low-confidence Expert Team calls preserves the team's strengths; "
            "expanding coverage increases harm and reduces the net benefit."
        ),
    )
    grid = fig.add_gridspec(
        2,
        2,
        left=0.08,
        right=0.98,
        bottom=0.16,
        top=0.79,
        hspace=0.54,
        wspace=0.34,
        height_ratios=(1.0, 1.03),
    )
    _performance_panel(fig.add_subplot(grid[0, 0]), policies)
    _route_effect_panel(fig.add_subplot(grid[0, 1]), policies)
    _profile_panel(fig.add_subplot(grid[1, :]), policies)
    fig.text(
        0.02,
        0.035,
        (
            "Web-2000 paired cohort (n = 2,000). Rescue and harm count cases changed "
            "relative to Expert Team; fusion policies use fixed, label-independent scores."
        ),
        fontsize=5.3,
        color=MUTED,
    )
    figure_paths = save_figure(fig, out_dir / "figure4_selective_collaboration")
    source_path = _write_source_data(policies, out_dir)
    return (*figure_paths, source_path)


def _load_all_case_metrics(path: Path) -> dict[str, PolicyMetrics]:
    """Read the all-case rows from the fixed-policy source table."""
    rows: dict[str, PolicyMetrics] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if _required(row, "stratum") != "all":
                continue
            strategy = _required(row, "strategy")
            label = dict(POLICY_ORDER).get(strategy)
            if label is None:
                continue
            rows[strategy] = PolicyMetrics(
                strategy=strategy,
                label=label,
                coverage_pct=100 * _float(row, "coverage"),
                assisted_n=_int(row, "assisted_n"),
                rescue=_int(row, "rescue"),
                harm=_int(row, "harm"),
                net_gain=_int(row, "net_gain"),
                auc_pct=100 * _float(row, "auc"),
                accuracy_pct=100 * _float(row, "accuracy"),
                sensitivity_pct=100 * _float(row, "sensitivity"),
                specificity_pct=100 * _float(row, "specificity"),
                ppv_pct=100 * _float(row, "ppv"),
                npv_pct=100 * _float(row, "npv"),
            )
    missing = tuple(strategy for strategy, _ in POLICY_ORDER if strategy not in rows)
    if missing:
        raise ValueError(f"missing all-case strategy rows: {', '.join(missing)}")
    return rows


def _performance_panel(axis: Axes, policies: dict[str, PolicyMetrics]) -> None:
    """Show accuracy and AUC across routing and fusion policies."""
    add_panel_label(axis, "a")
    x = np.arange(len(POLICY_ORDER))
    width = 0.33
    accuracy = tuple(policies[strategy].accuracy_pct for strategy, _ in POLICY_ORDER)
    auc = tuple(policies[strategy].auc_pct for strategy, _ in POLICY_ORDER)
    axis.bar(x - width / 2, accuracy, width, color=TEAM, label="Accuracy")
    axis.bar(x + width / 2, auc, width, color=ASSISTED, label="AUC")
    _label_group(axis, accuracy, x - width / 2, TEAM)
    _label_group(axis, auc, x + width / 2, ASSISTED)
    axis.set_xticks(x)
    axis.set_xticklabels(tuple(label for _, label in POLICY_ORDER), rotation=28, ha="right")
    axis.set_ylim(0, 105)
    axis.set_ylabel("Performance (%)")
    axis.set_title("Performance", loc="left", color=MUTED)
    axis.legend(loc="upper right", bbox_to_anchor=(1.0, 1.17), ncol=2, fontsize=5.2)


def _route_effect_panel(axis: Axes, policies: dict[str, PolicyMetrics]) -> None:
    """Show rescue, harm and net gain as AI coverage expands."""
    add_panel_label(axis, "b")
    x = np.arange(len(ROUTING_ORDER))
    width = 0.23
    values = tuple(
        tuple(getattr(policies[strategy], field) for strategy, _ in ROUTING_ORDER)
        for field in ("rescue", "harm", "net_gain")
    )
    colors = (ASSISTED, AI, TEAM)
    labels = ("Rescue", "Harm", "Net gain")
    for offset, series, color, label in zip(
        (-width, 0, width), values, colors, labels, strict=True
    ):
        positions = x + offset
        axis.bar(positions, series, width, color=color, label=label)
        _label_group(axis, series, positions, color, signed=True)
    axis.axhline(0, color=INK, linewidth=0.65)
    axis.set_xticks(x)
    axis.set_xticklabels(tuple(label for _, label in ROUTING_ORDER), rotation=28, ha="right")
    axis.set_ylim(-150, 430)
    axis.set_ylabel("Cases (n)")
    axis.set_title("Case effects", loc="left", color=MUTED)
    axis.legend(loc="upper right", bbox_to_anchor=(1.0, 1.17), ncol=3, fontsize=5.1)


def _profile_panel(axis: Axes, policies: dict[str, PolicyMetrics]) -> None:
    """Compare thresholded clinical metrics for the selected policies."""
    add_panel_label(axis, "c")
    x = np.arange(len(PROFILE_ORDER))
    width = 0.18
    colors = (AI, TEAM, "#8172B2", "#64B5CD")
    for index, (metric, color) in enumerate(zip(PROFILE_METRICS, colors, strict=True)):
        values = tuple(policies[strategy].profile_values()[index] for strategy, _ in PROFILE_ORDER)
        positions = x + (index - 1.5) * width
        axis.bar(positions, values, width, color=color, label=metric)
        _label_group(axis, values, positions, color)
    axis.set_xticks(x)
    axis.set_xticklabels(tuple(label for _, label in PROFILE_ORDER))
    axis.set_ylim(0, 108)
    axis.set_ylabel("Performance (%)")
    axis.set_title("Clinical profile", loc="left", color=MUTED)
    axis.legend(loc="upper right", bbox_to_anchor=(1.0, 1.17), ncol=4, fontsize=5.2)


def _label_group(
    axis: Axes,
    values: tuple[float, ...] | tuple[int, ...],
    positions: np.ndarray,
    color: str,
    signed: bool = False,
) -> None:
    """Add compact labels without placing text inside neighbouring bars."""
    for value, position in zip(values, positions, strict=True):
        y = value + 7 if value >= 0 else value - 12
        text = (f"{value:+d}" if value else "0") if signed else f"{value:.1f}"
        axis.text(position, y, text, ha="center", va="bottom", fontsize=4.8, color=color)


def _write_source_data(policies: dict[str, PolicyMetrics], out_dir: Path) -> Path:
    """Write the exact rows used by the appended figure."""
    path = out_dir / "expert_team_selective_collaboration_metrics.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            (
                "strategy",
                "policy",
                "ai_coverage (%)",
                "routed_n",
                "rescue",
                "harm",
                "net_gain",
                "accuracy (%)",
                "AUC (%)",
                "sensitivity (%)",
                "specificity (%)",
                "PPV (%)",
                "NPV (%)",
            )
        )
        for strategy, label in POLICY_ORDER:
            item = policies[strategy]
            writer.writerow(
                (
                    item.strategy,
                    label,
                    item.coverage_pct,
                    item.assisted_n,
                    item.rescue,
                    item.harm,
                    item.net_gain,
                    item.accuracy_pct,
                    item.auc_pct,
                    item.sensitivity_pct,
                    item.specificity_pct,
                    item.ppv_pct,
                    item.npv_pct,
                )
            )
    return path


def _required(row: dict[str | None, str | None], field: str) -> str:
    """Return one required CSV field."""
    value = row.get(field)
    if value is None or not value.strip():
        raise ValueError(f"missing required field: {field}")
    return value.strip()


def _float(row: dict[str | None, str | None], field: str) -> float:
    """Parse one numeric CSV field."""
    return float(_required(row, field))


def _int(row: dict[str | None, str | None], field: str) -> int:
    """Parse one integer CSV field."""
    return int(_required(row, field))
