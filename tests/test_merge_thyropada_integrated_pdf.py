"""Tests for final multi-figure PDF assembly."""

from __future__ import annotations

from pathlib import Path

import fitz

from scripts.merge_thyropada_integrated_pdf import merge_figure_pdf_pages


def _make_one_page_pdf(path: Path, text: str) -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    document.save(path)
    document.close()


def test_merge_figure_pdf_pages_when_given_ordered_sources(tmp_path: Path) -> None:
    """Given ordered figure PDFs, preserve page order and searchable text in the result."""
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    output = tmp_path / "combined.pdf"
    _make_one_page_pdf(first, "first figure")
    _make_one_page_pdf(second, "second figure")

    page_count = merge_figure_pdf_pages((first, second), output)

    document = fitz.open(output)
    assert page_count == 2
    assert document.page_count == 2
    assert "first figure" in document[0].get_text()
    assert "second figure" in document[1].get_text()
    document.close()
