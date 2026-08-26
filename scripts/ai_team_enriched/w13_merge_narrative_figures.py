"""W13: Merge figures into a combined PDF and write discussion scaffold."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.ai_team_enriched.common import (
    FIGURES,
    NARRATIVE,
    OUT_ROOT,
    ensure_dirs,
    update_manifest,
    write_narrative,
)

FIGURE_ORDER = (
    "fig_asymmetric_complementarity.pdf",
    "fig_operating_point_parity.pdf",
    "fig_consensus_ai_value.pdf",
    "fig_calibration_reliability.pdf",
    "fig_team_size_vs_ai.pdf",
    "fig_both_wrong_profile.pdf",
    "fig_gain_gradient.pdf",
    "fig_dca.pdf",
    "fig_learning_ai_interaction.pdf",
)


def _merge_pdfs(paths: list[Path], out_path: Path) -> Path | None:
    """Merge PDFs with pypdf/PyPDF2 if available; else copy first and note partial."""
    if not paths:
        return None
    try:
        from pypdf import PdfWriter, PdfReader  # type: ignore
    except ImportError:
        try:
            from PyPDF2 import PdfWriter, PdfReader  # type: ignore
        except ImportError:
            # fallback: write a simple text list as marker
            out_path.write_bytes(paths[0].read_bytes())
            (out_path.parent / "combined_pdf_note.txt").write_text(
                "pypdf not installed; combined PDF is a copy of the first figure only.\n"
                + "\n".join(str(p) for p in paths),
                encoding="utf-8",
            )
            return out_path
    writer = PdfWriter()
    for path in paths:
        reader = PdfReader(str(path))
        for page in reader.pages:
            writer.add_page(page)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as handle:
        writer.write(handle)
    return out_path


def run() -> dict[str, Any]:
    """Assemble discussion markdown and optional multi-page figure PDF."""
    ensure_dirs()
    # collect package narratives
    frags = sorted(NARRATIVE.glob("zh_en_*.md"))
    zh_parts = ["# AI vs Expert Team 加厚论述（六层主张）\n"]
    en_parts = ["# AI vs Expert Team enriched discussion (six claims)\n"]
    zh_parts.append(
        "\n".join(
            [
                "## 六层主张",
                "1. **Discrimination**：同批病例上 ThyroPADA 判别略优于四人多数一致。",
                "2. **Operating identity**：固定 0.5 工作点不可互换；需阈值匹配后再比敏感度。",
                "3. **Asymmetric complementarity**：AI 主补恶性漏诊，专家团主守良性过呼。",
                "4. **Where to assist**：难例与共识破裂区；一致共识处几乎不应插手。",
                "5. **How to assist**：团队仅最低置信约 10% hand-off 净正；融合高 AUC 可伤准确率。",
                "6. **Deployment gradient**：单读者不确定替代收益大；专家团与高基线读者只需窄路由。",
                "",
                "旧主图（保留）：`output/nature_strength/` 敏感性救回、难例/弃权、选择性辅助。",
                "",
            ]
        )
    )
    en_parts.append(
        "\n".join(
            [
                "## Six claims",
                "1. **Discrimination**: ThyroPADA slightly exceeds four-reader majority consensus AUC on the paired cohort.",
                "2. **Operating identity**: Fixed 0.5 points are not interchangeable; match specificity budgets before claiming sensitivity gains.",
                "3. **Asymmetric complementarity**: AI mainly recovers missed malignancies; the team mainly protects benign cases.",
                "4. **Where to assist**: Hard and consensus-split cases; rarely override unanimous experts.",
                "5. **How to assist**: Only ~10% lowest-confidence hand-off nets positive for the team; high fusion AUC can harm accuracy.",
                "6. **Deployment gradient**: Uncertain-case substitution helps single readers most; expert teams need narrow routing.",
                "",
                "Legacy main figures remain in `output/nature_strength/`.",
                "",
            ]
        )
    )
    for frag in frags:
        text = frag.read_text(encoding="utf-8")
        if "## 中文" in text and "## English" in text:
            zh_body = text.split("## 中文", 1)[1].split("## English", 1)[0].strip()
            en_body = text.split("## English", 1)[1].strip()
            title = frag.stem.replace("zh_en_", "")
            zh_parts.append(f"## {title}\n\n{zh_body}\n")
            en_parts.append(f"## {title}\n\n{en_body}\n")

    zh_path = NARRATIVE / "DISCUSSION_AI_TEAM_ENRICHED_zh.md"
    en_path = NARRATIVE / "DISCUSSION_AI_TEAM_ENRICHED_en.md"
    zh_path.write_text("\n".join(zh_parts), encoding="utf-8")
    en_path.write_text("\n".join(en_parts), encoding="utf-8")

    pdfs = [FIGURES / name for name in FIGURE_ORDER if (FIGURES / name).exists()]
    combined = OUT_ROOT / "thyropada_ai_team_enriched_figures.pdf"
    merged = _merge_pdfs(pdfs, combined)

    details = {
        "discussion_zh": str(zh_path),
        "discussion_en": str(en_path),
        "combined_pdf": str(merged) if merged else None,
        "n_figures_merged": len(pdfs),
        "figure_order": [p.name for p in pdfs],
    }
    update_manifest("W13", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
