# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy"]
# ///
"""Exploratory review figure: region panel extended with the single-physician
provinces (Beijing/Shanghai/Fujian/Jiangsu) that the main-text figure omits.

Not part of the publication pipeline — run on demand for reviewer sign-off.
Output: output/pub/review/figure2_performance_region_all.{svg,pdf,png,tiff}
"""

from __future__ import annotations

from pathlib import Path

from scripts.pub_stratified_analysis import (
    CENTER_MIN_PHYSICIANS_FOR_CLUSTER_BOOT,
    REGION_ORDER,
    _bootstrap_auc_ci_points,
    group_by,
    load_qualified_records,
    load_thyropada_metrics,
    load_users,
    stratum_report_from_thyropada_metrics,
    summarize_stratum_with_ci,
)

ROOT = Path(__file__).resolve().parents[1]
OUT_STEM = ROOT / "output" / "pub" / "review" / "figure2_performance_region_all"

EXTRA_REGIONS = ["福建", "江苏", "上海", "北京"]  # sorted by n_answers desc, single-physician each
EXTENDED_ORDER = [*REGION_ORDER, *EXTRA_REGIONS]

EXTRA_COLORS = {
    "福建": "#E7B48A",  # peach
    "江苏": "#A7CC99",  # green_soft
    "上海": "#856B9B",  # violet
    "北京": "#A894C0",  # lilac
}
EXTRA_LABELS = {
    "福建": "Fujian",
    "江苏": "Jiangsu",
    "上海": "Shanghai",
    "北京": "Beijing",
}
EXTRA_LABELS_FULL = EXTRA_LABELS


def build_region_reports_all(records) -> list:
    buckets = group_by(records, "region")
    reports = []
    for name in EXTENDED_ORDER:
        group_records = buckets.get(name)
        if not group_records:
            continue
        report = summarize_stratum_with_ci(group_records, name)
        n_physicians = len({r.username for r in group_records})
        if n_physicians < CENTER_MIN_PHYSICIANS_FOR_CLUSTER_BOOT:
            # Physician-cluster bootstrap is degenerate with one physician;
            # fall back to item-level bootstrap, same as single-physician
            # centers in build_center_reports().
            points = [(r.truth, r.score) for r in group_records]
            report.auc_ci = _bootstrap_auc_ci_points(points, seed=42)
        reports.append(report)
    return reports


def main() -> int:
    from scripts.pub_plot_figures import (
        GROUP_COLORS,
        LABEL_EN,
        LABEL_EN_FULL,
        plot_performance_dimension,
    )

    records = load_qualified_records()
    users = load_users()
    del users  # not needed beyond load_qualified_records' own region tagging

    region_reports = build_region_reports_all(records)

    thyropada_payload = load_thyropada_metrics()
    thyropada_report = (
        stratum_report_from_thyropada_metrics(thyropada_payload) if thyropada_payload else None
    )
    if thyropada_report is not None:
        region_reports.append(thyropada_report)
        order = [*EXTENDED_ORDER, "ThyroPADA"]
    else:
        order = EXTENDED_ORDER

    # Non-invasive: extend the shared label/color tables in-place for this run only.
    GROUP_COLORS.update(EXTRA_COLORS)
    LABEL_EN.update(EXTRA_LABELS)
    LABEL_EN_FULL.update(EXTRA_LABELS_FULL)

    stem = plot_performance_dimension(
        region_reports,
        order,
        figure_title="Diagnostic performance by region (all 8 centers, incl. single-physician provinces)",
        panel_label="",
        stem=OUT_STEM,
        trend_p=None,
    )
    print(f"[ok] wrote {stem.with_suffix('.png')}")
    for r in region_reports:
        auc = f"{r.auc:.3f}" if r.auc is not None else "NA"
        print(f"  {r.name}: n_physicians={r.n_physicians} n_answers={r.n_answers} auc={auc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
