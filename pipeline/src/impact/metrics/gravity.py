"""Gravity metric: temporal-pattern-of-engagement score.

Gravity asks "are you consistently present, or a drive-by?" — it's disjoint from
Blast Radius (which measures shipped surface area). Two engineers with identical
LOC and PR counts can have wildly different Gravity scores: the steady-eddie who
ships 1 PR/week for 13 weeks outscores the burst-contributor who ships 13 PRs in
one week, because Gravity rewards uniformity and repeat ownership.

Formula (from the plan):
    gravity_raw =
        0.30 * z(continuity_inverse)
      + 0.25 * z(return_to_area_inverse)
      + 0.25 * z(cross_author_issue_closure)
      + 0.20 * z(engagement_weeks)

Signals:
    - continuity_inverse:  1 / (1 + stddev(weekly_pr_counts)) over a ~13-week window.
    - return_to_area_inverse: 1 / (1 + median_gap_days_in_top_directory).
    - cross_author_issue_closure: merged PRs closing issues authored by someone else,
                                  where the issue was created > 7 days before the PR merged.
    - engagement_weeks: distinct ISO-calendar weeks in window with author/review activity.

Pure helpers (date parsing, statistics, z-scoring) live in `_gravity_signals.py`.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import UTC, datetime

from impact.config import REPO_FULL, Window
from impact.metrics._gravity_signals import (
    continuity_inverse,
    parse_iso,
    return_to_area_inverse,
    top_level_dir,
    z_scores,
)
from impact.metrics.contract import (
    EngineerMetricResult,
    Exemplar,
    MetricBundle,
    confidence_for_gravity,
)

WEEK_BIN_DAYS = 7
ISSUE_AGE_THRESHOLD_DAYS = 7
MAX_ISSUE_EXEMPLARS = 2

METRIC_NAME = "gravity"
FORMULA_STRING = (
    "gravity_raw = 0.30*z(continuity_inverse) + 0.25*z(return_to_area_inverse) "
    "+ 0.25*z(cross_author_issue_closure) + 0.20*z(engagement_weeks)"
)


def _weekly_pr_counts(
    conn: sqlite3.Connection, login: str, window: Window
) -> list[int]:
    """Bin merged PRs into 7-day buckets starting at window.start.

    Bins are fixed-length relative to window.start (not ISO calendar), so the
    continuity stddev is comparable across engineers regardless of which weekday
    window.start falls on. A 90-day window yields 13 bins: 12 full 7-day bins
    plus a final partial bin (days 84-89), matching the plan's "~13 weeks".
    """
    total_days = max(1, (window.end - window.start).days)
    num_bins = max(1, -(-total_days // WEEK_BIN_DAYS))  # ceil division
    counts = [0] * num_bins
    rows = conn.execute(
        """
        SELECT merged_at FROM pull_requests
        WHERE is_merged = 1 AND author_login = ?
          AND merged_at >= ? AND merged_at <= ?
        """,
        (login, window.start.isoformat(), window.end.isoformat()),
    ).fetchall()
    for row in rows:
        merged = parse_iso(row["merged_at"])
        bin_index = (merged - window.start).days // WEEK_BIN_DAYS
        if 0 <= bin_index < num_bins:
            counts[bin_index] += 1
    return counts


def _fetch_author_pr_rows(
    conn: sqlite3.Connection, login: str, window: Window
) -> list[sqlite3.Row]:
    """Merged PRs authored by login in window, ordered by merged_at ascending."""
    return conn.execute(
        """
        SELECT number, title, merged_at
        FROM pull_requests
        WHERE is_merged = 1 AND author_login = ?
          AND merged_at >= ? AND merged_at <= ?
        ORDER BY merged_at ASC
        """,
        (login, window.start.isoformat(), window.end.isoformat()),
    ).fetchall()


def _fetch_pr_file_loc(
    conn: sqlite3.Connection, pr_numbers: list[int]
) -> dict[int, list[tuple[str, int]]]:
    """Per-PR list of (path, loc_changed) where loc_changed = additions + deletions."""
    if not pr_numbers:
        return {}
    placeholders = ",".join("?" for _ in pr_numbers)
    rows = conn.execute(
        f"""
        SELECT pr_number, path, additions, deletions
        FROM pr_files
        WHERE pr_number IN ({placeholders})
        """,
        pr_numbers,
    ).fetchall()
    out: dict[int, list[tuple[str, int]]] = defaultdict(list)
    for row in rows:
        out[row["pr_number"]].append((row["path"], row["additions"] + row["deletions"]))
    return dict(out)


def _top_directory_by_loc(
    pr_files_by_pr: dict[int, list[tuple[str, int]]],
) -> tuple[str, dict[str, int]]:
    """Engineer's most-edited top-level directory (by summed LOC).

    Ties broken lexicographically. Returns ('', {}) if there are no file changes.
    """
    loc_by_dir: dict[str, int] = defaultdict(int)
    for files in pr_files_by_pr.values():
        for path, loc in files:
            loc_by_dir[top_level_dir(path)] += loc
    if not loc_by_dir:
        return "", {}
    top = max(loc_by_dir.items(), key=lambda kv: (kv[1], kv[0]))[0]
    return top, dict(loc_by_dir)


def _dir_touching_pr_rows(
    pr_rows: list[sqlite3.Row],
    pr_files_by_pr: dict[int, list[tuple[str, int]]],
    top_dir: str,
) -> list[sqlite3.Row]:
    """PR rows where at least one file lives under top_dir."""
    if not top_dir:
        return []
    return [
        row
        for row in pr_rows
        if any(
            top_level_dir(p) == top_dir for p, _ in pr_files_by_pr.get(row["number"], [])
        )
    ]


def _fetch_cross_author_closures(
    conn: sqlite3.Connection, login: str, window: Window
) -> list[sqlite3.Row]:
    """PRs merged by `login` closing issues opened by someone else > 7 days prior.

    The julianday(...) diff enforces the age threshold in SQL rather than pulling
    rows and filtering in Python.
    """
    return conn.execute(
        """
        SELECT pr.number AS pr_number, pr.title AS pr_title,
               pr.merged_at AS merged_at, i.number AS issue_number,
               i.author_login AS issue_author
        FROM pull_requests pr
        JOIN pr_closes_issue pci ON pci.pr_number = pr.number
        JOIN issues i ON i.number = pci.issue_number
        WHERE pr.is_merged = 1
          AND pr.author_login = ?
          AND pr.merged_at >= ? AND pr.merged_at <= ?
          AND i.author_login != pr.author_login
          AND (julianday(pr.merged_at) - julianday(i.created_at)) > ?
        ORDER BY pr.merged_at ASC
        """,
        (
            login,
            window.start.isoformat(),
            window.end.isoformat(),
            ISSUE_AGE_THRESHOLD_DAYS,
        ),
    ).fetchall()


def _fetch_engagement_weeks(
    conn: sqlite3.Connection, login: str, window: Window
) -> int:
    """Distinct ISO (year, week) tuples where login authored OR reviewed a PR that
    merged in window. Reviews are restricted to PRs whose merge is in window.
    """
    rows_authored = conn.execute(
        """
        SELECT merged_at FROM pull_requests
        WHERE is_merged = 1 AND author_login = ?
          AND merged_at >= ? AND merged_at <= ?
        """,
        (login, window.start.isoformat(), window.end.isoformat()),
    ).fetchall()
    rows_reviewed = conn.execute(
        """
        SELECT r.submitted_at FROM reviews r
        JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE r.reviewer_login = ?
          AND pr.is_merged = 1
          AND pr.merged_at >= ? AND pr.merged_at <= ?
          AND r.submitted_at >= ? AND r.submitted_at <= ?
        """,
        (
            login,
            window.start.isoformat(),
            window.end.isoformat(),
            window.start.isoformat(),
            window.end.isoformat(),
        ),
    ).fetchall()

    weeks: set[tuple[int, int]] = set()
    for row in rows_authored:
        iso = parse_iso(row["merged_at"]).isocalendar()
        weeks.add((iso.year, iso.week))
    for row in rows_reviewed:
        iso = parse_iso(row["submitted_at"]).isocalendar()
        weeks.add((iso.year, iso.week))
    return len(weeks)


def _weeks_active_in_dir(dir_touching_rows: list[sqlite3.Row]) -> int:
    """Distinct ISO weeks across the rows that touch the top directory."""
    weeks: set[tuple[int, int]] = set()
    for row in dir_touching_rows:
        iso = parse_iso(row["merged_at"]).isocalendar()
        weeks.add((iso.year, iso.week))
    return len(weeks)


def _build_subsystem_exemplar(
    top_dir: str, loc: int, prs: int, weeks_active: int
) -> Exemplar | None:
    """Build the 'consistent_area' exemplar for the engineer's dominant directory."""
    if not top_dir:
        return None
    return Exemplar(
        kind="consistent_area",
        label=top_dir,
        numbers={
            "loc_in_dir": loc,
            "prs_in_dir": prs,
            "weeks_active_in_dir": weeks_active,
        },
    )


