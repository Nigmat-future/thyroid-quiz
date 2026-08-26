#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy", "openpyxl", "pymupdf", "scipy"]
# ///
"""Build corrected Figure package requested after the 2026-08-12 group meeting."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Final

import fitz

import scripts.pub_plot_figures as plotters
import scripts.pub_stratified_analysis as analysis
from app.services.pub_strat_stats import _points_to_auc
from scripts.group_meeting_revision_data import (
    CANONICAL_READER,
    AssistanceEffect,
    apply_reader_ai_routing,
    assistance_effect,
    merge_duplicate_reader_accounts,
)
from scripts.group_meeting_revision_excel import build_supplementary_table
from scripts.group_meeting_revision_outputs import (
    build_reader_profiles,
    copy_artifact,
    validate_final_artifacts,
    write_effects_csv,
    write_summary,
)
from scripts.group_meeting_revision_pdf import compose_a4, crop_pdf, merge_pages
from scripts.group_meeting_revision_visuals import (
    render_assistance_effects,
    render_center_forest,
    render_study_schematic,
)
from scripts.nature_strength.data import build_expert_team_figure_data
from scripts.nature_strength.figure5 import SCHEMATIC_CLIP, render_figure5_composite
from scripts.pub_stratified_analysis import PubRecord, StratumReport

ROOT: Final = Path(__file__).resolve().parents[1]
SOURCE_DIR: Final = Path(r"D:\Desktop\Figure")
FINAL_DIR: Final = SOURCE_DIR / "Final"
OUT_DIR: Final = ROOT / "output" / "group_meeting_revision"
PUB_DIR: Final = OUT_DIR / "pub"
SUPP_DIR: Final = PUB_DIR / "supplementary"
TEAM_SCORES: Final = ROOT / "output" / "integrated" / "expert_stack_oof_scores.csv"
RAW_SCORES: Final = ROOT / ".tmp" / "stack_four_ai_scores.csv"


@dataclass(frozen=True, slots=True)
class CohortInvariantError(Exception):
    """Corrected reader cohort does not match the confirmed identity merge."""

    readers: int
    responses: int

    def __str__(self) -> str:
        return f"unexpected corrected cohort: {self.readers} readers, {self.responses} responses"


def main() -> int:
    """Generate final PDFs, workbook, source data, and audit summary."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    records = merge_duplicate_reader_accounts(analysis.load_qualified_records())
    _assert_cohort(records)
    users = analysis.load_users()
    users[CANONICAL_READER] = users["18827971607"]
    ai_metrics = analysis.load_thyropada_metrics()
    if ai_metrics is None:
        raise FileNotFoundError("ThyroPADA metrics snapshot is missing")

    analysis.OUT_DIR, analysis.SUPP_DIR = PUB_DIR, SUPP_DIR
    plotters.OUT_DIR, plotters.SUPP_DIR = PUB_DIR, SUPP_DIR
    analysis.build_figures(records, users)
    cohort_page = plotters.plot_supp_cohort_a4(records, stem=SUPP_DIR / "cohort_corrected")
    strategy_page = plotters.plot_supp_strategy_a4(
        years_stem=PUB_DIR / "figure3_strategy_years",
        title_stem=PUB_DIR / "figure3_strategy_title",
        region_stem=PUB_DIR / "figure3_strategy_region",
        stem=SUPP_DIR / "strategy_corrected",
    )

    center_reports = analysis.build_center_reports(records)
    ai_scores = {qid: score for qid, _truth, score in analysis.load_thyropada_scored_cases()}
    routed = apply_reader_ai_routing(records, ai_scores)
    title_effects = _effects_by_title(records, routed)
    center_effects = _effects_for_low_centers(records, routed, center_reports)
    assistance_pdf = render_assistance_effects(title_effects, center_effects, OUT_DIR)[0]
    center_pdf = render_center_forest(center_reports, OUT_DIR, ai_auc=float(ai_metrics["auc"]))[0]

    workloads = _workloads(records)
    physician_auc = _mean_reader_auc(records)
    schematic_paths = render_study_schematic(
        OUT_DIR,
        workloads=tuple(workloads.values()),
        n_physicians=len(workloads),
        n_responses=len(records),
        n_image_centers=7,
        n_reader_centers=len({record.hospital for record in records}),
        physician_auc=physician_auc,
        ai_auc=float(ai_metrics["auc"]),
    )
    figure4 = copy_artifact(schematic_paths[0], FINAL_DIR / "Figure 4_final.pdf")
    figure4_composite = compose_a4(
        FINAL_DIR / "Figure 4-1_final.pdf",
        (
            (figure4, fitz.Rect(22, 20, 573, 177)),
            (PUB_DIR / "figure2_performance_years.pdf", fitz.Rect(22, 185, 292, 355)),
            (PUB_DIR / "figure2_performance_region.pdf", fitz.Rect(303, 185, 573, 355)),
            (center_pdf, fitz.Rect(22, 365, 573, 630)),
            (assistance_pdf, fitz.Rect(22, 640, 573, 820)),
        ),
    )

    team_data = build_expert_team_figure_data(TEAM_SCORES, RAW_SCORES)
    figure5_outputs = render_figure5_composite(
        team_data, SOURCE_DIR / "Figure 5.pdf", OUT_DIR / "figure5"
    )
    figure5 = crop_pdf(
        SOURCE_DIR / "Figure 5.pdf", FINAL_DIR / "Figure 5_final.pdf", SCHEMATIC_CLIP
    )
    figure5_composite = copy_artifact(
        next(path for path in figure5_outputs if path.name == "figure5_expert_team_composite.pdf"),
        FINAL_DIR / "Figure 5-1_final.pdf",
    )

    page3 = compose_a4(
        SUPP_DIR / "performance_assistance_corrected.pdf",
        (
            (PUB_DIR / "figure2_performance_title.pdf", fitz.Rect(28, 135, 567, 316)),
            (assistance_pdf, fitz.Rect(28, 400, 567, 618)),
        ),
    )
    supplementary = merge_pages(
        FINAL_DIR / "Supplementary Figures_final.pdf",
        (cohort_page.with_suffix(".pdf"), strategy_page.with_suffix(".pdf"), page3),
    )
    profiles = build_reader_profiles(records, center_reports)
    workbook = build_supplementary_table(
        SOURCE_DIR / "Supplementary Table.xlsx",
        FINAL_DIR / "Supplementary Table_final.xlsx",
        records,
        profiles,
        ai_metrics,
    )
    source_csv = write_effects_csv(FINAL_DIR, title_effects, center_effects)
    summary = write_summary(FINAL_DIR, records, workloads, physician_auc, team_data.quadrants)
    validate_final_artifacts(
        (figure4, figure4_composite, figure5, figure5_composite, supplementary), workbook
    )
    print(
        json.dumps(
            {"final_dir": str(FINAL_DIR), "source_data": str(source_csv), "summary": str(summary)},
            ensure_ascii=False,
        )
    )
    return 0


