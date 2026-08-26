"""Unit tests for AI–team enrichment metrics and strata conservation."""

from __future__ import annotations

import numpy as np

from scripts.ai_team_enriched.common import (
    auc_score,
    binary_metrics,
    doctor_ok,
    refine_consensus,
)
from scripts.ai_team_enriched.w1_error_typology import compute_rows
from scripts.ai_team_enriched.w3_operating_parity import _best_threshold_for_target
from scripts.ai_team_enriched.w9_dca import net_benefit
from scripts.ai_team_enriched.w10_nri_idi import categorical_nri, idi


def test_auc_perfect_and_random():
    y = np.array([0, 0, 1, 1])
    assert auc_score(y, np.array([0.1, 0.2, 0.8, 0.9])) == 1.0
    # ties yield 0.5
    assert abs(auc_score(y, np.array([0.5, 0.5, 0.5, 0.5])) - 0.5) < 1e-9


def test_binary_metrics_and_abstention():
    truths = np.array([1, 0, 1, 0])
    pred = np.array([True, False, False, False])
    m = binary_metrics(truths, pred)
    assert m["tp"] == 1
    assert m["fn"] == 1
    assert m["tn"] == 2
    assert m["fp"] == 0
    scores = np.array([0.7, 0.5, 0.3, 0.2])
    ok = doctor_ok(truths, scores)
    # 0.5 abstention is never correct
    assert ok.tolist() == [True, False, False, True]


def test_quadrant_counts_conserve_n():
    _, summary = compute_rows()
    stack = next(
        r
        for r in summary
        if r["reader"] == "ExpertStack" and r["truth"] == "all" and r["difficulty"] == "all"
    )
    assert stack["both"] + stack["team_only"] + stack["ai_only"] + stack["neither"] == stack["n"]
    assert stack["n"] == 2000


def test_operating_parity_target_spec_close():
    rng = np.random.default_rng(0)
    truths = np.array([0] * 70 + [1] * 30)
    scores = np.clip(truths + rng.normal(0, 0.3, size=100), 0, 1)
    team_spec = 0.9
    best = _best_threshold_for_target(truths, scores, target_spec=team_spec)
    assert best["specificity"] is not None
    assert abs(best["specificity"] - team_spec) <= 0.15


def test_consensus_labels_partition():
    assert refine_consensus(np.array([0.7, 0.7, 0.7, 0.7])) == "solid_consensus"
    assert refine_consensus(np.array([0.0, 0.0, 1.0, 1.0])) == "conflict"
    assert refine_consensus(np.array([0.0, 0.0, 0.0, 0.5])) == "any_uncertain"
    assert refine_consensus(np.array([0.0, 0.0, 0.3, 0.3])) == "partial_agreement"
    # strata on full cohort partition n
    from scripts.ai_team_enriched.common import load_cohort

    cohort = load_cohort()
    labels = [refine_consensus(row) for row in cohort.experts]
    assert len(labels) == 2000
    assert set(labels) <= {"solid_consensus", "partial_agreement", "any_uncertain", "conflict"}


def test_dca_treat_none_is_zero():
    truths = np.array([0, 1, 0, 1])
    pred = np.array([False, False, False, False])
    assert net_benefit(truths, pred, 0.2) == 0.0


def test_nri_idi_known_direction():
    truths = np.array([1, 1, 0, 0])
    old_pred = np.array([False, False, False, False])
    new_pred = np.array([True, True, False, False])
    nri = categorical_nri(truths, old_pred, new_pred)
    assert nri["nri_events"] > 0
    old_s = np.array([0.2, 0.2, 0.2, 0.2])
    new_s = np.array([0.9, 0.9, 0.1, 0.1])
    assert idi(truths, old_s, new_s) > 0