def _build_issue_exemplars(closure_rows: list[sqlite3.Row]) -> list[Exemplar]:
    """Up to MAX_ISSUE_EXEMPLARS 'picked_up_issue' exemplars, one per closure row."""
    return [
        Exemplar(
            kind="picked_up_issue",
            label=row["pr_title"],
            url=f"https://github.com/{REPO_FULL}/pull/{row['pr_number']}",
            numbers={
                "pr_number": row["pr_number"],
                "issue_number": row["issue_number"],
            },
        )
        for row in closure_rows[:MAX_ISSUE_EXEMPLARS]
    ]


def _gather_signals(
    conn: sqlite3.Connection, login: str, window: Window
) -> dict:
    """Compute every per-engineer signal needed for raw_score and exemplars."""
    pr_rows = _fetch_author_pr_rows(conn, login, window)
    pr_files_by_pr = _fetch_pr_file_loc(conn, [r["number"] for r in pr_rows])
    top_dir, loc_by_dir = _top_directory_by_loc(pr_files_by_pr)
    dir_touching = _dir_touching_pr_rows(pr_rows, pr_files_by_pr, top_dir)
    touching_dts = [parse_iso(row["merged_at"]) for row in dir_touching]

    closures = _fetch_cross_author_closures(conn, login, window)
    weekly_counts = _weekly_pr_counts(conn, login, window)

    return {
        "pr_rows": pr_rows,
        "pr_files_by_pr": pr_files_by_pr,
        "top_dir": top_dir,
        "loc_by_dir": loc_by_dir,
        "dir_touching_rows": dir_touching,
        "weekly_counts": weekly_counts,
        "continuity_inverse": continuity_inverse(weekly_counts),
        "return_to_area_inverse": return_to_area_inverse(touching_dts),
        "cross_author_issue_closure": len(closures),
        "engagement_weeks": _fetch_engagement_weeks(conn, login, window),
        "closures": closures,
        "merged_prs": len(pr_rows),
    }


