"""Schematic-led Figure 5: Expert Team workflow plus selected vector evidence panels."""

from __future__ import annotations

from pathlib import Path
from typing import Final

import fitz
import matplotlib.pyplot as plt

from scripts.nature_strength.common import MUTED, apply_style, save_figure
from scripts.nature_strength.conditional_auc import conditional_auc_panel, write_source_data
from scripts.nature_strength.figure1 import _metric_bar_chart
from scripts.nature_strength.figure2 import _abstention_panel, _roc_panel
from scripts.nature_strength.figure3 import _accuracy_lift, _hard_sensitivity
from scripts.nature_strength.models import ExpertTeamFigureData

PAGE_W: Final = 595.2755905511812  # A4 width (pt)
PAGE_H: Final = 841.8897637795277  # A4 height (pt)
MARGIN_X: Final = 18.0
MARGIN_Y: Final = 16.0
CONTENT_W: Final = PAGE_W - 2 * MARGIN_X
CONTENT_H: Final = PAGE_H - 2 * MARGIN_Y
LETTER_PT: Final = 11.0
LETTER_GAP: Final = 2.0
ROW_GAP: Final = 10.0
INK: Final = (0.12, 0.12, 0.12)

# Pale-green content frame in the desktop schematic PDF.
SCHEMATIC_CLIP: Final = fitz.Rect(0.5, 32.0, 592.0, 328.0)

# Nature schematic-led composite: schematic ~46% of content height.
SCHEMATIC_HEIGHT_FRAC: Final = 0.46
# Mild type boost only; keep classic panel label wording.
PANEL_SCALE: Final = 1.0

EXTRA_FIGURE_STEMS: Final = (
    ("h", "fig02_route_sankey"),
    ("i", "fig08_waterfall"),
    ("j", "fig09_operating_tradeoff"),
)
ROOT: Final = Path(__file__).resolve().parents[2]
CONSENSUS_FIG_DIR: Final = ROOT / "output" / "consensus_ai_viz" / "figures"


def render_figure5_composite(
    data: ExpertTeamFigureData,
    schematic_pdf: Path,
    out_dir: Path,
    *,
    desktop_out: Path | None = None,
    extra_fig_dir: Path | None = None,
    include_extra_pages: bool = False,
) -> tuple[Path, ...]:
    """Render vector evidence panels and compose them under the schematic on A4."""
    out_dir.mkdir(parents=True, exist_ok=True)
    quant_paths = _render_quantitative_panels(data, out_dir)
    quant_pdf = out_dir / "figure5_panels_b_to_g.pdf"
    legacy = out_dir / "figure5_panels_b_to_f.pdf"
    if quant_pdf.exists():
        legacy.write_bytes(quant_pdf.read_bytes())
        for suffix in (".svg", ".png", ".tiff"):
            src = quant_pdf.with_suffix(suffix)
            dst = legacy.with_suffix(suffix)
            if src.exists():
                dst.write_bytes(src.read_bytes())
    combined_pdf, preview_png = _compose_a4(
        schematic_pdf=schematic_pdf,
        quant_pdf=quant_pdf,
        out_dir=out_dir,
        desktop_out=desktop_out,
        extra_fig_dir=extra_fig_dir or CONSENSUS_FIG_DIR,
        include_extra_pages=include_extra_pages,
    )
    return (*quant_paths, combined_pdf, preview_png)


def _render_quantitative_panels(
    data: ExpertTeamFigureData,
    out_dir: Path,
) -> tuple[Path, Path, Path, Path]:
    """Draw panels b–g as one editable vector figure.

    Reading order starts with abstention (b), then operating-point performance
    (c), conditional discrimination inside the team's own answer (d), paired ROC
    (e), hard-case sensitivity (f), and routing (g). Panel d states in
    discrimination terms why routing can help even though the marginal AUCs are
    close, so no panel reads as a threshold-dependent head-to-head score.
    """
    apply_style(scale=PANEL_SCALE)
    # Content width ≈ 198 mm to match A4 side margins used by the composer.
    fig = plt.figure(figsize=(CONTENT_W / 72.0, 6.35))
    outer = fig.add_gridspec(
        2,
        1,
        left=0.058,
        right=0.985,
        bottom=0.055,
        top=0.922,
        hspace=0.36,
        height_ratios=(1.12, 1.05),
    )
    top = outer[0].subgridspec(1, 3, wspace=0.32, width_ratios=(0.82, 1.38, 1.27))
    bottom = outer[1].subgridspec(1, 3, wspace=0.30, width_ratios=(1.15, 1.0, 1.08))

    _abstention_panel(fig.add_subplot(top[0, 0]), data, letter="b")
    metric_axis = fig.add_subplot(top[0, 1])
    _metric_bar_chart(metric_axis, data, letter="c", compact=True)
    conditional_auc_panel(
        fig.add_subplot(top[0, 2]), data.conditional_auc, letter="d", compact=True
    )
    write_source_data(data.conditional_auc, out_dir / "figure5_panel_d_source_data.csv")
    roc_axis = fig.add_subplot(bottom[0, 0])
    _roc_panel(roc_axis, data.roc, letter="e", compact=True)
    roc_axis.text(
        0.5,
        -0.22,
        "Four-reader Expert Team consensus; not the mean of individual physicians.",
        transform=roc_axis.transAxes,
        ha="center",
        va="top",
        fontsize=5.0,
        color=MUTED,
    )
    _hard_sensitivity(fig.add_subplot(bottom[0, 1]), data, letter="f")
    _accuracy_lift(fig.add_subplot(bottom[0, 2]), data, letter="g")

    handles, labels = metric_axis.get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper left",
        bbox_to_anchor=(0.058, 0.995),
        fontsize=5.8,
        ncol=2,
        handletextpad=0.35,
        columnspacing=0.9,
        frameon=False,
        markerscale=0.9,
    )
    return save_figure(fig, out_dir / "figure5_panels_b_to_g")


