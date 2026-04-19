"""Percentile-rank helpers for turning raw metric scores into [0, 100] percentiles."""

from __future__ import annotations

from scipy.stats import rankdata


def percentile_ranks(raw_scores: list[float]) -> list[float]:
    """Convert raw scores to percentile ranks in [0, 100].

    Uses 'average' tie method: tied scores share the average of their ranks.
    A score equal to the max gets 100.0; equal to the min gets a positive value
    (never 0.0, since we divide by N and all scores have at least rank 1).
    Empty input returns empty list.
    """
    if not raw_scores:
        return []
    ranks = rankdata(raw_scores, method="average")
    n = len(raw_scores)
    return [float(r / n * 100.0) for r in ranks]


def composite_percentile(dim_percentiles: list[float]) -> float:
    """Mean of the five dimension percentiles. Asserts five values provided."""
    if len(dim_percentiles) != 5:
        raise ValueError(
            f"composite requires 5 dimension percentiles, got {len(dim_percentiles)}"
        )
    return sum(dim_percentiles) / 5.0