def _build_result(login: str, gathered: dict, raw_score: float) -> EngineerMetricResult:
    """Assemble the EngineerMetricResult from gathered signals + cohort-z-scored raw."""
    top_dir = gathered["top_dir"]
    exemplars: list[Exemplar] = []
    subsystem = _build_subsystem_exemplar(
        top_dir,
        gathered["loc_by_dir"].get(top_dir, 0),
        len(gathered["dir_touching_rows"]),
        _weeks_active_in_dir(gathered["dir_touching_rows"]),
    )
    if subsystem is not None:
        exemplars.append(subsystem)
    exemplars.extend(_build_issue_exemplars(gathered["closures"]))

    return EngineerMetricResult(
        login=login,
        raw_score=raw_score,
        signals={
            "continuity_inverse": round(gathered["continuity_inverse"], 6),
            "return_to_area_inverse": round(gathered["return_to_area_inverse"], 6),
            "cross_author_issue_closure": gathered["cross_author_issue_closure"],
            "engagement_weeks": gathered["engagement_weeks"],
            "merged_prs": gathered["merged_prs"],
        },
        exemplars=exemplars,
        confidence=confidence_for_gravity(gathered["engagement_weeks"]),
    )


def compute(
    conn: sqlite3.Connection,
    window: Window,
    engineers: list[str],
) -> MetricBundle:
    """Compute Gravity for every engineer in `engineers`.

    Per-engineer signals are gathered first; raw_score requires cohort-wide
    z-scoring, so composition happens after the signal pass. Confidence is driven
    by engagement_weeks per `contract.confidence_for_gravity`.

    Args:
        conn: Open SQLite connection to the cache DB.
        window: Impact window. Weekly bins are 7-day spans from window.start.
        engineers: GitHub logins to rank (output of `engineers.identify_cohort`).

    Returns:
        MetricBundle with metric_name='gravity', one EngineerMetricResult per login.
    """
    gathered_by_login = {
        login: _gather_signals(conn, login, window) for login in engineers
    }

    z_continuity = z_scores([gathered_by_login[e]["continuity_inverse"] for e in engineers])
    z_return = z_scores([gathered_by_login[e]["return_to_area_inverse"] for e in engineers])
    z_cross = z_scores(
        [float(gathered_by_login[e]["cross_author_issue_closure"]) for e in engineers]
    )
    z_engagement = z_scores(
        [float(gathered_by_login[e]["engagement_weeks"]) for e in engineers]
    )

    results: list[EngineerMetricResult] = []
    for i, login in enumerate(engineers):
        raw = (
            0.30 * z_continuity[i]
            + 0.25 * z_return[i]
            + 0.25 * z_cross[i]
            + 0.20 * z_engagement[i]
        )
        results.append(_build_result(login, gathered_by_login[login], raw))

    return MetricBundle(
        metric_name=METRIC_NAME,
        computed_at=datetime.now(UTC),
        results=results,
        formula_string=FORMULA_STRING,
    )
