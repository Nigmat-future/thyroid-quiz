# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf"]
# ///
"""Serialize and validate the corrected group-meeting delivery package."""

from __future__ import annotations

import csv
import json
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median

import fitz

from scripts.group_meeting_revision_data import AssistanceEffect
from scripts.group_meeting_revision_excel import ReaderProfile
from scripts.nature_strength.models import ComplementarityCounts
from scripts.pub_stratified_analysis import PubRecord, StratumReport


@dataclass(frozen=True, slots=True)
class InvalidFinalPdfError(Exception):
    """A generated PDF is empty or retains a forbidden label."""

    path: Path
    reason: str

    def __str__(self) -> str:
        return f"invalid PDF {self.path}: {self.reason}"


def build_reader_profiles(
    records: Sequence[PubRecord], reports: Sequence[StratumReport]
) -> dict[str, ReaderProfile]:
    """Create anonymized rank, experience, and center metadata."""
    center_codes = {
        report.name: f"Site_{index:02d}" for index, report in enumerate(reports, start=1)
    }
    profiles: dict[str, ReaderProfile] = {}
    for record in records:
        profiles.setdefault(
            record.username,
            ReaderProfile(record.title_tier, record.years_bin, center_codes[record.hospital]),
        )
    return profiles


def copy_artifact(source: Path, destination: Path) -> Path:
    """Copy one final artifact while retaining its metadata."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return destination


def write_effects_csv(
    final_dir: Path,
    title_effects: Sequence[AssistanceEffect],
    center_effects: Sequence[AssistanceEffect],
) -> Path:
    """Write plotted AI-assistance source values."""
    path = final_dir / "source_data_ai_assistance.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            (
                "stratum",
                "label",
                "physicians",
                "answers",
                "observed_auc",
                "assisted_auc",
                "delta_auc",
            )
        )
        groups = (("professional_rank", title_effects), ("lowest_auc_sites", center_effects))
        for stratum, effects in groups:
            for effect in effects:
                writer.writerow(
                    (
                        stratum,
                        effect.label,
                        effect.n_physicians,
                        effect.n_answers,
                        effect.baseline_auc,
                        effect.assisted_auc,
                        effect.delta_auc,
                    )
                )
    return path


def write_summary(
    final_dir: Path,
    records: Sequence[PubRecord],
    workloads: dict[str, int],
    physician_auc: float,
    quadrants: ComplementarityCounts,
) -> Path:
    """Write auditable assumptions and corrected counts."""
    payload = {
        "identity_correction": {
            "accounts_merged": 4,
            "unique_physicians": len(workloads),
            "responses": len(records),
        },
        "workload": {
            "min": min(workloads.values()),
            "median": median(workloads.values()),
            "max": max(workloads.values()),
        },
        "mean_reader_auc": physician_auc,
        "expert_team_complementarity": {
            "ai_only_correct": quadrants.ai_only_correct,
            "team_only_correct": quadrants.team_only_correct,
            "interpretation": (
                "Four-reader Expert Team consensus, not mean of individual "
                "physicians; AUC uses ranked scores."
            ),
        },
        "years_split": (
            "Pre-specified descriptive <10 versus >=10 years; not a universal clinical threshold."
        ),
        "center_caveat": (
            "Descriptive and confounded; several centers contain one reader with small workload."
        ),
        "ai_assistance": (
            "10% least-decisive-score routing simulation; low-center effects are mixed."
        ),
        "spelling": "Shaanxi is correct; Shanxi is a different province.",
    }
    path = final_dir / "revision_summary.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def validate_final_artifacts(pdfs: Sequence[Path], workbook: Path) -> None:
    """Reject corrupt PDFs, missing workbook, and ambiguous metric abbreviations."""
    if not workbook.is_file():
        raise FileNotFoundError(workbook)
    for path in pdfs:
        with fitz.open(path) as document:
            if not document or any(
                page.rect.width <= 0 or page.rect.height <= 0 for page in document
            ):
                raise InvalidFinalPdfError(path, "empty or invalid page geometry")
            text = "\n".join(page.get_text() for page in document)
            forbidden_terms = ("Acc.", "Sens.", "Spec.", "Experience split", "Center variation")
            if any(term in text for term in forbidden_terms):
                raise InvalidFinalPdfError(path, "removed or abbreviated label remains")
