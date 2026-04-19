"""Review Capital dimension: the org's implicit trust in a reviewer.

Built on two signals:
  1. PageRank on the reviewer->author directed graph (70%)
  2. Stakes-weighted review load — reviews weighted by the author's blast percentile (30%)

Formula: review_capital_raw = 0.70 * z(pagerank) + 0.30 * z(stakes_weighted_reviews)

Depends on:
  - impact.graph.review_graph (produced by Agent B)
  - blast percentiles (injected by transform/assemble.py after Blast is ranked)
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import numpy as np

from impact.config import REPO_FULL, Window
from impact.graph.review_graph import build_review_graph, compute_pagerank
from impact.metrics.contract import (
    EngineerMetricResult,
    Exemplar,
    MetricBundle,
    confidence_for_review_capital,
    reason_for_confidence,
)

FORMULA_STRING = (
    "review_capital_raw = 0.70·z(pagerank) + 0.30·z(stakes_weighted_reviews)"
)

_COEF_PAGERANK = 0.70
_COEF_STAKES = 0.30


def compute(
    conn: sqlite3.Connection,
    window: Window,
    engineers: list[str],
    blast_percentiles: dict[str, float] | None = None,
) -> MetricBundle:
    """Compute Review Capital for every engineer in the cohort.

    Args:
        conn: Cache DB connection.
        window: Impact window.
        engineers: Logins to rank.
        blast_percentiles: login -> blast percentile [0, 100]. If None, every review
            weights equally (stakes_weighted reduces to review count). Passed by the
            transform layer after Blast Radius has been percentile-ranked.

    Returns:
        MetricBundle with a result per engineer.
    """
    graph = build_review_graph(conn, window)
    pagerank = compute_pagerank(graph)

    reviews_given_counts = _count_reviews_per_engineer(conn, window)
    stakes_weighted = _stakes_weighted_reviews(conn, window, blast_percentiles or {})

    pagerank_array = np.array([pagerank.get(login, 0.0) for login in engineers])
    stakes_array = np.array([stakes_weighted.get(login, 0.0) for login in engineers])

    pagerank_z = _z_score(pagerank_array)
    stakes_z = _z_score(stakes_array)
    raw_scores = _COEF_PAGERANK * pagerank_z + _COEF_STAKES * stakes_z

    results = [
        _build_result(
            login=login,
            raw_score=float(raw_scores[i]),
            pagerank_value=float(pagerank_array[i]),
            stakes_value=float(stakes_array[i]),
            reviews_given=reviews_given_counts.get(login, 0),
            conn=conn,
            window=window,
            blast_percentiles=blast_percentiles or {},
        )
        for i, login in enumerate(engineers)
    ]

    return MetricBundle(
        metric_name="review_capital",
        computed_at=datetime.now(UTC),
        results=results,
        formula_string=FORMULA_STRING,
    )


def _z_score(arr: np.ndarray) -> np.ndarray:
    """Z-score normalization. Zero-std vectors map to zero (no signal)."""
    if arr.size == 0:
        return arr
    std = arr.std()
    if std == 0:
        return np.zeros_like(arr)
    return (arr - arr.mean()) / std


def _count_reviews_per_engineer(conn: sqlite3.Connection, window: Window) -> dict[str, int]:
    """Distinct reviews (PR-reviewer pairs) each engineer submitted in window."""
    rows = conn.execute(
        """
        SELECT r.reviewer_login AS login, COUNT(DISTINCT r.pr_number) AS n
        FROM reviews r
        JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE pr.merged_at >= ? AND pr.merged_at < ?
        GROUP BY r.reviewer_login
        """,
        (window.start.isoformat(), window.end.isoformat()),
    ).fetchall()
    return {row["login"]: row["n"] for row in rows}


def _stakes_weighted_reviews(
    conn: sqlite3.Connection,
    window: Window,
    blast_percentiles: dict[str, float],
) -> dict[str, float]:
    """For each reviewer, sum over reviews of (author_blast_percentile / 100).

    Blast percentile in [0, 100]; we normalize to [0, 1] so weights compose nicely.
    Authors not in blast_percentiles default to 0.5 (median) to avoid zeroing out
    reviews of engineers who weren't ranked for any reason.
    """
    rows = conn.execute(
        """
        SELECT r.reviewer_login AS reviewer, pr.author_login AS author
        FROM reviews r
        JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE pr.merged_at >= ? AND pr.merged_at < ?
        """,
        (window.start.isoformat(), window.end.isoformat()),
    ).fetchall()

    totals: dict[str, float] = {}
    for row in rows:
        author_pct = blast_percentiles.get(row["author"], 50.0) / 100.0
        totals[row["reviewer"]] = totals.get(row["reviewer"], 0.0) + author_pct
    return totals


def _build_result(
    *,
    login: str,
    raw_score: float,
    pagerank_value: float,
    stakes_value: float,
    reviews_given: int,
    conn: sqlite3.Connection,
    window: Window,
    blast_percentiles: dict[str, float],
) -> EngineerMetricResult:
    confidence = confidence_for_review_capital(reviews_given)
    exemplars = _top_stakes_weighted_reviews(conn, window, login, blast_percentiles)

    final_score = 0.0 if reviews_given == 0 else raw_score
    return EngineerMetricResult(
        login=login,
        raw_score=final_score,
        signals={
            "pagerank": pagerank_value,
            "stakes_weighted_reviews": stakes_value,
            "reviews_given": reviews_given,
        },
        exemplars=exemplars,
        confidence=confidence,
    )


def _top_stakes_weighted_reviews(
    conn: sqlite3.Connection,
    window: Window,
    login: str,
    blast_percentiles: dict[str, float],
) -> list[Exemplar]:
    """Top 3 PRs this engineer reviewed, ranked by the PR author's blast percentile."""
    rows = conn.execute(
        """
        SELECT DISTINCT pr.number, pr.title, pr.author_login, pr.additions, pr.deletions
        FROM reviews r
        JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE r.reviewer_login = ?
          AND pr.merged_at >= ? AND pr.merged_at < ?
        """,
        (login, window.start.isoformat(), window.end.isoformat()),
    ).fetchall()

    ranked = sorted(
        rows,
        key=lambda r: blast_percentiles.get(r["author_login"], 50.0),
        reverse=True,
    )[:3]

    return [
        Exemplar(
            kind="high_stakes_review",
            label=_truncate(f"Reviewed #{row['number']}: {row['title']}", 90),
            url=f"https://github.com/{REPO_FULL}/pull/{row['number']}",
            numbers={
                "pr_loc": int(row["additions"]) + int(row["deletions"]),
                "author_blast_percentile": round(
                    blast_percentiles.get(row["author_login"], 50.0), 1
                ),
            },
        )
        for row in ranked
    ]


def _truncate(s: str, n: int) -> str:
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + "…"


def reason_for(reviews_given: int) -> str:
    return reason_for_confidence(
        "review_capital",
        confidence_for_review_capital(reviews_given),
        reviews_given,
    )
