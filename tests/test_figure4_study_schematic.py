"""Contracts for the Figure 4 study-design schematic."""

from __future__ import annotations

from pathlib import Path

from scripts.group_meeting_revision_visuals import render_study_schematic

WORKLOADS = (2000, 2000, 2000, 1999, 1000, 500, 200, 100)
AI_METRICS = {
    "AUC": 0.922,
    "Accuracy": 0.781,
    "Sensitivity": 0.883,
    "Specificity": 0.749,
    "PPV": 0.521,
    "NPV": 0.954,
}
MEAN_METRICS = {
    "AUC": 0.792,
    "Accuracy": 0.614,
    "Sensitivity": 0.778,
    "Specificity": 0.718,
    "PPV": 0.545,
    "NPV": 0.918,
}


def _svg_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_schematic_states_ultrasound_bank_and_independent_subsets(tmp_path: Path) -> None:
    """The schematic must show thyroid FNA cases and per-reader subsets."""
    render_study_schematic(
        tmp_path,
        workloads=WORKLOADS,
        n_image_centers=7,
        n_reader_centers=18,
        n_responses=sum(WORKLOADS),
        physician_metrics=MEAN_METRICS,
        ai_metrics=AI_METRICS,
        physician_auc=MEAN_METRICS["AUC"],
        ai_auc=AI_METRICS["AUC"],
    )

    svg = _svg_text(tmp_path / "figure4_study_schematic.svg")
    lowered = svg.lower()
    assert (tmp_path / "figure4_study_schematic.pdf").exists()
    assert (tmp_path / "figure4_study_schematic.png").exists()
    assert "thyroid fna" in lowered
    assert "pathologist" not in lowered
    assert "independent" in lowered
    assert "assigned subset" in lowered
    assert "cases / reader" in lowered or "cases/reader" in lowered
    assert "not 8 × 2,000" in svg
    assert "ThyroPADA" in svg
    assert "0.922" in svg
    assert "median" in lowered
    assert str(len(WORKLOADS)) in svg


def test_schematic_source_table_keeps_one_row_per_reader(tmp_path: Path) -> None:
    """Workload source data must remain reader-level, not a  n × 2,000 expansion."""
    render_study_schematic(
        tmp_path,
        workloads=WORKLOADS,
        n_responses=sum(WORKLOADS),
        physician_metrics=MEAN_METRICS,
        ai_metrics=AI_METRICS,
        physician_auc=MEAN_METRICS["AUC"],
        ai_auc=AI_METRICS["AUC"],
    )

    csv_path = tmp_path / "figure4_study_schematic_source.csv"
    rows = csv_path.read_text(encoding="utf-8").splitlines()
    assert rows[0].startswith("reader_index,n_cases,complete_full_task")
    data_rows = rows[1:]
    assert len(data_rows) == len(WORKLOADS)
    assert "2000,1" in data_rows[0]
    assert "100,0" in data_rows[-1]
    assert str(len(WORKLOADS) * 2000) not in "".join(data_rows)
