"""Tests for metrics/judgment.py.

Fixture layout (3 engineers, 10 merged PRs, 2 reverts, 1 hotfix chain):

    alice   — 5 merged PRs, all first-time approval, 0 reverts, 0 hotfix chain
              → highest judgment (signals: revert_rate=0, first_approval=1,
                hotfix_penalty=0).
    bob     — 5 merged PRs, 1 reverted (20% revert rate), 2 of 5 reviewed PRs had
              CHANGES_REQUESTED, and 1 hotfix PR fixing a file bob touched 3 days prior.
    charlie — 2 merged PRs → insufficient sample (neutral 0.5, INSUFFICIENT).
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from impact.config import Window
from impact.metrics.contract import Confidence
from impact.metrics.judgment import (
    FORMULA_STRING,
    NEUTRAL_RAW_SCORE,
    WEIGHT_FIRST_APPROVAL,
    WEIGHT_HOTFIX_PENALTY,
    WEIGHT_REVERT,
    compute,
)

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

CREATE TABLE pr_files (
    pr_number INTEGER NOT NULL,
    path TEXT NOT NULL,
    additions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0,
    change_type TEXT,
    PRIMARY KEY (pr_number, path)
);

CREATE TABLE reviews (
    pr_number INTEGER NOT NULL,
    reviewer_login TEXT NOT NULL,
    state TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    body TEXT,
    PRIMARY KEY (pr_number, reviewer_login, submitted_at)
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


def _insert_pr(
    conn: sqlite3.Connection,
    number: int,
    author: str,
    title: str,
    days_offset: int,
    body: str = "",
) -> datetime:
    merged_at = WINDOW_START + timedelta(days=days_offset)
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
    return merged_at


_review_counter = {"i": 0}


def _insert_review(
    conn: sqlite3.Connection, pr_number: int, reviewer: str, state: str
) -> None:
    # Monotonic fake timestamp avoids PRIMARY KEY collisions on rapid inserts.
    _review_counter["i"] += 1
    submitted_at = (WINDOW_START + timedelta(seconds=_review_counter["i"])).isoformat()
    conn.execute(
        """
        INSERT INTO reviews (pr_number, reviewer_login, state, submitted_at)
        VALUES (?, ?, ?, ?)
        """,
        (pr_number, reviewer, state, submitted_at),
    )


def _insert_file(conn: sqlite3.Connection, pr_number: int, path: str) -> None:
    conn.execute(
        "INSERT INTO pr_files (pr_number, path) VALUES (?, ?)",
        (pr_number, path),
    )


def _insert_revert(
    conn: sqlite3.Connection, revert_pr: int, reverted_pr: int, via: str = "title_match"
) -> None:
    conn.execute(
        """
        INSERT INTO reverts (revert_pr_number, reverted_pr_number, detected_via)
        VALUES (?, ?, ?)
        """,
        (revert_pr, reverted_pr, via),
    )


@pytest.fixture()
def populated_conn() -> sqlite3.Connection:
    """3 engineers, 10 PRs, 2 reverts (only 1 against an engineer in window), 1 hotfix chain."""
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_MINIMAL)

    # Alice — 5 clean PRs, all with APPROVED reviews and no CHANGES_REQUESTED.
    for i, number in enumerate([10, 11, 12, 13, 14]):
        _insert_pr(conn, number, "alice", f"Alice feature {i}", days_offset=5 + i * 3)
        _insert_review(conn, number, "reviewer1", "APPROVED")

    # Bob — 5 PRs. PR 20 is reverted by PR 21 (21 is Bob's own revert — different author 'carol').
    # Bob's PR 22 will have CHANGES_REQUESTED. PR 23 is a hotfix touching a file from PR 22.
    _insert_pr(conn, 20, "bob", "Introduce widget", days_offset=30)
    _insert_pr(conn, 21, "carol", 'Revert "Introduce widget"', days_offset=35)  # not in engineers list
    _insert_revert(conn, revert_pr=21, reverted_pr=20)

    _insert_pr(conn, 22, "bob", "Add validator", days_offset=40)
    _insert_review(conn, 22, "reviewer1", "CHANGES_REQUESTED")
    _insert_review(conn, 22, "reviewer1", "APPROVED")
    _insert_file(conn, 22, "core/validator.py")

    _insert_pr(
        conn, 23, "bob", "fix: validator crash on empty input", days_offset=50
    )
    _insert_review(conn, 23, "reviewer1", "APPROVED")
    _insert_file(conn, 23, "core/validator.py")  # same file as PR 22 -> hotfix chain

    _insert_pr(conn, 24, "bob", "Refactor inputs", days_offset=60)
    _insert_review(conn, 24, "reviewer1", "CHANGES_REQUESTED")

    _insert_pr(conn, 25, "bob", "Cleanup docs", days_offset=70)
    _insert_review(conn, 25, "reviewer1", "APPROVED")

    # Charlie — 2 PRs → insufficient sample.
    _insert_pr(conn, 30, "charlie", "Tiny change", days_offset=45)
    _insert_pr(conn, 31, "charlie", "Another tiny change", days_offset=55)

    yield conn
    conn.close()


def test_compute_returns_metric_bundle_with_judgment_name(populated_conn: sqlite3.Connection) -> None:
    bundle = compute(populated_conn, WINDOW, ["alice", "bob", "charlie"])

    assert bundle.metric_name == "judgment"
    assert bundle.formula_string == FORMULA_STRING
    assert len(bundle.results) == 3


def test_compute_insufficient_sample_returns_neutral_score(
    populated_conn: sqlite3.Connection,
) -> None:
    bundle = compute(populated_conn, WINDOW, ["charlie"])
    result = bundle.results[0]

    assert result.login == "charlie"
    assert result.raw_score == NEUTRAL_RAW_SCORE
    assert result.confidence == Confidence.INSUFFICIENT
    assert len(result.exemplars) == 1
    assert result.exemplars[0].kind == "insufficient_sample"


def test_compute_clean_engineer_has_highest_judgment(
    populated_conn: sqlite3.Connection,
) -> None:
    bundle = compute(populated_conn, WINDOW, ["alice", "bob", "charlie"])
    by_login = {r.login: r for r in bundle.results}

    # Alice: revert_rate=0, first_approval_rate=1.0, hotfix=0.
    # Expected raw = 0.55*1 + 0.30*1 - 0.15*0 = 0.85.
    alice_expected = WEIGHT_REVERT * 1.0 + WEIGHT_FIRST_APPROVAL * 1.0
    assert by_login["alice"].raw_score == pytest.approx(alice_expected, abs=1e-3)

    assert by_login["alice"].raw_score > by_login["bob"].raw_score
    assert by_login["alice"].raw_score > by_login["charlie"].raw_score


def test_compute_bob_revert_rate_reflects_formula_baseline(
    populated_conn: sqlite3.Connection,
) -> None:
    """Engineer with 1/5 revert rate → 0.55 * 0.8 = 0.44 baseline (before other terms)."""
    bundle = compute(populated_conn, WINDOW, ["bob"])
    bob = bundle.results[0]

    assert bob.signals["revert_rate"] == pytest.approx(0.2, abs=1e-3)
    assert bob.signals["reverts_against"] == 1
    assert bob.signals["merged_prs"] == 5

    # Bob had reviews on all 5 merged PRs; 2 with CHANGES_REQUESTED (PR 22, PR 24).
    # first_approval_rate = (5 - 2) / 5 = 0.6.
    assert bob.signals["first_approval_rate"] == pytest.approx(0.6, abs=1e-3)

    # Hotfix penalty: PR 23 touches core/validator.py, Bob also touched it in PR 22 (10 days prior).
    # hotfix_penalty_normalized = 1 / 5 = 0.2
    assert bob.signals["hotfix_penalty_normalized"] == pytest.approx(0.2, abs=1e-3)

    expected_raw = (
        WEIGHT_REVERT * (1 - 0.2)
        + WEIGHT_FIRST_APPROVAL * 0.6
        - WEIGHT_HOTFIX_PENALTY * 0.2
    )
    assert bob.raw_score == pytest.approx(expected_raw, abs=1e-3)
    assert bob.confidence == Confidence.HIGH


def test_compute_bob_exemplars_include_clean_streak_revert_and_hotfix(
    populated_conn: sqlite3.Connection,
) -> None:
    bundle = compute(populated_conn, WINDOW, ["bob"])
    bob = bundle.results[0]

    exemplar_kinds = {ex.kind for ex in bob.exemplars}
    assert "reverted_pr" in exemplar_kinds
    assert "hotfix_chain" in exemplar_kinds

    revert_exemplar = next(ex for ex in bob.exemplars if ex.kind == "reverted_pr")
    assert revert_exemplar.url is not None
    assert revert_exemplar.url.endswith("/pull/20")
    assert "days_until_reverted" in revert_exemplar.numbers


def test_compute_alice_has_clean_streak_exemplar(populated_conn: sqlite3.Connection) -> None:
    bundle = compute(populated_conn, WINDOW, ["alice"])
    alice = bundle.results[0]

    clean = [ex for ex in alice.exemplars if ex.kind == "clean_streak"]
    assert len(clean) == 1
    # Alice has 5 merged PRs, all clean → streak length = 5
    assert clean[0].numbers["streak_length"] == 5


def test_compute_revert_rate_zero_when_engineer_has_no_reverts(
    populated_conn: sqlite3.Connection,
) -> None:
    bundle = compute(populated_conn, WINDOW, ["alice"])
    alice = bundle.results[0]

    assert alice.signals["revert_rate"] == 0.0
    assert alice.signals["reverts_against"] == 0


def test_compute_confidence_high_at_five_merged_prs(populated_conn: sqlite3.Connection) -> None:
    bundle = compute(populated_conn, WINDOW, ["alice"])
    assert bundle.results[0].confidence == Confidence.HIGH


def test_compute_preserves_engineer_order(populated_conn: sqlite3.Connection) -> None:
    bundle = compute(populated_conn, WINDOW, ["charlie", "alice", "bob"])
    assert [r.login for r in bundle.results] == ["charlie", "alice", "bob"]
