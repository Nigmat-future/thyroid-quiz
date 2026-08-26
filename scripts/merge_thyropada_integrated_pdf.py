"""Lossless assembly of the final paired-analysis PDF from figure pages."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import fitz


@dataclass(frozen=True, slots=True)
class PdfAssemblyError(ValueError):
    """Raised when a requested PDF page source is not available."""

    path: Path

    def __str__(self) -> str:
        return f"missing PDF source: {self.path}"


def merge_figure_pdf_pages(input_paths: Sequence[Path], output_path: Path) -> int:
    """Merge complete figure PDFs in order, retaining their vector/text layers."""
    if not input_paths:
        raise PdfAssemblyError(output_path)
    for path in input_paths:
        if not path.is_file():
            raise PdfAssemblyError(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()
    with fitz.open() as destination:
        for path in input_paths:
            with fitz.open(path) as source:
                destination.insert_pdf(source)
        destination.set_metadata(
            {
                "title": "ThyroPADA and physician complementary analysis",
                "author": "ThyroPADA study team",
                "subject": "Paired AI–physician performance and assistance analysis",
            }
        )
        page_count = destination.page_count
        destination.save(output_path, garbage=4, deflate=True)
    return page_count
