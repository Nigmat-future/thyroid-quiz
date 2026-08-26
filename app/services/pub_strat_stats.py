"""Publication stratification statistical inference."""

from __future__ import annotations

import itertools
from collections.abc import Sequence

import numpy as np
from scipy import stats


def _points_to_auc(points: Sequence[tuple[int, float]]) -> float | None:
    if not points:
        return None
    scores = np.asarray([score for _, score in points], dtype=float)
    labels = np.asarray([truth for truth, _ in points], dtype=int)
    positives = labels == 1
    negatives = labels == 0
    n_pos = int(positives.sum())
    n_neg = int(negatives.sum())
    if n_pos == 0 or n_neg == 0:
        return None

    ranks = stats.rankdata(scores, method="average")
    rank_sum_pos = float(ranks[positives].sum())
    return (rank_sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def bootstrap_auc_ci(
    by_user: dict[str, list[tuple[int, float]]],
    *,
    n_boot: int = 2000,
    seed: int | None = None,
) -> tuple[float, float, float]:
    """Cluster-bootstrap AUC by physician username; returns (lo, point, hi)."""
    if not by_user:
        return (float("nan"), float("nan"), float("nan"))

    users = list(by_user.keys())
    all_points = [point for points in by_user.values() for point in points]
    point = _points_to_auc(all_points)
    if point is None:
        return (float("nan"), float("nan"), float("nan"))

    rng = np.random.default_rng(seed)
    boot_aucs: list[float] = []
    for _ in range(n_boot):
        sampled_users = rng.choice(users, size=len(users), replace=True)
        boot_points = [point for user in sampled_users for point in by_user[user]]
        boot_auc = _points_to_auc(boot_points)
        if boot_auc is not None:
            boot_aucs.append(boot_auc)

    if not boot_aucs:
        return (float("nan"), point, float("nan"))

    lo, hi = np.percentile(boot_aucs, [2.5, 97.5])
    return (float(lo), point, float(hi))


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if total <= 0:
        return (float("nan"), float("nan"))

    p_hat = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p_hat + z2 / (2.0 * total)) / denom
    margin = (
        z
        * np.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * total)) / total)
        / denom
    )
    return (float(center - margin), float(center + margin))


def compare_two_groups_scores(a: list[float], b: list[float]) -> dict:
    """Two-group comparison using two-sided Mann-Whitney U."""
    statistic, p_value = stats.mannwhitneyu(a, b, alternative="two-sided")
    return {
        "test": "mannwhitneyu",
        "statistic": float(statistic),
        "p": float(p_value),
        "n1": len(a),
        "n2": len(b),
    }


def _tie_correction_factor(ranks: np.ndarray) -> float:
    _, counts = np.unique(ranks, return_counts=True)
    tied = counts[counts > 1]
    if tied.size == 0:
        return 1.0
    n = ranks.size
    tie_sum = float(np.sum(tied**3 - tied))
    return 1.0 - tie_sum / (n**3 - n)


def _dunn_pairwise(groups: dict[str, list[float]]) -> list[dict]:
    """Pairwise Dunn tests with Holm-adjusted p-values."""
    names = list(groups.keys())
    values: list[float] = []
    labels: list[str] = []
    for name, scores in groups.items():
        values.extend(scores)
        labels.extend([name] * len(scores))

    value_array = np.asarray(values, dtype=float)
    ranks = stats.rankdata(value_array, method="average")
    n_total = value_array.size
    tie_factor = _tie_correction_factor(ranks)

    rank_sums = {name: 0.0 for name in names}
    sizes = {name: 0 for name in names}
    for label, rank in zip(labels, ranks, strict=True):
        rank_sums[label] += float(rank)
        sizes[label] += 1

    variance_base = (n_total * (n_total + 1) / 12.0) * tie_factor
    pairs: list[dict] = []
    for group_a, group_b in itertools.combinations(names, 2):
        n_a = sizes[group_a]
        n_b = sizes[group_b]
        mean_rank_a = rank_sums[group_a] / n_a
        mean_rank_b = rank_sums[group_b] / n_b
        se = np.sqrt(variance_base * (1.0 / n_a + 1.0 / n_b))
        z_stat = (mean_rank_a - mean_rank_b) / se if se > 0 else 0.0
        p_value = float(2.0 * stats.norm.sf(abs(z_stat)))
        pairs.append(
            {
                "group_a": group_a,
                "group_b": group_b,
                "z": float(z_stat),
                "p": p_value,
            }
        )

    raw_p = [item["p"] for item in pairs]
    adjusted = _holm_adjust(raw_p)
    for item, p_adj in zip(pairs, adjusted, strict=True):
        item["p_adj"] = p_adj
    return pairs


