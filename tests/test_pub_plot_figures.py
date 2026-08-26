"""Regression tests for publication figure labels."""

from __future__ import annotations

from pathlib import Path

import fitz

from scripts import pub_eda_ext_difficulty_time_learning as extended_figure_module
from scripts import pub_plot_figures as figure_module
from scripts.pub_stratified_analysis import (
    PubRecord,
    StratumReport,
    stratum_report_from_thyropada_metrics,
)


def test_nature_style_uses_print_readable_font_floor() -> None:
    figure_module.setup_nature_style()

    assert figure_module.mpl.rcParams["font.size"] >= 7.5
    assert figure_module.mpl.rcParams["axes.labelsize"] >= 7.5
    assert figure_module.mpl.rcParams["xtick.labelsize"] >= 6.5
    assert figure_module.mpl.rcParams["ytick.labelsize"] >= 6.5
    assert figure_module.mpl.rcParams["legend.fontsize"] >= 6.0


def test_professional_rank_labels_use_primary_intermediate_advanced() -> None:
    # Given: the English labels for professional-title strata.
    # When: publication figures resolve their short and full labels.
    # Then: titles use Primary / Intermediate / Advanced (never Junior/Senior/Jr/Sr).
    assert figure_module.LABEL_EN["初级"] == "Primary"
    assert figure_module.LABEL_EN["中级"] == "Intermediate"
    assert figure_module.LABEL_EN["高级"] == "Advanced"
    assert figure_module.LABEL_EN_FULL["初级"] == "Primary"
    assert figure_module.LABEL_EN_FULL["中级"] == "Intermediate"
    assert figure_module.LABEL_EN_FULL["高级"] == "Advanced"
    assert figure_module.LABEL_EN["初级(<10年)"] == "Junior"
    assert figure_module.LABEL_EN["高级(≥10年)"] == "Senior"
    for label in (
        figure_module.LABEL_EN["初级"],
        figure_module.LABEL_EN["中级"],
        figure_module.LABEL_EN["高级"],
    ):
        assert "junior" not in label.lower()
        assert "senior" not in label.lower()
        assert label not in {"Jr", "Sr"}


def test_case_difficulty_mid_label_does_not_collide_with_rank_intermediate() -> None:
    # Given: “Intermediate” is reserved for the middle professional rank.
    # When: the case-difficulty panel resolves its middle difficulty label.
    # Then: it uses the distinct short label “Mid”.
    assert extended_figure_module.DIFF_EN["中"] == "Mid"


def test_cohort_five_class_mix_labels_every_nonzero_segment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: a cohort whose five response classes include thin 8% and 2% segments.
    records = [
        PubRecord(
            username="doctor-1",
            truth=0,
            score=score,
            answer=answer,
            years_bin="初级(<10年)",
            title_tier="初级",
            hospital_tier="三甲医院",
        )
        for answer, score, count in (
            ("确定不是癌", 0.0, 40),
            ("倾向不是癌", 0.3, 30),
            ("不确定", 0.5, 20),
            ("倾向是癌", 0.7, 8),
            ("确定是癌", 1.0, 2),
        )
        for _ in range(count)
    ]

    def save_pdf(fig, stem: Path) -> None:
        fig.savefig(stem.with_suffix(".pdf"), bbox_inches="tight")

    monkeypatch.setattr(figure_module, "save_pub", save_pdf)

    # When: the cohort figure is rendered.
    stem = tmp_path / "cohort"
    figure_module.plot_cohort_dimension(
        records,
        attr="title_tier",
        order=["初级"],
        figure_title="Cohort by professional rank",
        stem=stem,
    )

    # Then: every nonzero segment value is present in the vector text layer.
    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    lines = {line.strip() for line in text.splitlines()}
    for label in ("40", "30", "20", "8", "2"):
        assert label in lines


def _thyropada_fixture() -> StratumReport:
    return stratum_report_from_thyropada_metrics(
        {
            "n": 2000,
            "auc": 0.9223963417339603,
            "accuracy": 0.781,
            "sensitivity": 0.8834745762711864,
            "specificity": 0.7493455497382199,
            "ppv": 0.52125,
            "npv": 0.9541666666666667,
        }
    )


