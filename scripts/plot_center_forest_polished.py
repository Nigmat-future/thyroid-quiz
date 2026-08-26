# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy", "openpyxl", "scipy"]
# ///
"""Export the polished center-level AUC forest without touching the legacy figure."""

from __future__ import annotations

import argparse
from pathlib import Path

from scripts.pub_plot_figures import (
    plot_figure2_center_bar_auc,
    plot_figure2_center_forest_polished,
)
from scripts.pub_stratified_analysis import (
    build_center_reports,
    load_qualified_records,
    load_thyropada_metrics,
    stratum_report_from_thyropada_metrics,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STEM = ROOT / "output" / "pub" / "figure2_center_forest_polished"
AUC_FOCUS_STEM = ROOT / "output" / "pub" / "figure2_center_forest_auc_focus_v2"
BAR_STEM = ROOT / "output" / "pub" / "figure2_center_bar_auc"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stem",
        type=Path,
        default=None,
        help="输出文件 stem（默认按模式写入 output/pub/）",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--auc-only",
        action="store_true",
        help="只展示医院名称、AUC 点估计、95%% CI 和 ThyroPADA 基准线",
    )
    mode_group.add_argument(
        "--bar",
        action="store_true",
        help="输出横向柱状图版本",
    )
    args = parser.parse_args()

    records = load_qualified_records()
    thyropada_payload = load_thyropada_metrics()
    thyropada = (
        stratum_report_from_thyropada_metrics(thyropada_payload)
        if thyropada_payload
        else None
    )
    stem_path = args.stem or (
        BAR_STEM if args.bar else AUC_FOCUS_STEM if args.auc_only else DEFAULT_STEM
    )
    reports = build_center_reports(records)
    if args.bar:
        stem = plot_figure2_center_bar_auc(
            reports,
            thyropada=thyropada,
            stem=stem_path,
        )
    else:
        stem = plot_figure2_center_forest_polished(
            reports,
            thyropada=thyropada,
            stem=stem_path,
            show_metadata=not args.auc_only,
        )
    print(f"已生成: {stem}.pdf / .png / .svg / .tiff")


if __name__ == "__main__":
    main()
