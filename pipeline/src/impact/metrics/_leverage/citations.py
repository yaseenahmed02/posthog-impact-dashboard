"""Citations signal: other-authored PR bodies referencing an engineer's PRs via `#N`."""

from __future__ import annotations

import sqlite3

from impact.config import Window
from impact.metrics._leverage.types import (
    CITATION_PATTERN,
    EngineerSignals,
    MetricComputationError,
)


def apply_citations(
    conn: sqlite3.Connection,
    window: Window,
    signals: dict[str, EngineerSignals],
) -> None:
    """Populate `signals[*].citations` with distinct cross-author citing-PR counts."""
    engineer_prs = _load_engineer_prs(conn, window, set(signals.keys()))
    if not engineer_prs:
        return
    all_prs = _load_pr_bodies(conn, window)
    for login, count in _count_citations(engineer_prs, all_prs).items():
        signals[login].citations = count


def _load_engineer_prs(
    conn: sqlite3.Connection,
    window: Window,
    engineers: set[str],
) -> dict[int, str]:
    """Return `{pr_number: engineer_login}` for engineer PRs merged in the window."""
    query = """
        SELECT number, author_login
        FROM pull_requests
        WHERE merged_at IS NOT NULL
          AND merged_at >= ?
          AND merged_at <= ?
    """
    try:
        rows = conn.execute(
            query, (window.start.isoformat(), window.end.isoformat())
        ).fetchall()
    except sqlite3.Error as exc:
        raise MetricComputationError(f"Failed to load engineer PRs: {exc}") from exc

    return {
        int(r["number"]): r["author_login"]
        for r in rows
        if r["author_login"] in engineers
    }


def _load_pr_bodies(
    conn: sqlite3.Connection, window: Window
) -> list[tuple[int, str, str]]:
    """Return `[(pr_number, author_login, body), ...]` for all PRs merged in window."""
    query = """
        SELECT number, author_login, COALESCE(body, '') AS body
        FROM pull_requests
        WHERE merged_at IS NOT NULL
          AND merged_at >= ?
          AND merged_at <= ?
    """
    try:
        rows = conn.execute(
            query, (window.start.isoformat(), window.end.isoformat())
        ).fetchall()
    except sqlite3.Error as exc:
        raise MetricComputationError(f"Failed to load PR bodies: {exc}") from exc
    return [(int(r["number"]), r["author_login"], r["body"]) for r in rows]


def _count_citations(
    engineer_prs: dict[int, str],
    all_prs: list[tuple[int, str, str]],
) -> dict[str, int]:
    """For each engineer, count distinct other-authored PRs that cite any of their PRs.

    A citation is any `#NNNN` substring in the citing PR's body that maps to an
    engineer's merged PR in the window. Self-citations (same author) are dropped.
    """
    citing_sets: dict[str, set[int]] = {}
    for citing_number, citing_author, body in all_prs:
        if not body:
            continue
        for ref in _extract_pr_numbers(body):
            owner = engineer_prs.get(ref)
            if owner is None or owner == citing_author:
                continue
            citing_sets.setdefault(owner, set()).add(citing_number)
    return {login: len(prs) for login, prs in citing_sets.items()}


def _extract_pr_numbers(body: str) -> set[int]:
    """Extract all `#NNNN` PR references from free-form body text."""
    return {int(match) for match in CITATION_PATTERN.findall(body)}
