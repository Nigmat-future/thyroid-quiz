from pathlib import Path

import fitz
import pytest

from scripts.merge_exploration_figures import FIGURE_SPECS, merge_exploration_pdf


def _write_pdf(path: Path, label: str) -> None:
    document = fitz.open()
    page = document.new_page(width=400, height=300)
    page.insert_text((30, 60), label, fontsize=18)
    document.save(path)
    document.close()


def test_merge_exploration_pdf_requires_all_source_figures(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="fig_case_calibration_abstention"):
        merge_exploration_pdf(source_dir=tmp_path, output_path=tmp_path / "combined.pdf")


def test_merge_exploration_pdf_adds_front_matter_and_all_figures(tmp_path: Path) -> None:
    for spec in FIGURE_SPECS:
        _write_pdf(tmp_path / spec.filename, Path(spec.filename).stem)

    output = merge_exploration_pdf(source_dir=tmp_path, output_path=tmp_path / "combined.pdf")

    assert output.exists()
    document = fitz.open(output)
    assert document.page_count == len(FIGURE_SPECS) + 2
    text = "\n".join(page.get_text() for page in document)
    assert "ThyroPADA" in text
    assert all(Path(spec.filename).stem in text for spec in FIGURE_SPECS)
    document.close()