def _stub_save_pub(monkeypatch, tmp_path: Path) -> None:
    def save_pdf(fig, stem: Path) -> None:
        fig.savefig(stem.with_suffix(".pdf"), bbox_inches="tight")

    monkeypatch.setattr(figure_module, "save_pub", save_pdf)
    monkeypatch.setattr(figure_module, "OUT_DIR", tmp_path)


def test_performance_years_figure_includes_pvalue_annotations(
    tmp_path: Path,
    monkeypatch,
) -> None:
    physician_reports = [
        StratumReport(
            name="初级(<10年)",
            n_physicians=10,
            n_answers=1000,
            auc=0.76,
            accuracy=0.70,
            sensitivity=0.80,
            specificity=0.65,
            ppv=0.40,
            npv=0.90,
        ),
        StratumReport(
            name="高级(≥10年)",
            n_physicians=12,
            n_answers=1200,
            auc=0.84,
            accuracy=0.75,
            sensitivity=0.85,
            specificity=0.70,
            ppv=0.45,
            npv=0.92,
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)
    figure_module.plot_figure2_performance_years(
        {"执业年限": physician_reports},
        thyropada=_thyropada_fixture(),
        trend_p=0.003,
    )
    text = fitz.open(tmp_path / "figure2_performance_years.pdf")[0].get_text()
    assert "P_trend=0.003" in text
    assert "Summary data" not in text
    assert "ThyroPADA" in text
    assert "AUC" in text
    assert "Accuracy" in text
    assert "not case-matched" not in text
    assert "ThyroPADA excluded" not in text


def test_performance_title_figure_uses_ptrend_not_pairwise(
    tmp_path: Path,
    monkeypatch,
) -> None:
    physician_reports = [
        StratumReport(
            name="初级",
            n_physicians=9,
            n_answers=900,
            auc=0.77,
            accuracy=0.70,
            sensitivity=0.80,
            specificity=0.65,
            ppv=0.40,
            npv=0.90,
        ),
        StratumReport(
            name="中级",
            n_physicians=13,
            n_answers=1300,
            auc=0.82,
            accuracy=0.73,
            sensitivity=0.82,
            specificity=0.68,
            ppv=0.43,
            npv=0.91,
        ),
        StratumReport(
            name="高级",
            n_physicians=9,
            n_answers=1100,
            auc=0.84,
            accuracy=0.75,
            sensitivity=0.85,
            specificity=0.70,
            ppv=0.45,
            npv=0.92,
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)
    figure_module.plot_figure2_performance_title(
        {"职称": physician_reports},
        thyropada=_thyropada_fixture(),
        trend_p=0.041,
    )
    page = fitz.open(tmp_path / "figure2_performance_title.pdf")[0]
    text = page.get_text()
    assert "P_trend=0.041" in text
    assert "P=0.364" not in text
    assert "Summary data" not in text
    assert "ThyroPADA vs each" not in text
    assert "Sensitivity" in text
    assert "NPV" in text
    trend = page.search_for("P_trend=0.041")[0]
    auc = page.search_for("AUC")[0]
    assert abs(trend.x0 - auc.x0) < page.rect.width * 0.12
    assert trend.y1 < auc.y0


def test_performance_ptrend_bracket_covers_physician_groups_only(
    monkeypatch,
    tmp_path: Path,
) -> None:
    captured = []

    def capture_figure(figure, stem: Path) -> None:
        del stem
        captured.append(figure)

    reports = [
        StratumReport(name=name, n_physicians=3, n_answers=300, auc=auc)
        for name, auc in (("初级", 0.77), ("中级", 0.82), ("高级", 0.84))
    ]
    reports.append(_thyropada_fixture())
    monkeypatch.setattr(figure_module, "save_pub", capture_figure)

    figure_module.plot_performance_dimension(
        reports,
        [*figure_module.TITLE_ORDER, "ThyroPADA"],
        figure_title="Diagnostic performance by professional rank",
        panel_label="",
        stem=tmp_path / "performance",
        trend_p=0.021,
    )

    bracket = next(
        line
        for line in captured[0].axes[0].lines
        if line.get_label() == "_ptrend_bracket"
    )
    xdata = list(bracket.get_xdata())
    assert min(xdata) < 0
    assert max(xdata) < 0.2
    value_labels = [
        text.get_text()
        for text in captured[0].axes[0].texts
        if text.get_text().isdigit()
    ]
    assert len(value_labels) == 24


def test_format_pvalue_compact() -> None:
    assert figure_module.format_pvalue(0.0004) == "P<0.001"
    assert figure_module.format_pvalue(0.023) == "P=0.023"



def test_performance_title_figure_includes_thyropada(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: Primary / Intermediate / Advanced strata plus pooled ThyroPADA.
    physician_reports = [
        StratumReport(
            name="初级",
            n_physicians=9,
            n_answers=900,
            auc=0.77,
            accuracy=0.70,
            sensitivity=0.80,
            specificity=0.65,
            ppv=0.40,
            npv=0.90,
        ),
        StratumReport(
            name="中级",
            n_physicians=13,
            n_answers=1300,
            auc=0.82,
            accuracy=0.73,
            sensitivity=0.82,
            specificity=0.68,
            ppv=0.43,
            npv=0.91,
        ),
        StratumReport(
            name="高级",
            n_physicians=9,
            n_answers=1100,
            auc=0.84,
            accuracy=0.75,
            sensitivity=0.85,
            specificity=0.70,
            ppv=0.45,
            npv=0.92,
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)

    # When: the professional-rank performance figure includes ThyroPADA.
    stem = tmp_path / "figure2_performance_title"
    figure_module.plot_figure2_performance_title(
        {"职称": physician_reports},
        thyropada=_thyropada_fixture(),
    )

    # Then: ThyroPADA sits beside all three rank strata.
    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    assert "ThyroPADA" in text
    assert "Primary" in text
    assert "Intermediate" in text
    assert "Advanced" in text
    assert "Jr" not in text.split()
    assert "Sr" not in text.split()


def test_performance_hospital_figure_includes_thyropada(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: hospital-tier strata plus pooled ThyroPADA.
    physician_reports = [
        StratumReport(
            name="三甲医院",
            n_physicians=26,
            n_answers=4000,
            auc=0.81,
            accuracy=0.72,
            sensitivity=0.83,
            specificity=0.68,
            ppv=0.44,
            npv=0.91,
        ),
        StratumReport(
            name="其他医院",
            n_physicians=5,
            n_answers=600,
            auc=0.88,
            accuracy=0.80,
            sensitivity=0.70,
            specificity=0.90,
            ppv=0.55,
            npv=0.94,
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)

    # When: the hospital-tier performance figure includes ThyroPADA.
    stem = tmp_path / "figure2_performance_hospital"
    figure_module.plot_figure2_performance_hospital(
        {"医院": physician_reports},
        thyropada=_thyropada_fixture(),
    )

    # Then: ThyroPADA is compared with both hospital tiers.
    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    assert "ThyroPADA" in text
    assert "Class III-A" in text or "Class III Grade A" in text
    assert "Other hospitals" in text


def test_performance_region_figure_includes_thyropada(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: four geographic regions plus ThyroPADA.
    physician_reports = [
        StratumReport(
            name="江西",
            n_physicians=10,
            n_answers=10000,
            auc=0.80,
            accuracy=0.70,
            sensitivity=0.80,
            specificity=0.70,
            ppv=0.45,
            npv=0.90,
        ),
        StratumReport(
            name="广西",
            n_physicians=9,
            n_answers=18000,
            auc=0.82,
            accuracy=0.72,
            sensitivity=0.82,
            specificity=0.72,
            ppv=0.46,
            npv=0.91,
        ),
        StratumReport(
            name="山东",
            n_physicians=5,
            n_answers=10000,
            auc=0.84,
            accuracy=0.74,
            sensitivity=0.84,
            specificity=0.74,
            ppv=0.48,
            npv=0.92,
        ),
        StratumReport(
            name="陕西",
            n_physicians=5,
            n_answers=8000,
            auc=0.79,
            accuracy=0.69,
            sensitivity=0.78,
            specificity=0.69,
            ppv=0.43,
            npv=0.89,
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)

    stem = tmp_path / "figure2_performance_region"
    figure_module.plot_figure2_performance_region(
        {"地区": physician_reports},
        thyropada=_thyropada_fixture(),
    )

    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    assert "ThyroPADA" in text
    assert "Jiangxi" in text
    assert "Guangxi" in text
    assert "Shandong" in text
    assert "Shaanxi" in text


def test_center_forest_marks_thyropada_reference(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: two hospital centers with AUCs below ThyroPADA.
    center_reports = [
        StratumReport(
            name="烟台毓璜顶医院",
            n_physicians=5,
            n_answers=10000,
            auc=0.85,
            auc_ci=(0.80, 0.85, 0.90),
        ),
        StratumReport(
            name="龙南市第一人民医院",
            n_physicians=1,
            n_answers=140,
            auc=0.70,
            auc_ci=(0.55, 0.70, 0.85),
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)

    stem = tmp_path / "figure2_center_forest"
    figure_module.plot_figure2_center_forest(
        center_reports,
        thyropada=_thyropada_fixture(),
    )

    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    assert "ThyroPADA" in text
    assert "Yantai Yuhuangding" in text
    assert "Longnan 1st People's" in text
    assert "92" in text
    assert "not center-matched" in text


def test_polished_center_forest_exposes_label_and_point_columns(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: one multi-physician and one single-physician hospital center.
    center_reports = [
        StratumReport(
            name="烟台毓璜顶医院",
            n_physicians=5,
            n_answers=10000,
            auc=0.85,
            auc_ci=(0.80, 0.85, 0.90),
        ),
        StratumReport(
            name="龙南市第一人民医院",
            n_physicians=1,
            n_answers=140,
            auc=0.70,
            auc_ci=(0.55, 0.70, 0.85),
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)

    # When: the polished center forest is rendered.
    stem = tmp_path / "figure2_center_forest_polished"
    figure_module.plot_figure2_center_forest_polished(
        center_reports,
        thyropada=_thyropada_fixture(),
        stem=stem,
    )

    # Then: the PDF carries the clearer column hierarchy and benchmark label.
    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    assert "Center-level diagnostic performance" in text
    assert "WORK HOSPITAL" in text
    assert "POINT" in text
    assert "AUC" in text
    assert "ThyroPADA benchmark" in text
    assert "0.85" in text
    assert "n=5 physicians" in text


def test_auc_focus_center_forest_hides_physician_metadata(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: center-level reports where only the AUC comparison is in scope.
    center_reports = [
        StratumReport(
            name="烟台毓璜顶医院",
            n_physicians=5,
            n_answers=10000,
            auc=0.85,
            auc_ci=(0.80, 0.85, 0.90),
        ),
        StratumReport(
            name="龙南市第一人民医院",
            n_physicians=1,
            n_answers=140,
            auc=0.70,
            auc_ci=(0.55, 0.70, 0.85),
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)

    # When: the AUC-focused variant is rendered.
    stem = tmp_path / "figure2_center_forest_auc_focus"
    figure_module.plot_figure2_center_forest_polished(
        center_reports,
        thyropada=_thyropada_fixture(),
        stem=stem,
        show_metadata=False,
    )

    # Then: the figure text focuses on hospital AUC and omits people/answer counts.
    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    assert "Center-level AUC" in text
    assert "Yantai Yuhuangding" in text
    assert "Longnan 1st People's" in text
    assert "POINT" in text
    assert "0.85" in text
    assert "ThyroPADA (0.922)" in text
    assert "ThyroPADA benchmark" not in text
    assert "physician" not in text.lower()
    assert "answers" not in text.lower()


def test_center_auc_bar_chart_uses_bars_and_keeps_reference_line(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: two center-level AUC reports and the pooled ThyroPADA reference.
    center_reports = [
        StratumReport(
            name="烟台毓璜顶医院",
            n_physicians=5,
            n_answers=10000,
            auc=0.85,
            auc_ci=(0.80, 0.85, 0.90),
        ),
        StratumReport(
            name="龙南市第一人民医院",
            n_physicians=1,
            n_answers=140,
            auc=0.70,
            auc_ci=(0.55, 0.70, 0.85),
        ),
    ]
    _stub_save_pub(monkeypatch, tmp_path)

    # When: the horizontal bar-chart variant is rendered.
    stem = tmp_path / "figure2_center_bar_auc"
    figure_module.plot_figure2_center_bar_auc(
        center_reports,
        thyropada=_thyropada_fixture(),
        stem=stem,
    )

    # Then: the PDF exposes the AUC bars, CI label, and ThyroPADA reference.
    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    assert "Center-level AUC" in text
    assert "AUC (95% CI)" in text
    assert "Yantai Yuhuangding" in text
    assert "Longnan 1st People's" in text
    assert "ThyroPADA (0.922)" in text
    assert "0.85" in text
    assert "physician" not in text.lower()
    assert "answers" not in text.lower()


def test_center_auc_bar_chart_renders_more_than_eighteen_centers(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Given: twenty named centers, including hospitals added after the original 18-site map.
    center_reports = [
        StratumReport(
            name=name,
            n_physicians=1,
            n_answers=200,
            auc=0.90 - 0.01 * index,
            auc_ci=(0.70, 0.90 - 0.01 * index, 0.95),
        )
        for index, name in enumerate(
            [
                "兵器工业总医院",
                "延安市人民医院",
                "西安北环医院",
                "西北大学第一医院",
                "烟台毓璜顶医院",
                "赣医一附院",
                "南昌大学第二附属医院",
                "桂林医科大学第二附属医院",
                "南昌",
                "江西省妇幼保健院",
                "桂林医科大学第一附属医院",
                "北京天坛医院",
                "九江学院附属医院",
                "核工业四一七医院",
                "桂林医学院第二附属医院",
                "福建医科大学附属第二医院",
                "龙南市第一人民医院",
                "井冈山大学附属医院",
                "金湖县人民医院",
                "上海市同仁医院",
            ]
        )
    ]
    _stub_save_pub(monkeypatch, tmp_path)

    # When: the bar chart is rendered from the full center list.
    stem = tmp_path / "figure2_center_bar_auc_20"
    figure_module.plot_figure2_center_bar_auc(
        center_reports,
        thyropada=_thyropada_fixture(),
        stem=stem,
    )

    # Then: every center label is present; new sites are not dropped at 18.
    text = fitz.open(stem.with_suffix(".pdf"))[0].get_text()
    assert "Jinhu County People's" in text
    assert "Shanghai Tongren" in text
    assert "Jinggangshan U Affil." in text
    assert text.count("0.") >= 20


def test_strategy_years_figure_adds_thyropada_to_overcall_and_score_shift(
    tmp_path: Path,
    monkeypatch,
) -> None:
    physician_reports = [
        StratumReport(
            name="初级(<10年)",
            n_physicians=10,
            n_answers=1000,
            uncertain_rate=0.14,
            uncertain_ci=(0.12, 0.16),
            overcall_benign=0.29,
            undercall_malignant=0.18,
            mean_score_benign=0.39,
            mean_score_malignant=0.70,
            answer_dist={
                "确定不是癌": 0.18,
                "倾向不是癌": 0.29,
                "不确定": 0.14,
                "倾向是癌": 0.28,
                "确定是癌": 0.11,
            },
        ),
        StratumReport(
            name="高级(≥10年)",
            n_physicians=12,
            n_answers=1200,
            uncertain_rate=0.15,
            uncertain_ci=(0.13, 0.17),
            overcall_benign=0.16,
            undercall_malignant=0.14,
            mean_score_benign=0.29,
            mean_score_malignant=0.69,
            answer_dist={
                "确定不是癌": 0.31,
                "倾向不是癌": 0.25,
                "不确定": 0.15,
                "倾向是癌": 0.20,
                "确定是癌": 0.09,
            },
        ),
    ]
    thy = StratumReport(
        name="ThyroPADA",
        n_answers=2000,
        overcall_benign=0.22,
        undercall_malignant=0.11,
        mean_score_benign=0.25,
        mean_score_malignant=0.81,
    )
    _stub_save_pub(monkeypatch, tmp_path)
    figure_module.plot_figure3_strategy_years(
        {"执业年限": physician_reports},
        thyropada=thy,
    )
    text = fitz.open(tmp_path / "figure3_strategy_years.pdf")[0].get_text()
    assert "ThyroPADA" in text
    assert "Response mix" in text
    assert "Overcall" in text
    assert "Uncertainty rate" not in text
    assert "panels a,c remain physician-only" not in text
    assert "Web-2000" not in text
    assert "Overcall: benign scored" not in text


def test_supp_cohort_a4_uses_fixed_page_and_primary_title_labels(
    tmp_path: Path,
    monkeypatch,
) -> None:
    records = [
        PubRecord(
            username="d1",
            truth=0,
            score=0.0,
            answer="确定不是癌",
            years_bin="初级(<10年)",
            title_tier="初级",
            hospital_tier="三甲医院",
            region="江西",
        ),
        PubRecord(
            username="d2",
            truth=1,
            score=1.0,
            answer="确定是癌",
            years_bin="高级(≥10年)",
            title_tier="高级",
            hospital_tier="三甲医院",
            region="广西",
        ),
        PubRecord(
            username="d3",
            truth=0,
            score=0.3,
            answer="倾向不是癌",
            years_bin="初级(<10年)",
            title_tier="中级",
            hospital_tier="三甲医院",
            region="山东",
        ),
        PubRecord(
            username="d4",
            truth=1,
            score=0.7,
            answer="倾向是癌",
            years_bin="高级(≥10年)",
            title_tier="初级",
            hospital_tier="三甲医院",
            region="陕西",
        ),
    ]
    # Expand to satisfy region filter (>=3 physicians is for exclusion note only;
    # payload keeps any non-empty ordered group).
    more = []
    for i in range(8):
        more.append(
            PubRecord(
                username=f"extra-{i}",
                truth=i % 2,
                score=0.5,
                answer="不确定",
                years_bin="初级(<10年)" if i < 4 else "高级(≥10年)",
                title_tier=["初级", "中级", "高级"][i % 3],
                hospital_tier="三甲医院",
                region=["江西", "广西", "山东", "陕西"][i % 4],
            )
        )
    records.extend(more)

    def save_a4(fig, stem: Path) -> None:
        fig.set_size_inches(*figure_module.A4_PORTRAIT_IN)
        fig.savefig(stem.with_suffix(".pdf"), facecolor="white")
        fig.savefig(stem.with_suffix(".png"), dpi=120, facecolor="white")

    monkeypatch.setattr(figure_module, "save_pub_a4", save_a4)
    stem = tmp_path / "fig_s_cohort_overview"
    figure_module.plot_supp_cohort_a4(records, stem=stem)

    doc = fitz.open(stem.with_suffix(".pdf"))
    page = doc[0]
    assert abs(page.rect.width / 72 - figure_module.A4_PORTRAIT_IN[0]) < 0.05
    assert abs(page.rect.height / 72 - figure_module.A4_PORTRAIT_IN[1]) < 0.05
    text = page.get_text()
    assert "Supplementary Figure 1" in text
    title_spans = [
        span
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line.get("spans", [])
        if "Supplementary Figure 1" in span["text"]
    ]
    assert title_spans[0]["size"] >= 10
    assert "Primary" in text
    assert "Intermediate" in text
    assert "Advanced" in text
    assert "Junior" in text
    assert "Senior" in text
    assert "Jr" not in text.split()
    assert "Sr" not in text.split()


def test_compose_a4_panel_page_embeds_vector_pdfs(tmp_path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    panel_a = tmp_path / "panel_a.pdf"
    panel_b = tmp_path / "panel_b.pdf"
    for path, color, marker in (
        (panel_a, "steelblue", "VECTOR_PANEL_A"),
        (panel_b, "darkorange", "VECTOR_PANEL_B"),
    ):
        fig, ax = plt.subplots(figsize=(4, 2))
        ax.set_facecolor(color)
        ax.text(0.5, 0.5, marker, ha="center", va="center", transform=ax.transAxes)
        ax.set_xticks([])
        ax.set_yticks([])
        fig.savefig(path)
        plt.close(fig)

    stem = tmp_path / "stacked"
    figure_module.compose_a4_panel_page(
        [panel_a, panel_b],
        stem=stem,
        figure_title="Supplementary Figure  ·  Test stack",
    )
    page = fitz.open(stem.with_suffix(".pdf"))[0]
    assert abs(page.rect.width / 72 - figure_module.A4_PORTRAIT_IN[0]) < 0.05
    assert abs(page.rect.height / 72 - figure_module.A4_PORTRAIT_IN[1]) < 0.05
    text = page.get_text()
    assert "Supplementary Figure" in text
    title_spans = [
        span
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line.get("spans", [])
        if "Supplementary Figure" in span["text"]
    ]
    assert title_spans[0]["size"] >= 10
    assert "VECTOR_PANEL_A" in text
    assert "VECTOR_PANEL_B" in text
    # The stack uses the A4 height instead of leaving all spare space below it.
    lower_panel = page.search_for("VECTOR_PANEL_B")
    assert lower_panel
    assert lower_panel[0].y0 > page.rect.height * 0.60
    # Vector embed: page should contain Form XObjects, not a single huge image.
    assert page.get_images() == [] or len(page.get_images()) < 4
    assert (stem.with_suffix(".png")).exists()
