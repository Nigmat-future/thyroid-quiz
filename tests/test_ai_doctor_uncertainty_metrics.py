"""Uncertainty-aware metric contracts for AI–physician assistance."""

from __future__ import annotations

import numpy as np
import pytest

from scripts.integrated.ai_doctor_assistance_policy import apply_policy, score_metrics


def test_metrics_preserve_doctor_uncertainty_as_abstention() -> None:
    """Exact 0.5 is wrong for strict accuracy but excluded from diagnostic rates."""
    truths = np.asarray([0, 1, 1, 0])
    doctor = np.asarray([0.3, 0.5, 0.7, 0.0])
    ai = np.asarray([0.1, 0.8, 0.9, 0.2])
    outcome = apply_policy("doctor_baseline", doctor, ai, np.asarray(["a", "b", "c", "d"]))

    metrics = score_metrics(truths, doctor, outcome.predictions, outcome.abstained)

    assert outcome.abstained.tolist() == [False, True, False, False]
    assert metrics.accuracy == pytest.approx(0.75)
    assert metrics.diagnostic_coverage == pytest.approx(0.75)
    assert metrics.sensitivity == pytest.approx(1.0)
    assert metrics.specificity == pytest.approx(1.0)
