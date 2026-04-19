"""Tests for fetch/revert_detector.py.

Covers each of the three detection rules plus both exclusion constraints
(self-amendment within 1 hour, > 30 days gap).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from impact.config import Window
from impact.fetch.revert_detector import detect_reverts

SCHEMA_MINIMAL = """
CREATE TABLE pull_requests (
    number INTEGER PRIMARY KEY,
    author_login TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT,
    created_at TEXT NOT NULL,
    merged_at TEXT,
    closed_at TEXT,
    additions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0,
    changed_files INTEGER NOT NULL DEFAULT 0,
    base_ref TEXT,
    head_ref TEXT,
    is_merged INTEGER NOT NULL DEFAULT 0,
    labels_json TEXT NOT NULL DEFAULT '[]',
    fetched_at TEXT NOT NULL
);

CREATE TABLE pr_timeline_events (
    pr_number INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    actor_login TEXT,
    occurred_at TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE reverts (
    revert_pr_number INTEGER NOT NULL,
    reverted_pr_number INTEGER NOT NULL,
    detected_via TEXT NOT NULL,
    PRIMARY KEY (revert_pr_number, reverted_pr_number)
);
"""


WINDOW_START = datetime(2026, 1, 19, tzinfo=UTC)
WINDOW_END = datetime(2026, 4, 19, tzinfo=UTC)
WINDOW = Window(start=WINDOW_START, end=WINDOW_END)


@pytest.fixture()
def conn() -> sqlite3.Connection:
    """Fresh in-memory DB with just the tables the detector uses."""
    c = sqlite3.connect(":memory:", isolation_level=None)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA_MINIMAL)
    yield c
    c.close()


def _insert_pr(
    conn: sqlite3.Connection,
    number: int,
    author: str,
    title: str,
    merged_at: datetime,
    body: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO pull_requests (
            number, author_login, title, body, created_at, merged_at, is_merged, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (
            number,
            author,
            title,
            body,
            (merged_at - timedelta(days=1)).isoformat(),
            merged_at.isoformat(),
            datetime.now(UTC).isoformat(),
        ),
    )


def _reverts(conn: sqlite3.Connection) -> list[tuple[int, int, str]]:
    rows = conn.execute(
        "SELECT revert_pr_number, reverted_pr_number, detected_via FROM reverts"
    ).fetchall()
    return [(int(r[0]), int(r[1]), r[2]) for r in rows]


def test_detect_reverts_title_match_detects_revert_with_double_quotes(conn: sqlite3.Connection) -> None:
    original_merged = WINDOW_START + timedelta(days=10)
    revert_merged = original_merged + timedelta(days=2)
    _insert_pr(conn, 100, "alice", "Add feature X", original_merged)
    _insert_pr(conn, 101, "bob", 'Revert "Add feature X"', revert_merged)

    inserted = detect_reverts(conn, WINDOW)

    assert inserted == 1
    assert _reverts(conn) == [(101, 100, "title_match")]


def test_detect_reverts_title_match_handles_squash_suffix(conn: sqlite3.Connection) -> None:
    original_merged = WINDOW_START + timedelta(days=5)
    revert_merged = original_merged + timedelta(days=1)
    _insert_pr(conn, 200, "alice", "Refactor billing", original_merged)
    # Real-world squash-merge PR titles get a trailing "(#123)".
    _insert_pr(conn, 201, "bob", 'Revert "Refactor billing" (#201)', revert_merged)

    detect_reverts(conn, WINDOW)

    assert _reverts(conn) == [(201, 200, "title_match")]


def test_detect_reverts_body_reference_detects_when_body_mentions_pr_and_revert(
    conn: sqlite3.Connection,
) -> None:
    original_merged = WINDOW_START + timedelta(days=15)
    revert_merged = original_merged + timedelta(days=3)
    _insert_pr(conn, 300, "alice", "Introduce caching layer", original_merged)
    _insert_pr(
        conn,
        301,
        "bob",
        "Roll back caching",
        revert_merged,
        body="Reverts #300 because of regression in prod.",
    )

    detect_reverts(conn, WINDOW)

    # Body reference may match even when the title doesn't start with Revert "...".
    pairs = _reverts(conn)
    assert (301, 300, "body_reference") in pairs


def test_detect_reverts_body_reference_requires_revert_phrasing(
    conn: sqlite3.Connection,
) -> None:
    original_merged = WINDOW_START + timedelta(days=15)
    later_merged = original_merged + timedelta(days=3)
    _insert_pr(conn, 400, "alice", "Original feature", original_merged)
    # body mentions #400 but does NOT contain revert phrasing -> not a revert
    _insert_pr(conn, 401, "bob", "Follow up", later_merged, body="Builds on #400.")

    detect_reverts(conn, WINDOW)

    assert _reverts(conn) == []


def test_detect_reverts_timeline_cross_ref_detects_revert_semantic_event(
    conn: sqlite3.Connection,
) -> None:
    original_merged = WINDOW_START + timedelta(days=8)
    revert_merged = original_merged + timedelta(days=1)
    _insert_pr(conn, 500, "alice", "Add auth guard", original_merged)
    _insert_pr(conn, 501, "bob", "Reset auth middleware state", revert_merged)
    conn.execute(
        """
        INSERT INTO pr_timeline_events (pr_number, event_type, occurred_at, payload_json)
        VALUES (?, 'cross_referenced', ?, ?)
        """,
        (
            501,
            revert_merged.isoformat(),
            json.dumps({"referenced_pr_number": 500, "is_revert": True}),
        ),
    )

    detect_reverts(conn, WINDOW)

    pairs = _reverts(conn)
    assert (501, 500, "timeline_cross_ref") in pairs


def test_detect_reverts_self_amendment_within_one_hour_is_excluded(
    conn: sqlite3.Connection,
) -> None:
    original_merged = WINDOW_START + timedelta(days=20)
    revert_merged = original_merged + timedelta(minutes=15)
    _insert_pr(conn, 600, "alice", "Quick patch", original_merged)
    # Same author, < 1 hour later.
    _insert_pr(conn, 601, "alice", 'Revert "Quick patch"', revert_merged)

    detect_reverts(conn, WINDOW)

    assert _reverts(conn) == []


def test_detect_reverts_self_amendment_after_one_hour_is_included(
    conn: sqlite3.Connection,
) -> None:
    original_merged = WINDOW_START + timedelta(days=20)
    revert_merged = original_merged + timedelta(hours=2)
    _insert_pr(conn, 700, "alice", "Deploy config", original_merged)
    _insert_pr(conn, 701, "alice", 'Revert "Deploy config"', revert_merged)

    detect_reverts(conn, WINDOW)

    assert _reverts(conn) == [(701, 700, "title_match")]


def test_detect_reverts_beyond_30_day_window_is_excluded(conn: sqlite3.Connection) -> None:
    original_merged = WINDOW_START + timedelta(days=10)
    revert_merged = original_merged + timedelta(days=31)
    _insert_pr(conn, 800, "alice", "Experimental flag", original_merged)
    _insert_pr(conn, 801, "bob", 'Revert "Experimental flag"', revert_merged)

    detect_reverts(conn, WINDOW)

    assert _reverts(conn) == []


def test_detect_reverts_returns_zero_when_nothing_matches(conn: sqlite3.Connection) -> None:
    _insert_pr(conn, 900, "alice", "Hello world", WINDOW_START + timedelta(days=5))
    _insert_pr(conn, 901, "bob", "Another feature", WINDOW_START + timedelta(days=6))

    inserted = detect_reverts(conn, WINDOW)

    assert inserted == 0
    assert _reverts(conn) == []
