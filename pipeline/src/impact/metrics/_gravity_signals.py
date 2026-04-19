"""Pure helpers for the Gravity metric.

Split out of `gravity.py` so the main module stays under the 400-line ceiling.
Nothing here touches SQLite or the contract types — these are side-effect-free
numerical/text helpers that the metric module composes.
"""

from __future__ import annotations

import math
import statistics
from datetime import UTC, datetime

from dateutil import parser as date_parser


def parse_iso(ts: str) -> datetime:
    """Parse an ISO-8601 timestamp into a timezone-aware UTC datetime.

    Args:
        ts: ISO-8601 string (with or without timezone suffix).

    Returns:
        Timezone-aware datetime; naive inputs are treated as UTC.
    """
    dt = date_parser.isoparse(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def top_level_dir(path: str) -> str:
    """First path segment, or '' for root files.

    Example:
        'frontend/src/App.tsx' -> 'frontend'
        'README.md' -> ''
    """
    first, _, rest = path.partition("/")
    return first if rest else ""


def continuity_inverse(weekly_counts: list[int]) -> float:
    """Compute 1 / (1 + pstdev(weekly_counts)).

    Returns 0 when the engineer has no merged PRs — we never reward inactivity with
    an "infinitely uniform" score. Single-bin inputs have no variance and collapse to 1.0.
    """
    if sum(weekly_counts) == 0:
        return 0.0
    if len(weekly_counts) < 2:
        return 1.0
    return 1.0 / (1.0 + statistics.pstdev(weekly_counts))


def median_gap_days(merge_datetimes: list[datetime]) -> float | None:
    """Median gap (in days) between consecutive sorted datetimes.

    Args:
        merge_datetimes: ascending-sorted datetimes.

    Returns:
        Median consecutive gap in days, or None if fewer than 2 datetimes.
    """
    if len(merge_datetimes) < 2:
        return None
    gaps = [
        (merge_datetimes[i] - merge_datetimes[i - 1]).total_seconds() / 86400.0
        for i in range(1, len(merge_datetimes))
    ]
    return statistics.median(gaps)


def return_to_area_inverse(touching_datetimes: list[datetime]) -> float:
    """1 / (1 + median_gap_days). Returns 0 when fewer than 2 datetimes."""
    median = median_gap_days(touching_datetimes)
    if median is None:
        return 0.0
    return 1.0 / (1.0 + median)


def z_scores(values: list[float]) -> list[float]:
    """Z-score each value across the cohort.

    Zero-variance cohorts map to an all-zeros list (no engineer has a meaningful
    deviation from the mean).
    """
    if not values:
        return []
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    sd = math.sqrt(variance)
    if sd == 0:
        return [0.0] * len(values)
    return [(v - mean) / sd for v in values]