def _holm_adjust(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values."""
    m = len(p_values)
    if m == 0:
        return []

    order = sorted(range(m), key=lambda idx: p_values[idx])
    adjusted = [1.0] * m
    prev = 0.0
    for rank, idx in enumerate(order):
        raw = min(1.0, p_values[idx] * (m - rank))
        corrected = max(prev, raw)
        adjusted[idx] = corrected
        prev = corrected
    return adjusted


def compare_multi_groups_scores(groups: dict[str, list[float]]) -> dict:
    """Multi-group comparison using Kruskal-Wallis with optional Dunn posthoc."""
    samples = [scores for scores in groups.values() if scores]
    if len(samples) < 2:
        return {"test": "kruskal", "p": float("nan"), "statistic": float("nan")}

    statistic, p_value = stats.kruskal(*samples)
    result = {
        "test": "kruskal",
        "statistic": float(statistic),
        "p": float(p_value),
        "k": len(samples),
    }

    if len(samples) >= 3 and p_value < 0.05:
        result["posthoc"] = _dunn_pairwise(groups)
    elif len(samples) == 2 and p_value < 0.05:
        # For binary strata, also surface an explicit two-group Mann-Whitney.
        names = [name for name, scores in groups.items() if scores]
        if len(names) == 2:
            mwu = compare_two_groups_scores(groups[names[0]], groups[names[1]])
            result["posthoc"] = [
                {
                    "group_a": names[0],
                    "group_b": names[1],
                    "z": mwu["statistic"],
                    "p": mwu["p"],
                    "p_adj": mwu["p"],
                    "test": "mannwhitneyu",
                }
            ]
    return result


def _bootstrap_p_two_sided(samples: Sequence[float], observed: float) -> float:
    """Two-sided bootstrap p for H0: parameter == 0 using the percentile method."""
    if not samples:
        return float("nan")
    arr = np.asarray(samples, dtype=float)
    # Proportion of bootstrap replicates on each side of 0.
    p_le = float(np.mean(arr <= 0.0))
    p_ge = float(np.mean(arr >= 0.0))
    p = 2.0 * min(p_le, p_ge)
    # Guard against exact zeros / floating noise.
    if observed == 0.0:
        return 1.0
    return float(min(1.0, max(p, 1.0 / (len(arr) + 1))))


def spearman_auc_trend(
    groups: dict[str, dict[str, list[tuple[int, float]]]],
    order: Sequence[str],
    *,
    reference_aucs: dict[str, float] | None = None,
) -> dict:
    """Ordered-group AUC trend via Spearman of unit-level AUC vs rank index.

    Each physician contributes one AUC. Optional ``reference_aucs`` (e.g. ThyroPADA)
    inserts a single point at that group's ordinal rank so AI can sit at the top of
    the ordered scale.
    """
    reference_aucs = reference_aucs or {}
    ordinal: list[float] = []
    aucs: list[float] = []
    n_by_group: dict[str, int] = {}
    for rank, name in enumerate(order):
        if name in reference_aucs:
            ordinal.append(float(rank))
            aucs.append(float(reference_aucs[name]))
            n_by_group[name] = 1
            continue
        by_user = groups.get(name) or {}
        n_by_group[name] = len(by_user)
        for points in by_user.values():
            value = _points_to_auc(points)
            if value is None:
                continue
            ordinal.append(float(rank))
            aucs.append(float(value))

    if len(aucs) < 3 or len({int(v) for v in ordinal}) < 2:
        return {
            "test": "spearman_auc_trend",
            "rho": float("nan"),
            "p": float("nan"),
            "n_units": len(aucs),
            "n_physicians": len(aucs) - sum(1 for n in order if n in reference_aucs),
            "n_by_group": n_by_group,
            "order": list(order),
        }

    rho, p_value = stats.spearmanr(ordinal, aucs)
    return {
        "test": "spearman_auc_trend",
        "rho": float(rho),
        "p": float(p_value),
        "n_units": len(aucs),
        "n_physicians": len(aucs) - sum(1 for n in order if n in reference_aucs),
        "n_by_group": n_by_group,
        "order": list(order),
    }


def bootstrap_auc_difference(
    by_user_a: dict[str, list[tuple[int, float]]],
    by_user_b: dict[str, list[tuple[int, float]]],
    *,
    n_boot: int = 2000,
    seed: int | None = None,
) -> dict:
    """Independent physician-cluster bootstrap of AUC_A − AUC_B with two-sided p."""
    auc_a = _points_to_auc([pt for pts in by_user_a.values() for pt in pts])
    auc_b = _points_to_auc([pt for pts in by_user_b.values() for pt in pts])
    if auc_a is None or auc_b is None or not by_user_a or not by_user_b:
        return {
            "test": "cluster_bootstrap_auc_diff",
            "auc_a": auc_a,
            "auc_b": auc_b,
            "delta": float("nan"),
            "ci": (float("nan"), float("nan")),
            "p": float("nan"),
            "n_physicians_a": len(by_user_a),
            "n_physicians_b": len(by_user_b),
            "n_boot": n_boot,
        }

    users_a = list(by_user_a.keys())
    users_b = list(by_user_b.keys())
    rng = np.random.default_rng(seed)
    deltas: list[float] = []
    for _ in range(n_boot):
        sample_a = rng.choice(users_a, size=len(users_a), replace=True)
        sample_b = rng.choice(users_b, size=len(users_b), replace=True)
        boot_a = _points_to_auc([pt for user in sample_a for pt in by_user_a[user]])
        boot_b = _points_to_auc([pt for user in sample_b for pt in by_user_b[user]])
        if boot_a is None or boot_b is None:
            continue
        deltas.append(boot_a - boot_b)

    delta = float(auc_a - auc_b)
    if not deltas:
        return {
            "test": "cluster_bootstrap_auc_diff",
            "auc_a": float(auc_a),
            "auc_b": float(auc_b),
            "delta": delta,
            "ci": (float("nan"), float("nan")),
            "p": float("nan"),
            "n_physicians_a": len(users_a),
            "n_physicians_b": len(users_b),
            "n_boot": n_boot,
        }

    lo, hi = np.percentile(deltas, [2.5, 97.5])
    return {
        "test": "cluster_bootstrap_auc_diff",
        "auc_a": float(auc_a),
        "auc_b": float(auc_b),
        "delta": delta,
        "ci": (float(lo), float(hi)),
        "p": _bootstrap_p_two_sided(deltas, delta),
        "n_physicians_a": len(users_a),
        "n_physicians_b": len(users_b),
        "n_boot": len(deltas),
    }


def pairwise_auc_comparisons(
    groups: dict[str, dict[str, list[tuple[int, float]]]],
    *,
    n_boot: int = 2000,
    seed: int = 42,
) -> dict:
    """All pairwise cluster-bootstrap AUC tests with Holm-adjusted p-values."""
    names = [name for name, by_user in groups.items() if by_user]
    pairs: list[dict] = []
    for i, name_a in enumerate(names):
        for name_b in names[i + 1 :]:
            result = bootstrap_auc_difference(
                groups[name_a],
                groups[name_b],
                n_boot=n_boot,
                seed=seed + i * 17 + names.index(name_b),
            )
            pairs.append(
                {
                    "group_a": name_a,
                    "group_b": name_b,
                    **result,
                }
            )
    raw_p = [pair.get("p", float("nan")) for pair in pairs]
    finite_idx = [i for i, p in enumerate(raw_p) if p == p]  # not NaN
    adjusted = [float("nan")] * len(pairs)
    if finite_idx:
        holm = _holm_adjust([float(raw_p[i]) for i in finite_idx])
        for idx, p_adj in zip(finite_idx, holm, strict=True):
            adjusted[idx] = p_adj
    for pair, p_adj in zip(pairs, adjusted, strict=True):
        pair["p_adj"] = p_adj
    return {"test": "pairwise_cluster_bootstrap_auc", "k": len(names), "pairs": pairs}


def bootstrap_auc_vs_fixed(
    by_user: dict[str, list[tuple[int, float]]],
    fixed_points: list[tuple[int, float]],
    *,
    n_boot: int = 2000,
    seed: int | None = None,
) -> dict:
    """Compare a physician-clustered AUC against a fixed comparator AUC (e.g. ThyroPADA).

    The comparator is case-bootstrapped; the physician side remains physician-clustered.
    """
    auc_group = _points_to_auc([pt for pts in by_user.values() for pt in pts])
    auc_fixed = _points_to_auc(fixed_points)
    if auc_group is None or auc_fixed is None or not by_user or not fixed_points:
        return {
            "test": "cluster_vs_case_bootstrap_auc_diff",
            "auc_group": auc_group,
            "auc_fixed": auc_fixed,
            "delta": float("nan"),
            "ci": (float("nan"), float("nan")),
            "p": float("nan"),
            "n_physicians": len(by_user),
            "n_fixed": len(fixed_points),
            "n_boot": n_boot,
        }

    users = list(by_user.keys())
    fixed_arr = np.asarray(fixed_points, dtype=float)
    rng = np.random.default_rng(seed)
    deltas: list[float] = []
    for _ in range(n_boot):
        sample_users = rng.choice(users, size=len(users), replace=True)
        boot_group = _points_to_auc([pt for user in sample_users for pt in by_user[user]])
        idx = rng.choice(len(fixed_arr), size=len(fixed_arr), replace=True)
        boot_fixed = _points_to_auc(
            [(int(fixed_arr[i, 0]), float(fixed_arr[i, 1])) for i in idx]
        )
        if boot_group is None or boot_fixed is None:
            continue
        # ThyroPADA − group, matching the manuscript framing.
        deltas.append(boot_fixed - boot_group)

    delta = float(auc_fixed - auc_group)
    if not deltas:
        return {
            "test": "cluster_vs_case_bootstrap_auc_diff",
            "auc_group": float(auc_group),
            "auc_fixed": float(auc_fixed),
            "delta": delta,
            "ci": (float("nan"), float("nan")),
            "p": float("nan"),
            "n_physicians": len(users),
            "n_fixed": len(fixed_points),
            "n_boot": n_boot,
        }

    lo, hi = np.percentile(deltas, [2.5, 97.5])
    return {
        "test": "cluster_vs_case_bootstrap_auc_diff",
        "auc_group": float(auc_group),
        "auc_fixed": float(auc_fixed),
        "delta": delta,
        "ci": (float(lo), float(hi)),
        "p": _bootstrap_p_two_sided(deltas, delta),
        "n_physicians": len(users),
        "n_fixed": len(fixed_points),
        "n_boot": len(deltas),
    }
