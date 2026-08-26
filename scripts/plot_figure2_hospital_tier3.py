# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy"]
# ///
"""Exploratory review figure: hospital stratification split into three tiers
(Tertiary Grade-A / Tertiary non-Grade-A / Secondary incl. Grade-A) instead of
the main-text binary split (三甲医院 vs 其他医院).

Tier assignment is sourced from each hospital's officially reported rating
(hospital administration announcements / recruitment notices), verified via
web search 2026-08-26 — not re-derived from app.services.stratification's
2-tier HOSPITAL_TIER_BY_NAME. See TIER3_BY_HOSPITAL below for citations.

Not part of the publication pipeline — run on demand for reviewer sign-off.
Output: output/pub/review/figure2_performance_hospital_tier3.{svg,pdf,png,tiff}
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from scripts.pub_stratified_analysis import (
    CENTER_MIN_PHYSICIANS_FOR_CLUSTER_BOOT,
    _bootstrap_auc_ci_points,
    load_qualified_records,
    load_thyropada_metrics,
    stratum_report_from_thyropada_metrics,
    summarize_stratum_with_ci,
)

ROOT = Path(__file__).resolve().parents[1]
OUT_STEM = ROOT / "output" / "pub" / "review" / "figure2_performance_hospital_tier3"

TIER_A = "三甲医院"          # Tertiary Grade-A (三级甲等)
TIER_B = "三级医院"          # Tertiary, non-Grade-A or grade unspecified (三级乙等/未定级)
TIER_C = "二甲及二级医院"     # Secondary Grade-A + plain Secondary (二级甲等/二级)
TIER3_ORDER = [TIER_A, TIER_B, TIER_C]

# Verified 2026-08-26 via web search against hospital official pages / recruitment
# announcements. Hospitals not re-checked here (large, well-known university/
# provincial affiliated hospitals) keep the same 三甲 tag as the 2-tier scheme.
TIER3_BY_HOSPITAL: dict[str, str] = {
    "北京天坛医院": TIER_A,
    "福建医科大学附属第二医院": TIER_A,
    "赣医一附院": TIER_A,  # 赣南医科大学第一附属医院，三级甲等
    "桂林医科大学第一附属医院": TIER_A,
    "桂林医科大学第二附属医院": TIER_A,
    "桂林医学院第二附属医院": TIER_A,
    "江西省妇幼保健院": TIER_A,
    "井冈山大学附属医院": TIER_A,
    "九江学院附属医院": TIER_A,
    "南昌大学第二附属医院": TIER_A,
    "延安市人民医院": TIER_A,
    "烟台毓璜顶医院": TIER_A,
    "南昌市人民医院": TIER_A,
    "南昌": TIER_A,  # 医院名填写不全，沿用既有二分类的归类
    "上海市同仁医院": TIER_A,
    "龙南市第一人民医院": TIER_B,   # 近年升级为三级综合医院，未注明甲等
    "兵器工业总医院": TIER_B,       # 三级乙等
    "西北大学第一医院": TIER_B,     # 省级三级综合医院，未注明甲等
    "核工业四一七医院": TIER_C,     # 二级甲等
    "西安北环医院": TIER_C,         # 二级甲等
    "金湖县人民医院": TIER_C,       # 二级甲等
}

TIER3_COLORS = {
    TIER_A: "#6B8EC4",  # blue_main (same as old 三甲医院 color)
    TIER_B: "#2AA89B",  # teal
    TIER_C: "#F2DF70",  # gold
}
TIER3_LABELS = {
    TIER_A: "Tertiary Grade-A",
    TIER_B: "Tertiary (non-Grade-A)",
    TIER_C: "Secondary (incl. Grade-A)",
}


def normalize_hospital(name: str) -> str:
    return (name or "").strip().rstrip("。")


def build_tier3_reports(records) -> tuple[list, list[str]]:
    buckets: dict[str, list] = defaultdict(list)
    unmapped: set[str] = set()
    for r in records:
        key = normalize_hospital(r.hospital)
        tier = TIER3_BY_HOSPITAL.get(key)
        if tier is None:
            unmapped.add(key)
            continue
        buckets[tier].append(r)
    if unmapped:
        raise SystemExit(f"Unmapped hospitals, add to TIER3_BY_HOSPITAL: {sorted(unmapped)}")

    reports = []
    for tier in TIER3_ORDER:
        group_records = buckets.get(tier)
        if not group_records:
            continue
        report = summarize_stratum_with_ci(group_records, tier)
        n_physicians = len({r.username for r in group_records})
        if n_physicians < CENTER_MIN_PHYSICIANS_FOR_CLUSTER_BOOT:
            points = [(r.truth, r.score) for r in group_records]
            report.auc_ci = _bootstrap_auc_ci_points(points, seed=42)
        reports.append(report)
    return reports, [r.name for r in reports]


def main() -> int:
    from scripts.pub_plot_figures import (
        GROUP_COLORS,
        LABEL_EN,
        LABEL_EN_FULL,
        plot_performance_dimension,
    )

    records = load_qualified_records()
    reports, order = build_tier3_reports(records)

    thyropada_payload = load_thyropada_metrics()
    thyropada_report = (
        stratum_report_from_thyropada_metrics(thyropada_payload) if thyropada_payload else None
    )
    if thyropada_report is not None:
        reports.append(thyropada_report)
        order = [*order, "ThyroPADA"]

    GROUP_COLORS.update(TIER3_COLORS)
    LABEL_EN.update(TIER3_LABELS)
    LABEL_EN_FULL.update(TIER3_LABELS)

    stem = plot_performance_dimension(
        reports,
        order,
        figure_title="Diagnostic performance by hospital tier (3-way split)",
        panel_label="",
        stem=OUT_STEM,
        trend_p=None,
    )
    print(f"[ok] wrote {stem.with_suffix('.png')}")
    for r in reports:
        auc = f"{r.auc:.3f}" if r.auc is not None else "NA"
        print(f"  {r.name}: n_physicians={r.n_physicians} n_answers={r.n_answers} auc={auc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
