"""Run all consensus-versus-ThyroPADA visualization packages."""

from __future__ import annotations

import importlib
from typing import Any

from scripts.consensus_ai_viz.common import (
    FIGURES,
    OUT_ROOT,
    ensure_dirs,
    update_manifest,
    write_json,
)

PACKAGES = (
    ("fig01_case_plate", "scripts.consensus_ai_viz.fig01_case_plate"),
    ("fig02_route_sankey", "scripts.consensus_ai_viz.fig02_route_sankey"),
    ("fig03_clinical_utility", "scripts.consensus_ai_viz.fig03_clinical_utility"),
    ("fig04_nri_idi", "scripts.consensus_ai_viz.fig04_nri_idi"),
    ("fig05_feedback_sensitivity", "scripts.consensus_ai_viz.fig05_feedback_sensitivity"),
    ("fig06_agreement_heatmap", "scripts.consensus_ai_viz.fig06_agreement_heatmap"),
    ("fig07_fusion_surface", "scripts.consensus_ai_viz.fig07_fusion_surface"),
    ("fig08_waterfall", "scripts.consensus_ai_viz.fig08_waterfall"),
    ("fig09_operating_tradeoff", "scripts.consensus_ai_viz.fig09_operating_tradeoff"),
    ("fig10_deployment_capacity", "scripts.consensus_ai_viz.fig10_deployment_capacity"),
    ("fig11_both_wrong_profile", "scripts.consensus_ai_viz.fig11_both_wrong_profile"),
    ("fig12_center_roc", "scripts.consensus_ai_viz.fig12_center_roc"),
    ("fig13_styles_triangle", "scripts.consensus_ai_viz.fig13_styles_triangle"),
)


def _merge_pdfs(paths: list, out_path) -> str | None:
    if not paths:
        return None
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        try:
            from PyPDF2 import PdfReader, PdfWriter  # type: ignore
        except ImportError:
            out_path.write_bytes(paths[0].read_bytes())
            return str(out_path)
    writer = PdfWriter()
    for path in paths:
        reader = PdfReader(str(path))
        for page in reader.pages:
            writer.add_page(page)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as handle:
        writer.write(handle)
    return str(out_path)


def main() -> int:
    """Execute all figure packages and write a combined PDF when possible."""
    ensure_dirs()
    results: dict[str, Any] = {}
    pdfs = []
    for name, module_path in PACKAGES:
        module = importlib.import_module(module_path)
        details = module.run()
        results[name] = details
        for path in details.get("figures", []):
            if str(path).endswith(".pdf"):
                from pathlib import Path

                pdf_path = Path(path)
                if pdf_path.exists():
                    pdfs.append(pdf_path)
    combined = OUT_ROOT / "consensus_ai_viz_figures.pdf"
    merged = _merge_pdfs(pdfs, combined)
    summary = {
        "team_definition": "four-reader majority consensus (never SoftMean / never learned stack)",
        "packages": results,
        "combined_pdf": merged,
        "figure_dir": str(FIGURES),
    }
    write_json(OUT_ROOT / "run_summary.json", summary)
    update_manifest("run_all", "ok", {"n_packages": len(results), "combined_pdf": merged})
    print(f"Wrote {len(results)} packages to {OUT_ROOT}")
    if merged:
        print(f"Combined PDF: {merged}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
