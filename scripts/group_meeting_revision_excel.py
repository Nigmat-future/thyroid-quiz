# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
"""Build corrected reader-level supplementary workbook from the styled template."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from copy import copy
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from app.services.attempt_metrics import summarize_attempt_metrics
from scripts.pub_stratified_analysis import PubRecord, records_to_metric_rows


@dataclass(frozen=True, slots=True)
class ReaderProfile:
    """Minimal reader metadata safe for an anonymized supplement."""

    title: str
    years: str
    center: str


def build_supplementary_table(
    template: Path,
    destination: Path,
    records: Sequence[PubRecord],
    profiles: Mapping[str, ReaderProfile],
    ai_metrics: Mapping[str, float | int | str],
) -> Path:
    """Write ThyroPADA plus 28 unique physicians into existing visual template."""
    workbook = load_workbook(template)
    sheet = workbook.active
    for row in sheet.iter_rows(min_row=3, max_row=max(sheet.max_row, 40)):
        for cell in row:
            cell.value = None

    by_reader: dict[str, list[PubRecord]] = defaultdict(list)
    for record in records:
        by_reader[record.username].append(record)
    reader_rows: list[tuple[str, list[PubRecord], float]] = []
    for username, reader_records in by_reader.items():
        metrics = summarize_attempt_metrics(records_to_metric_rows(reader_records))
        reader_rows.append((username, reader_records, metrics.auc or 0.0))
    reader_rows.sort(key=lambda item: item[2], reverse=True)

    ai_row = [
        1,
        "AI",
        "ThyroPADA",
        "—",
        "—",
        "Web-2000",
        int(ai_metrics["n"]),
        float(ai_metrics["accuracy"]),
        float(ai_metrics["auc"]),
        float(ai_metrics["sensitivity"]),
        float(ai_metrics["specificity"]),
        float(ai_metrics["ppv"]),
        float(ai_metrics["npv"]),
    ]
    _write_row(sheet, 3, ai_row, template_row=3)
    for offset, (username, reader_records, _) in enumerate(reader_rows, start=1):
        metrics = summarize_attempt_metrics(records_to_metric_rows(reader_records))
        profile = profiles[username]
        values = [
            offset + 1,
            "Physician",
            f"Physician_{offset:02d}",
            profile.title,
            profile.years,
            profile.center,
            len(reader_records),
            metrics.accuracy,
            metrics.auc,
            metrics.sensitivity,
            metrics.specificity,
            metrics.ppv,
            metrics.npv,
        ]
        _write_row(sheet, offset + 3, values, template_row=min(offset + 3, 33))

    note_row = 4 + len(reader_rows)
    sheet.merge_cells(start_row=note_row, start_column=1, end_row=note_row, end_column=13)
    note = sheet.cell(note_row, 1)
    note.value = (
        "Note: four confirmed duplicate accounts were merged before question-level "
        "deduplication (latest attempt retained), yielding 28 unique physicians and "
        f"{len(records):,} responses. Center labels are anonymized and descriptive."
    )
    note.font = Font(name="Arial", size=9, italic=True, color="666666")
    note.alignment = Alignment(wrap_text=True, vertical="top")
    note.fill = PatternFill("solid", fgColor="F2F6F5")
    sheet.row_dimensions[note_row].height = 34
    sheet.auto_filter.ref = f"A2:M{3 + len(reader_rows)}"
    sheet.freeze_panes = "A3"
    destination.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(destination)
    return destination


def _write_row(
    sheet: Worksheet,
    row_index: int,
    values: Sequence[str | int | float | None],
    *,
    template_row: int,
) -> None:
    """Copy established cell styling, then write one data row."""
    source_row = max(3, min(template_row, sheet.max_row))
    for column, value in enumerate(values, start=1):
        source = sheet.cell(source_row, column)
        target = sheet.cell(row_index, column)
        if row_index != source_row:
            target._style = copy(source._style)
            target.number_format = source.number_format
            target.alignment = copy(source.alignment)
        target.value = value
