# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf"]
# ///
"""Vector PDF crop, composition, and merge operations for revised figures."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Final

import fitz

PAGE_W: Final = 595.2756
PAGE_H: Final = 841.8898


def crop_pdf(source: Path, destination: Path, clip: fitz.Rect) -> Path:
    """Copy one clipped vector PDF page to a tight new page."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(source) as source_doc:
        output = fitz.open()
        page = output.new_page(width=clip.width, height=clip.height)
        page.show_pdf_page(page.rect, source_doc, 0, clip=clip)
        output.save(destination)
        output.close()
    return destination


def compose_a4(destination: Path, panels: Sequence[tuple[Path, fitz.Rect]]) -> Path:
    """Place vector PDF panels into explicit A4 rectangles."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    output = fitz.open()
    page = output.new_page(width=PAGE_W, height=PAGE_H)
    page.draw_rect(page.rect, color=None, fill=(1, 1, 1))
    documents: list[fitz.Document] = []
    try:
        for path, rectangle in panels:
            document = fitz.open(path)
            documents.append(document)
            page.show_pdf_page(rectangle, document, 0, keep_proportion=True)
        output.save(destination)
    finally:
        for document in documents:
            document.close()
        output.close()
    return destination


def merge_pages(destination: Path, sources: Sequence[Path]) -> Path:
    """Merge ordered single-page PDFs without rasterization."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    output = fitz.open()
    for source in sources:
        with fitz.open(source) as document:
            output.insert_pdf(document)
    output.save(destination)
    output.close()
    return destination
