"""Export the revised Expert Team Nature-strength figure bundle."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from scripts.nature_strength.figure1 import render_figure1_performance
from scripts.nature_strength.figure2 import render_figure2_hard_uncertainty
from scripts.nature_strength.figure3 import render_figure3_assistance
from scripts.nature_strength.figure4 import render_figure4_selective_collaboration
from scripts.nature_strength.models import ExpertTeamFigureData


def render_all(
    data: ExpertTeamFigureData,
    out_dir: Path,
    strategy_metrics_path: Path | None = None,
) -> tuple[Path, ...]:
    """Write source data, figures, the summary, and both combined PDF aliases."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = [
        *render_figure1_performance(data, out_dir),
        *render_figure2_hard_uncertainty(data, out_dir),
        *render_figure3_assistance(data, out_dir),
    ]
    figure_pdfs: list[Path] = [
        out_dir / "figure1_sensitivity_malignant_rescue.pdf",
        out_dir / "figure2_hard_uncertain_rescue.pdf",
        out_dir / "figure3_selective_assistance.pdf",
    ]
    if strategy_metrics_path is not None:
        paths.extend(render_figure4_selective_collaboration(strategy_metrics_path, out_dir))
        figure_pdfs.append(out_dir / "figure4_selective_collaboration.pdf")
    paths.extend(
        (
            _write_metrics_csv(data, out_dir),
            _write_difficulty_accuracy_csv(data, out_dir),
            _write_roc_csv(data, out_dir),
            _write_summary(data, out_dir, strategy_metrics_path is not None),
        )
    )
    for filename in (
        "thyropada_nature_strength_main.pdf",
        "thyropada_nature_strength_main_fixed.pdf",
    ):
        combined = out_dir / filename
        _combine_pdfs(figure_pdfs, combined)
        paths.append(combined)
    return tuple(paths)


def _write_metrics_csv(data: ExpertTeamFigureData, out_dir: Path) -> Path:
    """Persist the six compared metrics as a source-data table."""
    path = out_dir / "expert_team_vs_thyropada_metrics.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("method", "n", "diagnostic_n", *data.metric_labels))
        for method in data.method_labels:
            metrics = data.metrics[method]
            writer.writerow((method, metrics.n, metrics.diagnostic_n, *metrics.percent_values()))
    return path


def _write_difficulty_accuracy_csv(data: ExpertTeamFigureData, out_dir: Path) -> Path:
    """Persist Easy-to-Hard strict accuracies used by Figure 2a."""
    path = out_dir / "expert_team_vs_thyropada_difficulty_accuracy.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("difficulty", "Expert Team accuracy (%)", "ThyroPADA accuracy (%)"))
        for item in data.difficulty:
            writer.writerow((item.label, item.team_accuracy_pct, item.ai_accuracy_pct))
    return path


def _write_roc_csv(data: ExpertTeamFigureData, out_dir: Path) -> Path:
    """Persist paired ROC coordinates and the DeLong comparison used by Figure 2c."""
    path = out_dir / "expert_team_vs_thyropada_roc.csv"
    roc = data.roc
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("method", "fpr", "tpr", "auc", "delta_auc", "delong_p"))
        for fpr, tpr in zip(roc.team_fpr, roc.team_tpr, strict=True):
            writer.writerow(("Expert Team", fpr, tpr, roc.team_auc, roc.delta_auc, roc.delong_p))
        for fpr, tpr in zip(roc.ai_fpr, roc.ai_tpr, strict=True):
            writer.writerow(("ThyroPADA", fpr, tpr, roc.ai_auc, roc.delta_auc, roc.delong_p))
    return path


def _write_summary(data: ExpertTeamFigureData, out_dir: Path, include_figure4: bool) -> Path:
    """Persist the revised figure contract and headline values for audit and captions."""
    team = data.metrics["Expert Team"]
    ai = data.metrics["ThyroPADA"]
    roc = data.roc
    p_text = "P < 0.001" if roc.delong_p < 0.001 else f"P = {roc.delong_p:.3g}"
    payload = {
        "core_claim": (
            "ThyroPADA discriminates slightly better than the four-reader Expert Team "
            f"(ΔAUC = {roc.delta_auc:+.3f}, DeLong {p_text}). The team remains more "
            "specific at the 0.5 operating point; ThyroPADA is more sensitive."
        ),
        "team_definition": "Four-reader consensus, labelled Expert Team throughout.",
        "metric_accounting": (
            "Expert Team score=0.5 is abstention; accuracy is strict across all cases; "
            "Sensitivity, Specificity, PPV and NPV exclude abstentions."
        ),
        "methods": {
            "Expert Team": {
                "n": team.n,
                "diagnostic_n": team.diagnostic_n,
                "accuracy": team.accuracy,
                "auc": team.auc,
                "sensitivity": team.sensitivity,
                "specificity": team.specificity,
                "ppv": team.ppv,
                "npv": team.npv,
            },
            "ThyroPADA": {
                "n": ai.n,
                "diagnostic_n": ai.diagnostic_n,
                "accuracy": ai.accuracy,
                "auc": ai.auc,
                "sensitivity": ai.sensitivity,
                "specificity": ai.specificity,
                "ppv": ai.ppv,
                "npv": ai.npv,
            },
        },
        "selective_assistance": {
            "coverage": 0.1,
            "assisted_n": data.assistance.assisted_n,
            "rescue": data.assistance.rescue,
            "harm": data.assistance.harm,
            "net_gain": data.assistance.net_gain,
        },
        "roc": {
            "team_auc": roc.team_auc,
            "ai_auc": roc.ai_auc,
            "delta_auc": roc.delta_auc,
            "delong_p": roc.delong_p,
        },
        "outputs": (
            "figure1_sensitivity_malignant_rescue",
            "figure2_hard_uncertain_rescue",
            "figure3_selective_assistance",
        ) + (("figure4_selective_collaboration",) if include_figure4 else ()),
        "source_data": (
            "expert_team_vs_thyropada_metrics.csv",
            "expert_team_vs_thyropada_difficulty_accuracy.csv",
            "expert_team_vs_thyropada_roc.csv",
        ) + (
            ("expert_team_selective_collaboration_metrics.csv",) if include_figure4 else ()
        ),
    }
    path = out_dir / "nature_strength_summary.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _combine_pdfs(figure_pdfs: tuple[Path, ...] | list[Path], destination: Path) -> None:
    """Merge the revised one-page figures into one ordered PDF deliverable."""
    writer = PdfWriter()
    for figure_pdf in figure_pdfs:
        for page in PdfReader(str(figure_pdf)).pages:
            writer.add_page(page)
    with destination.open("wb") as handle:
        writer.write(handle)
