"""Tests for `impact.metrics.gravity`.

Covers the three properties from the brief:
  - Steady-eddie (uniform weekly) outranks burst-contributor on continuity.
  - Engineer closing others' aging issues outranks one who doesn't.
  - Engagement weeks drive the confidence field (>=6 of ~13 -> HIGH; <6 -> LIMITED).
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from impact.config import Window
from impact.metrics.contract import Confidence
from impact.metrics.gravity import compute

WINDOW_END = datetime(2026, 4, 19, tzinfo=UTC)
WINDOW_START = datetime(2026, 1, 19, tzinfo=UTC)
WINDOW = Window(start=WINDOW_START, end=WINDOW_END)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _insert_pr(
    conn: sqlite3.Connection,
    *,
    number: int,
    author: str,
    merged_at: datetime,
    title: str = "PR",
    additions: int = 10,
    deletions: int = 5,
    created_at: datetime | None = None,
) -> None:
    created = created_at or merged_at
    conn.execute(
        """
        INSERT INTO pull_requests(
            number, author_login, title, body, created_at, merged_at,
            additions, deletions, changed_files, is_merged, labels_json, fetched_at
        ) VALUES (?, ?, ?, '', ?, ?, ?, ?, 1, 1, '[]', ?)
        """,
        (
            number,
            author,
            title,
            _iso(created),
            _iso(merged_at),
            additions,
            deletions,
            _iso(WINDOW_END),
        ),
    )


def _insert_pr_file(
    conn: sqlite3.Connection, *, pr_number: int, path: str, loc: int = 30
) -> None:
    conn.execute(
        """
        INSERT INTO pr_files(pr_number, path, additions, deletions, change_type)
        VALUES (?, ?, ?, 0, 'modified')
        """,
        (pr_number, path, loc),
    )


def _insert_issue(
    conn: sqlite3.Connection,
    *,
    number: int,
    author: str,
    created_at: datetime,
) -> None:
    conn.execute(
        """
        INSERT INTO issues(
            number, author_login, title, body, created_at, closed_at,
            state, reactions_total, comments_count, labels_json, fetched_at
        ) VALUES (?, ?, 'Bug', '', ?, NULL, 'CLOSED', 0, 0, '[]', ?)
        """,
        (number, author, _iso(created_at), _iso(WINDOW_END)),
    )


def _link_pr_closes_issue(
    conn: sqlite3.Connection, pr_number: int, issue_number: int
) -> None:
    conn.execute(
        "INSERT INTO pr_closes_issue(pr_number, issue_number) VALUES (?, ?)",
        (pr_number, issue_number),
    )


def _result_by_login(bundle, login: str):
    for r in bundle.results:
        if r.login == login:
            return r
    raise AssertionError(f"No result for {login}")


# ----- continuity -------------------------------------------------------------


def test_steady_eddie_outranks_burst_on_continuity_inverse(cache_conn):
    # 'steady' ships 1 PR/week for 8 weeks. 'burst' ships 8 PRs in one week.
    for week in range(8):
        merged_at = WINDOW_START + timedelta(days=7 * week + 3)
        _insert_pr(
            cache_conn, number=1000 + week, author="steady", merged_at=merged_at
        )

    burst_week_start = WINDOW_START + timedelta(days=30)
    for i in range(8):
        merged_at = burst_week_start + timedelta(days=i, hours=3)
        _insert_pr(cache_conn, number=2000 + i, author="burst", merged_at=merged_at)

    bundle = compute(cache_conn, WINDOW, ["steady", "burst"])
    steady = _result_by_login(bundle, "steady")
    burst = _result_by_login(bundle, "burst")

    assert steady.signals["continuity_inverse"] > burst.signals["continuity_inverse"]
    # z-scored continuity drives raw_score (with the 0.30 weight).
    # Since cross_author and return_to_area are equal (0), steady should outrank burst.
    assert steady.raw_score > burst.raw_score


# ----- cross-author issue closure ---------------------------------------------


def test_cross_author_issue_closure_rewards_picking_up_others_issues(cache_conn):
    # 'helper' closes two issues authored by 'reporter', each opened > 7 days prior.
    # 'solo' closes only their own issue.
    for i in range(3):
        merged = WINDOW_START + timedelta(days=20 + i * 5)
        _insert_pr(cache_conn, number=100 + i, author="helper", merged_at=merged)
        _insert_pr(cache_conn, number=200 + i, author="solo", merged_at=merged)

    # Two cross-author issues, each old enough.
    for i in range(2):
        issue_created = WINDOW_START + timedelta(days=i)  # >=15 days before the PR
        _insert_issue(
            cache_conn, number=900 + i, author="reporter", created_at=issue_created
        )
        _link_pr_closes_issue(cache_conn, pr_number=100 + i, issue_number=900 + i)

    # 'solo' closes their own issue -> should NOT count.
    _insert_issue(
        cache_conn,
        number=910,
        author="solo",
        created_at=WINDOW_START + timedelta(days=1),
    )
    _link_pr_closes_issue(cache_conn, pr_number=200, issue_number=910)

    bundle = compute(cache_conn, WINDOW, ["helper", "solo"])
    helper = _result_by_login(bundle, "helper")
    solo = _result_by_login(bundle, "solo")

    assert helper.signals["cross_author_issue_closure"] == 2
    assert solo.signals["cross_author_issue_closure"] == 0
    assert helper.raw_score > solo.raw_score


def test_cross_author_closure_ignores_issues_under_seven_days_old(cache_conn):
    # Issue opened 3 days before PR merges -> excluded by the >7-day age filter.
    pr_merged = WINDOW_START + timedelta(days=20)
    _insert_pr(cache_conn, number=500, author="dev", merged_at=pr_merged)
    _insert_issue(
        cache_conn,
        number=600,
        author="reporter",
        created_at=pr_merged - timedelta(days=3),
    )
    _link_pr_closes_issue(cache_conn, pr_number=500, issue_number=600)

    bundle = compute(cache_conn, WINDOW, ["dev"])
    result = _result_by_login(bundle, "dev")

    assert result.signals["cross_author_issue_closure"] == 0


# ----- engagement weeks + confidence -----------------------------------------


def test_engagement_weeks_ten_sets_confidence_high(cache_conn):
    # One PR per week for 10 distinct ISO weeks.
    base = datetime(2026, 1, 26, tzinfo=UTC)  # a Monday
    for week in range(10):
        merged = base + timedelta(days=7 * week + 2)
        _insert_pr(cache_conn, number=1000 + week, author="active", merged_at=merged)

    bundle = compute(cache_conn, WINDOW, ["active"])
    result = _result_by_login(bundle, "active")

    assert result.signals["engagement_weeks"] >= 6
    assert result.confidence == Confidence.HIGH


def test_engagement_weeks_three_sets_confidence_limited(cache_conn):
    base = datetime(2026, 1, 26, tzinfo=UTC)
    for week in range(3):
        merged = base + timedelta(days=7 * week + 2)
        _insert_pr(cache_conn, number=2000 + week, author="quiet", merged_at=merged)

    bundle = compute(cache_conn, WINDOW, ["quiet"])
    result = _result_by_login(bundle, "quiet")

    assert result.signals["engagement_weeks"] < 6
    assert result.confidence == Confidence.LIMITED


def test_engagement_counts_reviews_not_only_authorship(cache_conn):
    # 'reviewer' never authors a PR, but reviews PRs across 3 distinct ISO weeks.
    base = datetime(2026, 1, 26, tzinfo=UTC)
    for week in range(3):
        pr_merged = base + timedelta(days=7 * week + 4)
        _insert_pr(
            cache_conn, number=3000 + week, author="author", merged_at=pr_merged
        )
        submitted_at = base + timedelta(days=7 * week + 3)
        cache_conn.execute(
            """
            INSERT INTO reviews(pr_number, reviewer_login, state, submitted_at, body)
            VALUES (?, ?, 'APPROVED', ?, '')
            """,
            (3000 + week, "reviewer", _iso(submitted_at)),
        )

    bundle = compute(cache_conn, WINDOW, ["reviewer"])
    result = _result_by_login(bundle, "reviewer")

    assert result.signals["engagement_weeks"] == 3


# ----- exemplars & directory signal ------------------------------------------


def test_top_subsystem_exemplar_identifies_most_edited_directory(cache_conn):
    # dev touches 'frontend' heavily and 'backend' lightly.
    for i in range(3):
        merged = WINDOW_START + timedelta(days=10 + i * 5)
        _insert_pr(cache_conn, number=700 + i, author="dev", merged_at=merged)
        _insert_pr_file(
            cache_conn, pr_number=700 + i, path=f"frontend/src/f{i}.ts", loc=100
        )
    _insert_pr_file(cache_conn, pr_number=700, path="backend/api.py", loc=5)

    bundle = compute(cache_conn, WINDOW, ["dev"])
    result = _result_by_login(bundle, "dev")

    subsystem = next(e for e in result.exemplars if e.kind == "consistent_area")
    assert subsystem.label == "frontend"
    assert subsystem.numbers["prs_in_dir"] == 3
    assert subsystem.numbers["loc_in_dir"] == 300


def test_return_to_area_inverse_zero_when_fewer_than_two_prs_in_top_dir(cache_conn):
    merged = WINDOW_START + timedelta(days=10)
    _insert_pr(cache_conn, number=800, author="onepr", merged_at=merged)
    _insert_pr_file(cache_conn, pr_number=800, path="frontend/x.ts", loc=50)

    bundle = compute(cache_conn, WINDOW, ["onepr"])
    result = _result_by_login(bundle, "onepr")

    assert result.signals["return_to_area_inverse"] == 0


def test_picked_up_issue_exemplars_capped_at_two(cache_conn):
    for i in range(4):
        merged = WINDOW_START + timedelta(days=20 + i * 5)
        _insert_pr(cache_conn, number=400 + i, author="helper", merged_at=merged)
        _insert_issue(
            cache_conn,
            number=500 + i,
            author="reporter",
            created_at=WINDOW_START - timedelta(days=1),
        )
        _link_pr_closes_issue(cache_conn, pr_number=400 + i, issue_number=500 + i)

    bundle = compute(cache_conn, WINDOW, ["helper"])
    result = _result_by_login(bundle, "helper")

    issue_exemplars = [e for e in result.exemplars if e.kind == "picked_up_issue"]
    assert len(issue_exemplars) == 2


# ----- zero-input guards ------------------------------------------------------


def test_engineer_with_no_activity_produces_zero_signals(cache_conn):
    bundle = compute(cache_conn, WINDOW, ["ghost"])
    result = _result_by_login(bundle, "ghost")

    assert result.signals["merged_prs"] == 0
    assert result.signals["engagement_weeks"] == 0
    assert result.signals["continuity_inverse"] == 0
    assert result.signals["return_to_area_inverse"] == 0
    assert result.confidence == Confidence.LIMITED


def test_bundle_metadata_shape(cache_conn):
    bundle = compute(cache_conn, WINDOW, ["alice"])
    assert bundle.metric_name == "gravity"
    assert bundle.formula_string.startswith("gravity_raw = ")
    assert "z(continuity_inverse)" in bundle.formula_string
    assert len(bundle.results) == 1
