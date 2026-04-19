"""Tests for `impact.engineers.identify`.

Covers:
  - Org-members-only cohort construction.
  - Activity heuristic inclusion (>=5 PRs in window + 3 distinct prior months).
  - Activity heuristic exclusion (no prior history).
  - Bot filter against BOT_LOGIN_REGEX (dependabot[bot], github-actions[bot], posthog-bot).
  - Bot regex edge case: 'hamutahl-bot' is NOT excluded (doesn't match any explicit pattern).
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from impact.config import Window
from impact.engineers.identify import (
    HEURISTIC_MIN_DISTINCT_MONTHS,
    HEURISTIC_MIN_PRS_IN_WINDOW,
    identification_report,
    identify_cohort,
    is_bot_login,
)

# 90-day window ending 2026-04-19 (the configured "today" in this session).
WINDOW_END = datetime(2026, 4, 19, tzinfo=UTC)
WINDOW_START = datetime(2026, 1, 19, tzinfo=UTC)
WINDOW = Window(start=WINDOW_START, end=WINDOW_END)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _insert_org_member(conn: sqlite3.Connection, login: str) -> None:
    conn.execute(
        "INSERT INTO org_members(login, fetched_at) VALUES (?, ?)",
        (login, _iso(WINDOW_END)),
    )


def _insert_merged_pr(
    conn: sqlite3.Connection, *, number: int, author: str, merged_at: datetime
) -> None:
    conn.execute(
        """
        INSERT INTO pull_requests(
            number, author_login, title, body, created_at, merged_at,
            additions, deletions, changed_files, is_merged, labels_json, fetched_at
        ) VALUES (?, ?, 'PR', '', ?, ?, 10, 5, 1, 1, '[]', ?)
        """,
        (number, author, _iso(merged_at), _iso(merged_at), _iso(WINDOW_END)),
    )


def _populate_window_prs(
    conn: sqlite3.Connection, login: str, count: int, start_number: int = 1000
) -> None:
    """Spread `count` merged PRs evenly across the impact window."""
    for i in range(count):
        day_offset = (90 * (i + 1)) // (count + 1)
        merged_at = WINDOW_START.replace(hour=12) + timedelta(days=day_offset)
        _insert_merged_pr(
            conn, number=start_number + i, author=login, merged_at=merged_at
        )


def _populate_history_months(
    conn: sqlite3.Connection,
    login: str,
    months: int,
    start_number: int = 2000,
) -> None:
    """Insert one PR per month for `months` distinct months before WINDOW_START."""
    for i in range(months):
        merged_at = WINDOW_START - timedelta(days=30 * (i + 1) + 5)
        _insert_merged_pr(
            conn, number=start_number + i, author=login, merged_at=merged_at
        )


# -------- bot regex tests (pure-function, no DB needed) -----------------------


def test_is_bot_login_excludes_bracket_bot_suffix():
    assert is_bot_login("dependabot[bot]") is True
    assert is_bot_login("github-actions[bot]") is True
    assert is_bot_login("renovate[bot]") is True


def test_is_bot_login_excludes_known_automation_logins():
    assert is_bot_login("posthog-bot") is True
    assert is_bot_login("dependabot") is True
    assert is_bot_login("github-actions") is True
    assert is_bot_login("renovate") is True
    assert is_bot_login("snyk-bot") is True


def test_is_bot_login_does_not_exclude_unlisted_dash_bot_suffix():
    # 'hamutahl-bot' ends in '-bot' but lacks bracketed '[bot]' suffix and doesn't
    # match any explicit start-anchored alternate. Must not be filtered.
    assert is_bot_login("hamutahl-bot") is False


def test_is_bot_login_does_not_exclude_real_users():
    assert is_bot_login("alice") is False
    assert is_bot_login("some-engineer") is False
    assert is_bot_login("posthog-user") is False  # doesn't match ^posthog-bot


# -------- cohort composition tests --------------------------------------------


def test_identify_cohort_returns_org_members_only_when_no_activity(cache_conn):
    _insert_org_member(cache_conn, "alice")
    _insert_org_member(cache_conn, "bob")

    cohort = identify_cohort(cache_conn, WINDOW)

    logins = [e.login for e in cohort]
    assert logins == ["alice", "bob"]
    assert all(e.source == "org_member" for e in cohort)
    assert cohort[0].avatar_url == "https://github.com/alice.png"
    assert cohort[0].profile_url == "https://github.com/alice"


def test_identify_cohort_adds_engineer_meeting_activity_heuristic(cache_conn):
    # 'carol' is not in org_members. Should qualify via heuristic:
    # 5 merged PRs in window AND 3 distinct months in the preceding 12 months.
    _populate_window_prs(cache_conn, "carol", count=HEURISTIC_MIN_PRS_IN_WINDOW)
    _populate_history_months(
        cache_conn, "carol", months=HEURISTIC_MIN_DISTINCT_MONTHS
    )

    cohort = identify_cohort(cache_conn, WINDOW)

    logins_and_sources = [(e.login, e.source) for e in cohort]
    assert ("carol", "activity_heuristic") in logins_and_sources


def test_identify_cohort_excludes_drive_by_with_no_history(cache_conn):
    # 'drive_by' ships 5 PRs in window but has NO history -> excluded.
    _populate_window_prs(cache_conn, "drive_by", count=HEURISTIC_MIN_PRS_IN_WINDOW)

    cohort = identify_cohort(cache_conn, WINDOW)

    assert "drive_by" not in {e.login for e in cohort}


def test_identify_cohort_excludes_sparse_window_activity(cache_conn):
    # 'sparse' has strong history but only 3 PRs in window -> fails the min threshold.
    _populate_window_prs(cache_conn, "sparse", count=HEURISTIC_MIN_PRS_IN_WINDOW - 2)
    _populate_history_months(cache_conn, "sparse", months=6)

    cohort = identify_cohort(cache_conn, WINDOW)

    assert "sparse" not in {e.login for e in cohort}


def test_identify_cohort_filters_bots_even_when_in_org_members(cache_conn):
    _insert_org_member(cache_conn, "dependabot[bot]")
    _insert_org_member(cache_conn, "github-actions[bot]")
    _insert_org_member(cache_conn, "posthog-bot")
    _insert_org_member(cache_conn, "alice")

    cohort = identify_cohort(cache_conn, WINDOW)

    logins = {e.login for e in cohort}
    assert "alice" in logins
    assert "dependabot[bot]" not in logins
    assert "github-actions[bot]" not in logins
    assert "posthog-bot" not in logins


def test_identify_cohort_prefers_org_member_source_when_both_paths_qualify(cache_conn):
    # 'multi' is an org member AND meets the heuristic. Source should be 'org_member'.
    _insert_org_member(cache_conn, "multi")
    _populate_window_prs(cache_conn, "multi", count=HEURISTIC_MIN_PRS_IN_WINDOW)
    _populate_history_months(
        cache_conn, "multi", months=HEURISTIC_MIN_DISTINCT_MONTHS
    )

    cohort = identify_cohort(cache_conn, WINDOW)

    [identity] = [e for e in cohort if e.login == "multi"]
    assert identity.source == "org_member"


def test_identify_cohort_is_deterministic_sorted(cache_conn):
    _insert_org_member(cache_conn, "zara")
    _insert_org_member(cache_conn, "alice")
    _insert_org_member(cache_conn, "mary")

    cohort = identify_cohort(cache_conn, WINDOW)

    logins = [e.login for e in cohort]
    assert logins == sorted(logins)


# -------- identification_report tests -----------------------------------------


def test_identification_report_counts_paths_and_bots(cache_conn):
    _insert_org_member(cache_conn, "alice")
    _insert_org_member(cache_conn, "bob")
    _insert_org_member(cache_conn, "dependabot[bot]")

    # heuristic-added engineer
    _populate_window_prs(cache_conn, "carol", count=HEURISTIC_MIN_PRS_IN_WINDOW)
    _populate_history_months(
        cache_conn, "carol", months=HEURISTIC_MIN_DISTINCT_MONTHS
    )

    # bot that would otherwise pass the heuristic
    _populate_window_prs(
        cache_conn, "renovate", count=HEURISTIC_MIN_PRS_IN_WINDOW, start_number=5000
    )
    _populate_history_months(
        cache_conn,
        "renovate",
        months=HEURISTIC_MIN_DISTINCT_MONTHS,
        start_number=6000,
    )

    report = identification_report(cache_conn, WINDOW)

    assert report["org_member_count"] == 2  # alice, bob (dependabot filtered out)
    assert report["heuristic_added_count"] == 1  # carol (renovate filtered out)
    assert "dependabot[bot]" in report["bots_excluded"]
    assert "renovate" in report["bots_excluded"]
    # top-10 should not contain any bot
    top_logins = [login for login, _ in report["top_10_by_pr_count"]]
    assert "renovate" not in top_logins
    assert "dependabot[bot]" not in top_logins


def test_identification_report_top_10_orders_by_pr_count(cache_conn):
    _insert_org_member(cache_conn, "high")
    _insert_org_member(cache_conn, "low")
    _populate_window_prs(cache_conn, "high", count=10, start_number=100)
    _populate_window_prs(cache_conn, "low", count=1, start_number=200)

    report = identification_report(cache_conn, WINDOW)

    top = report["top_10_by_pr_count"]
    assert top[0] == ("high", 10)
    assert ("low", 1) in top
