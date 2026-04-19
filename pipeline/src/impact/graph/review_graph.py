"""Directed review graph shared between Leverage and Review Capital.

An edge `A -> B` means "A submitted a review on a PR authored by B" — a directed
trust signal. Weight is the number of distinct PRs A reviewed that B authored,
scoped to the impact window (we only count reviews on PRs whose `merged_at`
falls inside the window).

Both `build_review_graph` and `compute_pagerank` are pure: they perform a single
SQL read (in the case of build) and no further I/O. Review Capital re-uses both
to compute PageRank on the same graph instance.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict

import networkx as nx

from impact.config import Window


class ReviewGraphError(Exception):
    """Raised when the review graph cannot be constructed from cache data."""


def build_review_graph(conn: sqlite3.Connection, window: Window) -> nx.DiGraph:
    """Build a weighted directed review graph over the impact window.

    An edge `reviewer -> author` is added with weight = number of distinct PRs
    that `reviewer` reviewed and `author` authored, restricted to PRs whose
    `merged_at` falls in `[window.start, window.end]`. Self-loops (a reviewer
    reviewing their own PR) are defensively excluded — GitHub's review surface
    doesn't permit it, but malformed cache data shouldn't crash downstream.

    Args:
        conn: Open SQLite connection to the impact cache.
        window: Impact window; PRs outside this range are ignored.

    Returns:
        A `networkx.DiGraph` whose nodes are GitHub logins and whose edges
        carry an integer `weight` attribute. Empty if no qualifying reviews.

    Raises:
        ReviewGraphError: If the underlying SQL query fails.
    """
    edge_weights = _fetch_edge_weights(conn, window)

    graph: nx.DiGraph = nx.DiGraph()
    for (reviewer, author), weight in edge_weights.items():
        if reviewer == author:
            continue
        graph.add_edge(reviewer, author, weight=weight)
    return graph


def _fetch_edge_weights(
    conn: sqlite3.Connection, window: Window
) -> dict[tuple[str, str], int]:
    """Return a dict keyed by (reviewer, author) -> distinct-PR review count."""
    query = """
        SELECT r.reviewer_login AS reviewer,
               pr.author_login AS author,
               COUNT(DISTINCT r.pr_number) AS weight
        FROM reviews r
        JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE pr.merged_at IS NOT NULL
          AND pr.merged_at >= ?
          AND pr.merged_at <= ?
        GROUP BY r.reviewer_login, pr.author_login
    """
    try:
        rows = conn.execute(
            query, (window.start.isoformat(), window.end.isoformat())
        ).fetchall()
    except sqlite3.Error as exc:
        raise ReviewGraphError(
            f"Failed to load review-graph edges from cache: {exc}"
        ) from exc

    weights: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        reviewer = row["reviewer"]
        author = row["author"]
        if not reviewer or not author:
            continue
        weights[(reviewer, author)] += int(row["weight"])
    return weights


def compute_pagerank(g: nx.DiGraph, damping: float = 0.85) -> dict[str, float]:
    """Run weighted PageRank over the review graph.

    PageRank here answers "whose reviews keep pulling you in?" — an author node
    that accumulates many weighted inbound edges from high-ranked reviewers
    scores highly. Edge weights (review counts) bias the random walk.

    Args:
        g: Directed review graph produced by `build_review_graph`.
        damping: PageRank damping factor; default 0.85 matches the plan.

    Returns:
        Mapping from login to PageRank score. Empty dict if the graph has
        no nodes — callers must handle an empty cohort.

    Raises:
        ValueError: If `damping` is outside (0, 1).
    """
    if not 0.0 < damping < 1.0:
        raise ValueError(f"damping must be in (0, 1), got {damping}")
    if g.number_of_nodes() == 0:
        return {}
    return nx.pagerank(g, alpha=damping, weight="weight")
