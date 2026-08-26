"""Tests for translating publication figure PDFs without rasterizing pages."""

from __future__ import annotations

from pathlib import Path

import fitz
from pypdf import PdfReader

from scripts.translate_figures_combined_to_zh import TRANSLATIONS, translate_figure_pdf

ROOT = Path(__file__).resolve().parents[1]


def test_translate_figure_pdf_replaces_english_text_in_pdf_layer(tmp_path: Path) -> None:
    source_path = tmp_path / "source.pdf"
    target_path = tmp_path / "translated.pdf"
    source = fitz.open()
    page = source.new_page(width=300, height=200)
    page.insert_text((30, 40), "Junior", fontsize=12)
    page.insert_text((30, 80), "Accuracy", fontsize=12)
    page.insert_text((30, 120), "Easy", fontsize=12)
    page.insert_text((30, 160), "PPV", fontsize=6.5)
    source.save(source_path)
    source.close()

    translated_count = translate_figure_pdf(source_path, target_path)

    text = PdfReader(str(target_path)).pages[0].extract_text()
    normalized_text = text.replace("\n", "")
    assert translated_count == 4
    assert "初级" in normalized_text
    assert "准确率" in normalized_text
    assert "易" in normalized_text
    assert "阳性预测值" in normalized_text
    assert "Junior" not in text
    assert "Accuracy" not in text
    assert "Easy" not in text
    assert "PPV" not in text


def test_translate_figure_pdf_expands_short_metric_tick_labels(tmp_path: Path) -> None:
    source_path = ROOT / "output" / "pub" / "figure2_performance_years.pdf"
    target_path = tmp_path / "figure2_performance_years_zh.pdf"

    translated_count = translate_figure_pdf(source_path, target_path)

    text = PdfReader(str(target_path)).pages[0].extract_text().replace("\n", "")
    assert translated_count > 0
    assert "阳性预测值" in text
    assert "阴性预测值" in text
    assert "PPV" not in text
    assert "NPV" not in text


def test_translation_dictionary_localizes_technical_terms() -> None:
    error_bar_note = (
        "Error bars: physician-clustered bootstrap 95% CI (AUC) or Wilson 95% CI (rates). "
        "Scores: 0 / 0.3 / 0.5 / 0.7 / 1.0.  n under a: physicians / answered items."
    )

    assert "威尔逊" in TRANSLATIONS[error_bar_note]
    assert "Wilson" not in TRANSLATIONS[error_bar_note]
    assert "ROC" not in TRANSLATIONS["Figure S2  Pooled ROC curves by stratum"]
    assert all("Wilson" not in value and "ROC" not in value for value in TRANSLATIONS.values())


def test_translation_dictionary_localizes_updated_hospital_classes() -> None:
    # Given: the English labels used by the updated hospital-tier panels.
    # When: the combined figure PDF is translated.
    # Then: the requested two Chinese hospital classes are used.
    assert TRANSLATIONS["Class III-A"] == "三甲医院"
    assert TRANSLATIONS["Other hospitals"] == "其他医院"
    assert TRANSLATIONS["Class III-A  0.806"] == "三甲医院  0.806"
    assert TRANSLATIONS["Other hospitals  0.885"] == "其他医院  0.885"
    assert TRANSLATIONS["Class III-A Other hospitals"] == "三甲医院  其他医院"
    assert TRANSLATIONS["Jr  0.754"] == "初级  0.754"


def test_translation_dictionary_localizes_jr_intermediate_sr_labels() -> None:
    # Given: legacy Jr/Sr labels and the new Primary/Advanced title labels.
    # When: the vector PDF text layer is translated.
    # Then: all three title tiers become their Chinese equivalents.
    assert TRANSLATIONS["Jr"] == "初级"
    assert TRANSLATIONS["Primary"] == "初级"
    assert TRANSLATIONS["Intermediate"] == "中级"
    assert TRANSLATIONS["Sr"] == "高级"
    assert TRANSLATIONS["Advanced"] == "高级"
    assert TRANSLATIONS["Jr  0.754"] == "初级  0.754"
    assert TRANSLATIONS["Primary  0.754"] == "初级  0.754"
    assert TRANSLATIONS["Intermediate  0.818"] == "中级  0.818"
    assert TRANSLATIONS["Sr  0.841"] == "高级  0.841"
    assert TRANSLATIONS["Advanced  0.841"] == "高级  0.841"


def test_translation_dictionary_localizes_updated_hospital_prevalence_note() -> None:
    source_note = (
        "Physicians with ≥50 answered items. Malignant ground-truth prevalence: "
        "Class III-A 23.4%, Other hospitals 23.4%."
    )

    assert TRANSLATIONS[source_note] == (
        "纳入答题数≥50 的医师。恶性金标准占比：三甲医院 23.4%，其他医院 23.4%。"
    )
