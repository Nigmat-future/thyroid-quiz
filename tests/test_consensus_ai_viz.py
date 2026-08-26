"""Tests for consensus-versus-ThyroPADA visualization package."""

from __future__ import annotations

import numpy as np

from scripts.consensus_ai_viz.common import (
    doctor_ok,
    load_cohort,
    majority_score,
    refine_consensus,
)
from scripts.consensus_ai_viz.fig04_nri_idi import categorical_nri, idi
from scripts.consensus_ai_viz.fig09_operating_tradeoff import run as run_tradeoff


def test_majority_score_clear_majority():
    assert majority_score(np.array([0.7, 0.7, 0.7, 0.0])) == 0.7
    assert majority_score(np.array([0.0, 0.0, 0.3, 1.0])) == 0.0


def test_cohort_uses_consensus_not_softmean():
    cohort = load_cohort()
    assert len(cohort.question_ids) == 2000
    # team must equal recomputed majority for every row
    recomputed = np.asarray([majority_score(row) for row in cohort.experts], dtype=float)
    assert np.allclose(cohort.team, recomputed)
    # SoftMean would equal the arithmetic mean; consensus should differ on some ties/splits
    soft = cohort.experts.mean(axis=1)
    assert not np.allclose(cohort.team, soft)


def test_strict_abstention_never_correct():
    truths = np.array([1, 0, 1])
    scores = np.array([0.5, 0.5, 0.7])
    assert doctor_ok(truths, scores).tolist() == [False, False, True]


def test_consensus_strata_partition():
    cohort = load_cohort()
    labels = [refine_consensus(row) for row in cohort.experts]
    assert len(labels) == 2000
    assert set(labels) <= {"solid_consensus", "partial_agreement", "any_uncertain", "conflict"}


def test_nri_idi_direction():
    truths = np.array([1, 1, 0, 0])
    old_pred = np.array([False, False, False, False])
    new_pred = np.array([True, True, False, False])
    nri = categorical_nri(truths, old_pred, new_pred)
    assert nri["nri_events"] > 0
    assert idi(truths, np.array([0.2, 0.2, 0.2, 0.2]), np.array([0.9, 0.9, 0.1, 0.1])) > 0


def test_operating_tradeoff_writes_outputs(tmp_path, monkeypatch):
    # Smoke: run tradeoff figure against real cohort but redirect outputs
    import scripts.consensus_ai_viz.common as common
    import scripts.consensus_ai_viz.fig09_operating_tradeoff as mod

    monkeypatch.setattr(common, "OUT_ROOT", tmp_path)
    monkeypatch.setattr(common, "TABLES", tmp_path / "tables")
    monkeypatch.setattr(common, "FIGURES", tmp_path / "figures")
    monkeypatch.setattr(common, "NARRATIVE", tmp_path / "narrative")
    monkeypatch.setattr(mod, "TABLES", tmp_path / "tables")
    details = run_tradeoff()
    assert details["team_specificity"] is not None
    assert (tmp_path / "figures" / "fig09_operating_tradeoff.png").exists()