def _assert_cohort(records: Sequence[PubRecord]) -> None:
    readers = {record.username for record in records}
    if len(readers) != 28 or len(records) != 46_581 or CANONICAL_READER not in readers:
        raise CohortInvariantError(len(readers), len(records))


def _workloads(records: Sequence[PubRecord]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for record in records:
        counts[record.username] += 1
    return counts


def _mean_reader_auc(records: Sequence[PubRecord]) -> float:
    groups: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for record in records:
        groups[record.username].append((record.truth, record.score))
    aucs = [_points_to_auc(points) for points in groups.values()]
    return fmean(auc for auc in aucs if auc is not None)


def _effects_by_title(
    baseline: Sequence[PubRecord], routed: Sequence[PubRecord]
) -> list[AssistanceEffect]:
    labels = (("初级", "Primary"), ("中级", "Intermediate"), ("高级", "Advanced"))
    return [
        assistance_effect(
            en,
            [r for r in baseline if r.title_tier == zh],
            [r for r in routed if r.title_tier == zh],
        )
        for zh, en in labels
    ]


def _effects_for_low_centers(
    baseline: Sequence[PubRecord], routed: Sequence[PubRecord], reports: Sequence[StratumReport]
) -> list[AssistanceEffect]:
    low_names = [report.name for report in reports[-5:]]
    start = len(reports) - 4
    return [
        assistance_effect(
            f"Site {start + index:02d}",
            [r for r in baseline if r.hospital == name],
            [r for r in routed if r.hospital == name],
        )
        for index, name in enumerate(low_names)
    ]


if __name__ == "__main__":
    raise SystemExit(main())