def _compose_a4(
    *,
    schematic_pdf: Path,
    quant_pdf: Path,
    out_dir: Path,
    desktop_out: Path | None,
    extra_fig_dir: Path,
    include_extra_pages: bool = False,
) -> tuple[Path, Path]:
    """Nature schematic-led page: ~46% schematic, remaining height for b–g."""
    if not schematic_pdf.is_file():
        raise FileNotFoundError(f"schematic PDF not found: {schematic_pdf}")
    if not quant_pdf.is_file():
        raise FileNotFoundError(f"quantitative PDF not found: {quant_pdf}")

    with fitz.open(quant_pdf) as quant_doc:
        quant_clip = quant_doc[0].rect

    out = fitz.open()
    page = out.new_page(width=PAGE_W, height=PAGE_H)
    page.draw_rect(page.rect, color=None, fill=(1, 1, 1))
    cache: dict[Path, fitz.Document] = {}

    # Independent vertical budget so quantitative type stays readable at 100%.
    header_budget = LETTER_PT + LETTER_GAP
    schematic_h = CONTENT_H * SCHEMATIC_HEIGHT_FRAC
    schematic_w = SCHEMATIC_CLIP.width * (schematic_h / SCHEMATIC_CLIP.height)
    if schematic_w > CONTENT_W:
        schematic_w = CONTENT_W
        schematic_h = SCHEMATIC_CLIP.height * (schematic_w / SCHEMATIC_CLIP.width)

    quant_budget = CONTENT_H - schematic_h - header_budget - ROW_GAP
    quant_h = quant_budget
    quant_w = quant_clip.width * (quant_h / quant_clip.height)
    if quant_w > CONTENT_W:
        quant_w = CONTENT_W
        quant_h = quant_clip.height * (quant_w / quant_clip.width)

    used_h = header_budget + schematic_h + ROW_GAP + quant_h
    cursor = MARGIN_Y + max(0.0, (CONTENT_H - used_h) / 2)

    # Panel a — schematic
    left_a = MARGIN_X + (CONTENT_W - schematic_w) / 2
    page.insert_text(
        (left_a, cursor + LETTER_PT),
        "a",
        fontname="hebo",
        fontsize=LETTER_PT,
        color=INK,
    )
    cursor += LETTER_PT + LETTER_GAP
    rect_a = fitz.Rect(left_a, cursor, left_a + schematic_w, cursor + schematic_h)
    schematic_doc = cache.setdefault(schematic_pdf, fitz.open(schematic_pdf))
    page.show_pdf_page(rect_a, schematic_doc, 0, clip=SCHEMATIC_CLIP)
    cursor = rect_a.y1 + ROW_GAP

    # Panels b–g — quantitative vector grid
    left_q = MARGIN_X + (CONTENT_W - quant_w) / 2
    rect_q = fitz.Rect(left_q, cursor, left_q + quant_w, cursor + quant_h)
    quant_opened = cache.setdefault(quant_pdf, fitz.open(quant_pdf))
    page.show_pdf_page(rect_q, quant_opened, 0, clip=quant_clip)

    if include_extra_pages:
        _append_extra_pages(out, extra_fig_dir, cache)

    combined = out_dir / "figure5_expert_team_composite.pdf"
    out.save(combined, garbage=4, deflate=True)
    if desktop_out is not None:
        try:
            out.save(desktop_out, garbage=4, deflate=True)
        except Exception:
            fallback = desktop_out.with_name(desktop_out.stem + "_A4.pdf")
            out.save(fallback, garbage=4, deflate=True)
            desktop_out = fallback

    preview = out_dir / "figure5_expert_team_composite.png"
    out[0].get_pixmap(dpi=200).save(preview)
    out.close()
    for document in cache.values():
        document.close()
    return combined, preview


def _append_extra_pages(
    out: fitz.Document,
    extra_fig_dir: Path,
    cache: dict[Path, fitz.Document],
) -> None:
    """Optional extended-data page (off by default for the main Figure 5)."""
    available: list[tuple[str, Path]] = []
    for letter, stem in EXTRA_FIGURE_STEMS:
        pdf_path = extra_fig_dir / f"{stem}.pdf"
        png_path = extra_fig_dir / f"{stem}.png"
        if pdf_path.exists():
            available.append((letter, pdf_path))
        elif png_path.exists():
            available.append((letter, png_path))
    if not available:
        return

    page = out.new_page(width=PAGE_W, height=PAGE_H)
    page.draw_rect(page.rect, color=None, fill=(1, 1, 1))
    page.insert_text(
        (MARGIN_X, MARGIN_Y + 10),
        "Extended evidence (majority-consensus Expert Team vs ThyroPADA)",
        fontname="hebo",
        fontsize=9,
        color=INK,
    )
    n = len(available)
    gap = 8.0
    top = MARGIN_Y + 28.0
    usable_h = PAGE_H - top - MARGIN_Y
    slot_h = (usable_h - gap * (n - 1)) / n
    y = top
    for letter, path in available:
        page.insert_text(
            (MARGIN_X, y + LETTER_PT),
            letter,
            fontname="hebo",
            fontsize=LETTER_PT,
            color=INK,
        )
        rect = fitz.Rect(MARGIN_X + 14, y + 2, PAGE_W - MARGIN_X, y + slot_h)
        if path.suffix.lower() == ".pdf":
            doc = cache.setdefault(path, fitz.open(path))
            page.show_pdf_page(rect, doc, 0)
        else:
            page.insert_image(rect, filename=str(path), keep_proportion=True)
        y += slot_h + gap
