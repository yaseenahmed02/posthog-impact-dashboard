"""Leverage metric — does your work multiply others' work?

Formula (from the plan):
    leverage_raw = 0.35 * z(reviews_weighted)
                 + 0.25 * z(review_revision_ratio)
                 + 0.25 * z(downstream_merges)
                 + 0.15 * z(citations)

Signals are z-normalised across the cohort of engineers with at least one review
given in the window. Engineers with zero reviews are returned with `raw_score=0.0`
and `confidence=INSUFFICIENT`; they're excluded from the z-score cohort so their
zero signals cannot deflate the cohort's variance.

Internal helpers live in `_leverage/` to keep this orchestrator under 400 lines.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from impact.config import Window
from impact.metrics._leverage.citations import apply_citations
from impact.metrics._leverage.downstream import apply_downstream_merges
from impact.metrics._leverage.parsing import zscore
from impact.metrics._leverage.reviews import (
    apply_review_signals,
    load_author_commits_after,
    load_reviews,
)
from impact.metrics._leverage.types import (
    FORMULA_STRING,
    MAX_EXEMPLARS,
    Z_WEIGHT_CITATIONS,
    Z_WEIGHT_DOWNSTREAM,
    Z_WEIGHT_REVIEWS,
    Z_WEIGHT_REVISION,
    EngineerSignals,
    MetricComputationError,
)
from impact.metrics.contract import (
    EngineerMetricResult,
    MetricBundle,
    confidence_for_leverage,
)

__all__ = ["compute", "MetricComputationError"]


def compute(
    conn: sqlite3.Connection,
    window: Window,
    engineers: list[str],
) -> MetricBundle:
    """Compute Leverage scores for every engineer in `engineers`.

    Args:
        conn: Open SQLite connection to the impact cache.
        window: Impact window used for all signal queries.
        engineers: Logins of ranked engineers; every login is present in the
            returned bundle even if they reviewed nothing.

    Returns:
        A `MetricBundle` with one `EngineerMetricResult` per input engineer.
        Engineers with zero reviews get `raw_score = 0.0` and
        `confidence = INSUFFICIENT`; the rest are scored via z-normalised
        sub-signals combined by the formula weights.

    Raises:
        MetricComputationError: If a required cache query fails.
    """
    if not engineers:
        return _empty_bundle()

    signals = _collect_signals(conn, window, set(engineers))
    cohort = _scoring_cohort(signals)
    raw_scores = _compute_raw_scores(signals, cohort)

    results = [
        _build_result(login, signals[login], raw_scores.get(login, 0.0))
        for login in engineers
    ]
    return MetricBundle(
        metric_name="leverage",
        computed_at=datetime.utcnow(),
        results=results,
        formula_string=FORMULA_STRING,
    )


def _collect_signals(
    conn: sqlite3.Connection,
    window: Window,
    engineers: set[str],
) -> dict[str, EngineerSignals]:
    """Populate every sub-signal for every engineer."""
    signals: dict[str, EngineerSignals] = {login: EngineerSignals() for login in engineers}

    reviews_by_engineer = load_reviews(conn, window, engineers)
    author_commits = load_author_commits_after(conn, window)
    for login, reviews in reviews_by_engineer.items():
        apply_review_signals(signals[login], reviews, author_commits)

    apply_downstream_merges(conn, window, signals)
    apply_citations(conn, window, signals)
    return signals


def _scoring_cohort(signals: dict[str, EngineerSignals]) -> list[str]:
    """Logins eligible for z-score normalisation (>=1 review given)."""
    return sorted(login for login, s in signals.items() if s.reviews_given >= 1)


def _compute_raw_scores(
    signals: dict[str, EngineerSignals],
    cohort: list[str],
) -> dict[str, float]:
    """Z-normalise signals across the cohort and combine with formula weights."""
    if not cohort:
        return {}

    reviews_z = zscore([signals[login].reviews_weighted for login in cohort])
    revision_z = zscore([signals[login].review_revision_ratio for login in cohort])
    downstream_z = zscore([signals[login].downstream_merges for login in cohort])
    citations_z = zscore([signals[login].citations for login in cohort])

    return {
        login: (
            Z_WEIGHT_REVIEWS * reviews_z[idx]
            + Z_WEIGHT_REVISION * revision_z[idx]
            + Z_WEIGHT_DOWNSTREAM * downstream_z[idx]
            + Z_WEIGHT_CITATIONS * citations_z[idx]
        )
        for idx, login in enumerate(cohort)
    }


def _build_result(
    login: str, signal: EngineerSignals, raw_score: float
) -> EngineerMetricResult:
    """Assemble the final `EngineerMetricResult` for a single engineer."""
    return EngineerMetricResult(
        login=login,
        raw_score=float(raw_score),
        signals={
            "reviews_weighted": signal.reviews_weighted,
            "review_revision_ratio": signal.review_revision_ratio,
            "downstream_merges": signal.downstream_merges,
            "citations": signal.citations,
            "reviews_given": signal.reviews_given,
        },
        exemplars=signal.exemplars[:MAX_EXEMPLARS],
        confidence=confidence_for_leverage(signal.reviews_given),
    )


def _empty_bundle() -> MetricBundle:
    return MetricBundle(
        metric_name="leverage",
        computed_at=datetime.utcnow(),
        results=[],
        formula_string=FORMULA_STRING,
    )
