"""Private data-loading helpers for the Blast Radius metric.

Isolated from ``blast.py`` so the metric module stays focused on formula
assembly and exemplar construction. Everything here is SQL plumbing plus the
small dataclasses the loaders return.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from impact.config import Window


class BlastDataError(Exception):
    """Raised when blast-radius data cannot be read from the cache."""


@dataclass(frozen=True)
class PullRequestRow:
    """Minimum PR fields Blast Radius needs from the cache."""

    number: int
    author: str
    title: str
    merged_at: datetime
    additions: int
    deletions: int

    @property
    def loc(self) -> int:
        return self.additions + self.deletions


def load_prs_by_author(
    conn: sqlite3.Connection, window: Window
) -> dict[str, list[PullRequestRow]]:
    """Read merged PRs inside ``window`` grouped by author login.

    Args:
        conn: Open SQLite connection to the impact cache.
        window: Impact window bounding ``merged_at``.

    Returns:
        ``{author_login: [PullRequestRow, ...]}``. Missing authors default to [].

    Raises:
        BlastDataError: If the SQL read fails.
    """
    query = """
        SELECT number, author_login, title, merged_at, additions, deletions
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
        raise BlastDataError(f"Failed to load PRs: {exc}") from exc

    out: dict[str, list[PullRequestRow]] = defaultdict(list)
    for row in rows:
        out[row["author_login"]].append(
            PullRequestRow(
                number=int(row["number"]),
                author=row["author_login"],
                title=row["title"] or "",
                merged_at=datetime.fromisoformat(row["merged_at"]),
                additions=int(row["additions"] or 0),
                deletions=int(row["deletions"] or 0),
            )
        )
    return out


def load_files_by_pr(
    conn: sqlite3.Connection, window: Window
) -> dict[int, list[tuple[str, int, int]]]:
    """Return ``{pr_number: [(path, additions, deletions), ...]}`` for in-window PRs.

    Raises:
        BlastDataError: If the SQL read fails.
    """
    query = """
        SELECT pf.pr_number AS pr_number,
               pf.path AS path,
               pf.additions AS additions,
               pf.deletions AS deletions
        FROM pr_files pf
        JOIN pull_requests pr ON pr.number = pf.pr_number
        WHERE pr.merged_at IS NOT NULL
          AND pr.merged_at >= ?
          AND pr.merged_at <= ?
    """
    try:
        rows = conn.execute(
            query, (window.start.isoformat(), window.end.isoformat())
        ).fetchall()
    except sqlite3.Error as exc:
        raise BlastDataError(f"Failed to load PR files: {exc}") from exc

    out: dict[int, list[tuple[str, int, int]]] = defaultdict(list)
    for row in rows:
        out[int(row["pr_number"])].append(
            (row["path"], int(row["additions"] or 0), int(row["deletions"] or 0))
        )
    return out


def load_reverted_pr_numbers(conn: sqlite3.Connection) -> set[int]:
    """Return the set of PR numbers that appear as ``reverted_pr_number``.

    Raises:
        BlastDataError: If the SQL read fails.
    """
    try:
        rows = conn.execute(
            "SELECT DISTINCT reverted_pr_number FROM reverts"
        ).fetchall()
    except sqlite3.Error as exc:
        raise BlastDataError(f"Failed to load reverts: {exc}") from exc
    return {int(row["reverted_pr_number"]) for row in rows}
