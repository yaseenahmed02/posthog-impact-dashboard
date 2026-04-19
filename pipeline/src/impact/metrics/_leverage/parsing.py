"""Shared parsing + numeric helpers for Leverage internals."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

import numpy as np
from dateutil import parser as date_parser

from impact.metrics._leverage.types import MetricComputationError


def zscore(values: Iterable[float]) -> list[float]:
    """Standard-deviation z-score for a 1-D iterable.

    Args:
        values: Numeric samples from the scoring cohort.

    Returns:
        A list of z-scores in the same order. If the cohort has zero variance,
        every entry is 0.0 — preserving a "no signal" result instead of NaN.
    """
    array = np.array(list(values), dtype=float)
    if array.size == 0:
        return []
    std = float(array.std())
    if std == 0.0:
        return [0.0] * array.size
    mean = float(array.mean())
    return ((array - mean) / std).tolist()


def parse_iso(value: str | None) -> datetime:
    """Parse an ISO-8601 string from the cache, raising a domain error on failure."""
    if not value:
        raise MetricComputationError("Missing ISO timestamp in cache row")
    try:
        return date_parser.isoparse(value)
    except (ValueError, TypeError) as exc:
        raise MetricComputationError(
            f"Malformed timestamp {value!r}: {exc}"
        ) from exc
