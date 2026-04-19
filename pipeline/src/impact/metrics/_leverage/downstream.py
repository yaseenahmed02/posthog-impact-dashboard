"""Downstream-merges signal: files you changed, then others merged into within 30 days."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from impact.config import Window
from impact.metrics._leverage.parsing import parse_iso
from impact.metrics._leverage.types import (
    DOWNSTREAM_PER_FILE_CAP,
    DOWNSTREAM_WINDOW_DAYS,
    EngineerSignals,
    MetricComputationError,
)


def apply_downstream_merges(
    conn: sqlite3.Connection,
    window: Window,
    signals: dict[str, EngineerSignals],
) -> None:
    """Populate `signals[*].downstream_merges` with the capped per-file count."""
    touched = _load_engineer_files(conn, window, set(signals.keys()))
    if not touched:
        return
    for login, file_merge_dates in touched.items():
        signals[login].downstream_merges = _sum_downstream(conn, login, file_merge_dates)


def _sum_downstream(
    conn: sqlite3.Connection,
    login: str,
    file_merge_dates: dict[str, datetime],
) -> int:
    total = 0
    for path, source_merged_at in file_merge_dates.items():
        downstream = _count_downstream_merges(conn, login, path, source_merged_at)
        total += min(downstream, DOWNSTREAM_PER_FILE_CAP)
    return total


def _load_engineer_files(
    conn: sqlite3.Connection,
    window: Window,
    engineers: set[str],
) -> dict[str, dict[str, datetime]]:
    """Return `{login: {path: earliest_merged_at_of_login_on_that_file}}`.

    We use the earliest merge so the 30-day downstream window captures the
    longest possible tail of follow-up work on that file.
    """
    query = """
        SELECT pr.author_login AS author,
               pf.path AS path,
               pr.merged_at AS merged_at
        FROM pull_requests pr
        JOIN pr_files pf ON pf.pr_number = pr.number
        WHERE pr.merged_at IS NOT NULL
          AND pr.merged_at >= ?
          AND pr.merged_at <= ?
    """
    try:
        rows = conn.execute(
            query, (window.start.isoformat(), window.end.isoformat())
        ).fetchall()
    except sqlite3.Error as exc:
        raise MetricComputationError(
            f"Failed to load engineer-file touches: {exc}"
        ) from exc

    touched: dict[str, dict[str, datetime]] = {}
    for row in rows:
        author = row["author"]
        if author not in engineers:
            continue
        path = row["path"]
        merged_at = parse_iso(row["merged_at"])
        per_file = touched.setdefault(author, {})
        if path not in per_file or merged_at < per_file[path]:
            per_file[path] = merged_at
    return touched


def _count_downstream_merges(
    conn: sqlite3.Connection,
    engineer_login: str,
    path: str,
    source_merged_at: datetime,
) -> int:
    """Count distinct other-author PRs merged within 30 days touching `path`."""
    window_end = source_merged_at + timedelta(days=DOWNSTREAM_WINDOW_DAYS)
    query = """
        SELECT COUNT(DISTINCT pr.number) AS downstream
        FROM pull_requests pr
        JOIN pr_files pf ON pf.pr_number = pr.number
        WHERE pf.path = ?
          AND pr.author_login != ?
          AND pr.merged_at IS NOT NULL
          AND pr.merged_at > ?
          AND pr.merged_at <= ?
    """
    try:
        row = conn.execute(
            query,
            (path, engineer_login, source_merged_at.isoformat(), window_end.isoformat()),
        ).fetchone()
    except sqlite3.Error as exc:
        raise MetricComputationError(
            f"Failed to count downstream merges for {engineer_login}: {exc}"
        ) from exc
    return int(row["downstream"] or 0)
