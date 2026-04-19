"""Undirected weighted co-change graph shared with Blast Radius.

A node is a file path on `main`. An edge between files A and B carries a weight
equal to the number of commits (in the co-change window) that touched both
files. PageRank on this graph answers: "which files move with the rest of the
codebase when the codebase moves?" — a structural centrality that is robust to
rename churn and doesn't require static analysis of imports.

Formatting-sweep and license-header commits can touch thousands of files and
would inflate every edge they participate in by O(n^2). We cap each commit's
co-change contribution with `MAX_FILES_PER_COMMIT` and ignore commits wider
than the cap entirely for edge-building purposes.

Only module-level side effect: a single SQL read in `build_co_change_graph`.
`compute_centrality` is pure.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from itertools import combinations

import networkx as nx

from impact.config import Window

MAX_FILES_PER_COMMIT = 50


class CoChangeGraphError(Exception):
    """Raised when the co-change graph cannot be built from cache data."""


def build_co_change_graph(conn: sqlite3.Connection, window: Window) -> nx.Graph:
    """Build a weighted undirected co-change graph over ``window``.

    Reads ``commits`` and ``commit_files`` restricted to commits with
    ``committed_at`` inside ``window``. For each commit, every pair of distinct
    files touched contributes 1 to the edge between them. Commits touching more
    than ``MAX_FILES_PER_COMMIT`` files are excluded from edge construction to
    avoid formatting-sweep inflation (their files still appear as nodes).

    Args:
        conn: Open SQLite connection to the impact cache.
        window: Time range bounding ``committed_at`` on ``commits``.

    Returns:
        A ``networkx.Graph`` whose nodes are file paths and whose edges carry
        an integer ``weight`` attribute. Empty if no qualifying commits exist.

    Raises:
        CoChangeGraphError: If the underlying SQL query fails.
    """
    commit_files = _fetch_commit_files(conn, window)
    edge_weights = _accumulate_edge_weights(commit_files)

    graph: nx.Graph = nx.Graph()
    for files in commit_files.values():
        graph.add_nodes_from(files)
    for (left, right), weight in edge_weights.items():
        graph.add_edge(left, right, weight=weight)
    return graph


def _fetch_commit_files(
    conn: sqlite3.Connection, window: Window
) -> dict[str, list[str]]:
    """Return ``{sha: [file_path, ...]}`` for commits inside ``window``."""
    query = """
        SELECT c.sha AS sha, cf.path AS path
        FROM commits c
        JOIN commit_files cf ON cf.sha = c.sha
        WHERE c.committed_at >= ?
          AND c.committed_at <= ?
    """
    try:
        rows = conn.execute(
            query, (window.start.isoformat(), window.end.isoformat())
        ).fetchall()
    except sqlite3.Error as exc:
        raise CoChangeGraphError(
            f"Failed to load co-change edges from cache: {exc}"
        ) from exc

    by_commit: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        sha = row["sha"]
        path = row["path"]
        if not sha or not path:
            continue
        by_commit[sha].append(path)
    return by_commit


def _accumulate_edge_weights(
    commit_files: dict[str, list[str]],
) -> dict[tuple[str, str], int]:
    """Sum co-change counts per unordered file pair across all commits.

    Commits touching more than ``MAX_FILES_PER_COMMIT`` distinct files are
    skipped — they are mechanical sweeps that don't reflect real co-change.
    """
    weights: dict[tuple[str, str], int] = defaultdict(int)
    for files in commit_files.values():
        unique_files = sorted(set(files))
        if len(unique_files) < 2 or len(unique_files) > MAX_FILES_PER_COMMIT:
            continue
        for left, right in combinations(unique_files, 2):
            weights[(left, right)] += 1
    return weights


def compute_centrality(g: nx.Graph, damping: float = 0.85) -> dict[str, float]:
    """Run weighted PageRank on the co-change graph and normalize to [0, 1].

    Normalization is by division by the maximum PageRank value so the most
    central file is 1.0 and callers can multiply centrality directly into
    scoring without additional scaling. Empty graphs return an empty dict.

    Args:
        g: Undirected co-change graph from ``build_co_change_graph``.
        damping: PageRank damping factor; default 0.85 matches other metrics.

    Returns:
        Mapping from file path to centrality in ``[0, 1]``. Empty dict when
        ``g`` has no nodes.

    Raises:
        ValueError: If ``damping`` is outside ``(0, 1)``.
    """
    if not 0.0 < damping < 1.0:
        raise ValueError(f"damping must be in (0, 1), got {damping}")
    if g.number_of_nodes() == 0:
        return {}
    raw = nx.pagerank(g, alpha=damping, weight="weight")
    peak = max(raw.values())
    if peak <= 0.0:
        return {path: 0.0 for path in raw}
    return {path: score / peak for path, score in raw.items()}
