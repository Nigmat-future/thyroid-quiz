"""Publication stratification statistical inference tests."""

from __future__ import annotations

from app.services.pub_strat_stats import (
    bootstrap_auc_ci,
    bootstrap_auc_difference,
    bootstrap_auc_vs_fixed,
    compare_multi_groups_scores,
    compare_two_groups_scores,
    pairwise_auc_comparisons,
    spearman_auc_trend,
    wilson_ci,
)


def test_wilson_ci_bounds() -> None:
    lo, hi = wilson_ci(80, 100)
    assert 0 < lo < 0.85 < hi < 1


def test_bootstrap_auc_ci_deterministic_with_seed() -> None:
    by_user = {
        "a": [(1, 0.9), (1, 0.8), (0, 0.2), (0, 0.1)],
        "b": [(1, 0.7), (0, 0.3), (0, 0.4)],
    }
    lo, point, hi = bootstrap_auc_ci(by_user, n_boot=500, seed=42)
    assert lo <= point <= hi
    assert 0 <= lo <= 1 and 0 <= hi <= 1


def test_mann_whitney_two_groups() -> None:
    g1 = [0.2, 0.3, 0.4, 0.5]
    g2 = [0.6, 0.7, 0.8, 0.9]
    result = compare_two_groups_scores(g1, g2)
    assert result["test"] == "mannwhitneyu"
    assert result["p"] < 0.05


def test_kruskal_three_groups() -> None:
    g = {"初级": [0.2, 0.3], "中级": [0.4, 0.5], "高级": [0.8, 0.9]}
    result = compare_multi_groups_scores(g)
    assert result["test"] == "kruskal"
    assert "p" in result


def test_bootstrap_auc_difference_detects_separation() -> None:
    weak = {
        "a": [(1, 0.4), (1, 0.3), (0, 0.6), (0, 0.7)],
        "b": [(1, 0.35), (0, 0.65), (1, 0.45), (0, 0.55)],
    }
    strong = {
        "c": [(1, 0.95), (1, 0.9), (0, 0.1), (0, 0.05)],
        "d": [(1, 0.92), (0, 0.08), (1, 0.88), (0, 0.12)],
    }
    result = bootstrap_auc_difference(strong, weak, n_boot=400, seed=7)
    assert result["delta"] > 0
    assert result["p"] < 0.05


def test_pairwise_auc_comparisons_includes_holm() -> None:
    groups = {
        "A": {"u1": [(1, 0.9), (0, 0.1), (1, 0.8), (0, 0.2)]},
        "B": {"u2": [(1, 0.6), (0, 0.4), (1, 0.55), (0, 0.45)]},
        "C": {"u3": [(1, 0.7), (0, 0.3), (1, 0.65), (0, 0.35)]},
    }
    result = pairwise_auc_comparisons(groups, n_boot=200, seed=1)
    assert result["k"] == 3
    assert len(result["pairs"]) == 3
    assert all("p_adj" in pair for pair in result["pairs"])


def test_spearman_auc_trend_detects_ordered_increase() -> None:
    groups = {
        "初级": {
            "a": [(1, 0.4), (0, 0.6), (1, 0.35), (0, 0.65)],
            "b": [(1, 0.45), (0, 0.55), (1, 0.4), (0, 0.6)],
        },
        "中级": {
            "c": [(1, 0.7), (0, 0.3), (1, 0.65), (0, 0.35)],
            "d": [(1, 0.72), (0, 0.28), (1, 0.68), (0, 0.32)],
        },
        "高级": {
            "e": [(1, 0.95), (0, 0.05), (1, 0.9), (0, 0.1)],
            "f": [(1, 0.92), (0, 0.08), (1, 0.88), (0, 0.12)],
        },
    }
    result = spearman_auc_trend(groups, ["初级", "中级", "高级"])
    assert result["rho"] > 0
    assert result["p"] < 0.05


def test_spearman_auc_trend_includes_reference_top_rank() -> None:
    groups = {
        "初级(<10年)": {
            "a": [(1, 0.4), (0, 0.6), (1, 0.35), (0, 0.65)],
            "b": [(1, 0.45), (0, 0.55), (1, 0.4), (0, 0.6)],
        },
        "高级(≥10年)": {
            "c": [(1, 0.7), (0, 0.3), (1, 0.65), (0, 0.35)],
            "d": [(1, 0.72), (0, 0.28), (1, 0.68), (0, 0.32)],
        },
    }
    result = spearman_auc_trend(
        groups,
        ["初级(<10年)", "高级(≥10年)", "ThyroPADA"],
        reference_aucs={"ThyroPADA": 0.92},
    )
    assert result["order"][-1] == "ThyroPADA"
    assert result["n_units"] == 5
    assert result["rho"] > 0
    assert result["p"] == result["p"]  # finite


def test_bootstrap_auc_vs_fixed_runs() -> None:
    by_user = {
        "a": [(1, 0.5), (0, 0.5), (1, 0.4), (0, 0.6)],
        "b": [(1, 0.55), (0, 0.45), (1, 0.48), (0, 0.52)],
    }
    fixed = [(1, 0.95), (1, 0.9), (0, 0.1), (0, 0.05), (1, 0.92), (0, 0.08)]
    result = bootstrap_auc_vs_fixed(by_user, fixed, n_boot=300, seed=3)
    assert result["delta"] > 0
    assert 0 <= result["p"] <= 1
