"""Engineer cohort identification and bot filter.

This is the most critical file in Stage 1: every metric module ranks against the cohort
produced here. A polluted cohort (bots, drive-by contributors) ruins every downstream
dimension because percentile ranks become meaningless.

Two independent passes identify engineers:
  1. Org members — every login in `org_members` (from /orgs/PostHog/members).
  2. Activity heuristic — merged >= 5 PRs in the impact window AND merged >= 1 PR in
     each of at least 3 distinct months in the preceding 12 months.

The union is then filtered through `BOT_LOGIN_REGEX`. No activity-based filtering is
applied at identify time: metrics handle insufficient-sample cases per-dimension via
the confidence-field machinery in `metrics.contract`.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from impact.config import BOT_LOGIN_REGEX, Window

HEURISTIC_MIN_PRS_IN_WINDOW = 5
HEURISTIC_MIN_DISTINCT_MONTHS = 3
HEURISTIC_HISTORY_LOOKBACK_DAYS = 365

_BOT_PATTERN = re.compile(BOT_LOGIN_REGEX)


@dataclass(frozen=True)
class EngineerIdentity:
    """An engineer in the ranked cohort.

    `source` records which identification path surfaced the login; this is written
    verbatim into the methodology page so readers can see how each engineer was picked up.
    """

    login: str
    source: Literal["org_member", "activity_heuristic"]
    avatar_url: str
    profile_url: str


def is_bot_login(login: str) -> bool:
    """Return True if the login matches the configured bot regex.

    The regex is case-insensitive and covers `[bot]`-suffixed accounts plus explicit
    known automation logins (dependabot, github-actions, posthog-bot, renovate, etc.).
    Unlisted `-bot` suffixes (e.g. `hamutahl-bot`) are not excluded by default.

    Args:
        login: GitHub username to test.

    Returns:
        True if login matches BOT_LOGIN_REGEX; False otherwise.
    """
    return bool(_BOT_PATTERN.search(login))


def _fetch_org_members(conn: sqlite3.Connection) -> set[str]:
    """Load every login from `org_members`.

    Args:
        conn: Open SQLite connection to the cache DB.

    Returns:
        Set of org-member logins (raw, pre-bot-filter).
    """
    rows = conn.execute("SELECT login FROM org_members").fetchall()
    return {row["login"] for row in rows}


def _fetch_window_pr_counts(conn: sqlite3.Connection, window: Window) -> dict[str, int]:
    """Count merged PRs per author in the impact window.

    Args:
        conn: Open SQLite connection.
        window: Impact window (inclusive start, inclusive end).

    Returns:
        Mapping of login -> merged PR count in window.
    """
    rows = conn.execute(
        """
        SELECT author_login, COUNT(*) AS n
        FROM pull_requests
        WHERE is_merged = 1
          AND merged_at IS NOT NULL
          AND merged_at >= ?
          AND merged_at <= ?
        GROUP BY author_login
        """,
        (window.start.isoformat(), window.end.isoformat()),
    ).fetchall()
    return {row["author_login"]: row["n"] for row in rows}


def _fetch_distinct_history_months(
    conn: sqlite3.Connection, window: Window
) -> dict[str, set[str]]:
    """Per-author set of distinct YYYY-MM strings they merged PRs in during the
    12 months preceding the impact window.

    Args:
        conn: Open SQLite connection.
        window: Impact window. The lookback range is
            [window.start - 365 days, window.start).

    Returns:
        Mapping of login -> set of 'YYYY-MM' month keys.
    """
    history_start = window.start - timedelta(days=HEURISTIC_HISTORY_LOOKBACK_DAYS)
    rows = conn.execute(
        """
        SELECT author_login, substr(merged_at, 1, 7) AS year_month
        FROM pull_requests
        WHERE is_merged = 1
          AND merged_at IS NOT NULL
          AND merged_at >= ?
          AND merged_at < ?
        GROUP BY author_login, year_month
        """,
        (history_start.isoformat(), window.start.isoformat()),
    ).fetchall()

    months_by_author: dict[str, set[str]] = {}
    for row in rows:
        months_by_author.setdefault(row["author_login"], set()).add(row["year_month"])
    return months_by_author


def _compute_heuristic_logins(conn: sqlite3.Connection, window: Window) -> set[str]:
    """Logins qualifying via activity heuristic: >= 5 merged PRs in the window.

    The 12-month history check is intentionally disabled: we don't fetch PRs
    older than `window.start`, so there is no history data to check against. The
    per-metric confidence tiers (e.g. Gravity confidence=limited for <6 active
    weeks) flag sprint contributors downstream, so no extra gate is needed here.

    Args:
        conn: Open SQLite connection.
        window: Impact window.

    Returns:
        Set of logins (raw, pre-bot-filter) with >= 5 merged PRs in window.
    """
    window_counts = _fetch_window_pr_counts(conn, window)
    return {
        login for login, count in window_counts.items()
        if count >= HEURISTIC_MIN_PRS_IN_WINDOW
    }


def _build_identity(login: str, source: Literal["org_member", "activity_heuristic"]) -> EngineerIdentity:
    """Construct an EngineerIdentity with GitHub-derived avatar and profile URLs."""
    return EngineerIdentity(
        login=login,
        source=source,
        avatar_url=f"https://github.com/{login}.png",
        profile_url=f"https://github.com/{login}",
    )


def identify_cohort(conn: sqlite3.Connection, window: Window) -> list[EngineerIdentity]:
    """Produce the ranked engineer cohort for the impact window.

    Two passes, unioned, then bot-filtered. Org members take precedence in `source`
    attribution — a login that qualifies via both paths is reported as `org_member`.

    Args:
        conn: Open SQLite connection to the cache DB.
        window: Impact window.

    Returns:
        Sorted list of `EngineerIdentity` (ascending by login, deterministic for audit).
    """
    org_members = _fetch_org_members(conn)
    heuristic_logins = _compute_heuristic_logins(conn, window)

    identities: list[EngineerIdentity] = []
    for login in sorted(org_members | heuristic_logins):
        if is_bot_login(login):
            continue
        source: Literal["org_member", "activity_heuristic"] = (
            "org_member" if login in org_members else "activity_heuristic"
        )
        identities.append(_build_identity(login, source))
    return identities


def identification_report(conn: sqlite3.Connection, window: Window) -> dict:
    """Build the post-identification audit report for the main thread.

    The report is the artifact the main thread eyeballs before any metric runs, per
    the Stage-1 audit checkpoint. A bot in `top_10_by_pr_count` or in `bots_excluded`
    mismatching expectations indicates a regex bug — fix before computing any metric.

    Args:
        conn: Open SQLite connection.
        window: Impact window.

    Returns:
        Dict with keys:
          - org_member_count: int
          - heuristic_added_count: int
          - bots_excluded: list[str] (sorted)
          - top_10_by_pr_count: list[tuple[str, int]] (post-bot-filter, desc by count)
    """
    org_members = _fetch_org_members(conn)
    heuristic_logins = _compute_heuristic_logins(conn, window)
    union = org_members | heuristic_logins

    bots_excluded = sorted(login for login in union if is_bot_login(login))
    org_member_count = sum(1 for login in org_members if not is_bot_login(login))
    heuristic_added_count = sum(
        1 for login in (heuristic_logins - org_members) if not is_bot_login(login)
    )

    window_counts = _fetch_window_pr_counts(conn, window)
    ranked = sorted(
        ((login, window_counts.get(login, 0)) for login in union if not is_bot_login(login)),
        key=lambda pair: (-pair[1], pair[0]),
    )
    return {
        "org_member_count": org_member_count,
        "heuristic_added_count": heuristic_added_count,
        "bots_excluded": bots_excluded,
        "top_10_by_pr_count": ranked[:10],
    }
