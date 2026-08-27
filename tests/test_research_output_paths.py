"""Redirected research outputs must not land on output/ root."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output"
METRICS = OUTPUT / "physician_metrics"
EDA = OUTPUT / "eda"


def test_live_physician_workbooks_write_under_physician_metrics() -> None:
    from scripts.build_physician_metrics_en_xlsx import OUT as en_out
    from scripts.build_physician_metrics_en_xlsx import SRC as en_src
    from scripts.export_physician_comparison_excels import OUT_DIR
    from scripts.polish_physician_metrics_cn_nature import OUT as cn_out
    from scripts.polish_physician_metrics_cn_nature import SRC as cn_src

    assert OUT_DIR == METRICS
    assert cn_src == METRICS / "答题情况_四表合并.xlsx"
    assert cn_out == METRICS / "答题情况_四表合并.xlsx"
    assert en_src == METRICS / "答题情况_四表合并.xlsx"
    assert en_out == METRICS / "physician_metrics_combined_en.xlsx"


def test_merge_ai_workbooks_stay_with_metrics_and_stack_stays_integrated() -> None:
    from scripts.merge_ai_doctor_comparison import (
        DOC_BIN,
        DOC_FULL,
        DOC_NOFB,
        EXPERT_STACK_SCORES,
        OUT_AI_XLSX,
        OUT_XLSX,
    )

    for path in (DOC_FULL, DOC_NOFB, DOC_BIN, OUT_XLSX, OUT_AI_XLSX):
        assert path.parent == METRICS
    assert EXPERT_STACK_SCORES == OUTPUT / "integrated" / "expert_stack_oof_scores.csv"


def test_ai_metric_workbooks_write_under_physician_metrics() -> None:
    pytest.importorskip("pandas")
    pytest.importorskip("sklearn")


    from scripts._write_ulw_evidence_metrics import OUT as ulw_out
    from scripts.boost_h2o_decontam_auc import OUT_XLSX as boosted
    from scripts.diagnose_fujian_and_honest_auc import OUT_XLSX as honest
    from scripts.eval_ai_2000_from_prod import OUT_XLSX as eval_xlsx
    from scripts.finalize_recalibrated_ai_metrics import OUT_XLSX as recal
    from scripts.rescore_unmatched_45dim import OUT_METRICS as rescored
    from scripts.train_h2o_12k_val_2000 import OUT_XLSX as retrain
    from scripts.train_h2o_12k_val_2000_decontam import OUT_XLSX as decontam

    for path in (eval_xlsx, boosted, honest, recal, rescored, retrain, decontam):
        assert path.parent == METRICS
        assert path.suffix == ".xlsx"
    assert ulw_out == METRICS


def test_root_dumping_figures_write_under_themed_dirs() -> None:
    pytest.importorskip("matplotlib")


    from scripts.plot_auc_nature import OUT_DIR as auc_dir
    from scripts.plot_metrics_table_nature import OUT_DIR as table_dir
    from scripts.prod_eda_nature import OUT_DIR as eda_dir

    assert auc_dir == METRICS
    assert table_dir == METRICS
    assert eda_dir == EDA
