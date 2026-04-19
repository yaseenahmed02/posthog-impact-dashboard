"""Shared pytest fixtures for the impact pipeline tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from impact.config import SCHEMA_PATH


@pytest.fixture()
def cache_conn(tmp_path: Path) -> sqlite3.Connection:
    """Fresh on-disk SQLite cache with schema applied.

    Uses tmp_path rather than ':memory:' so the schema's FK pragmas and indexes
    behave exactly like production. Autocommit (isolation_level=None) matches the
    production `open_db()` behavior so tests exercise the same transaction model.
    """
    db_path = tmp_path / "github.db"
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA_PATH.read_text())
    yield conn
    conn.close()


@pytest.fixture()
def sample_pr() -> dict:
    """Representative merged PR matching the store.upsert_pull_request shape."""
    return {
        "number": 101,
        "author_login": "alice",
        "title": "Add pagination to dashboard filters",
        "body": "Closes #42. Adds cursor pagination.",
        "created_at": "2026-03-01T10:00:00Z",
        "merged_at": "2026-03-03T14:30:00Z",
        "closed_at": "2026-03-03T14:30:00Z",
        "additions": 120,
        "deletions": 45,
        "changed_files": 3,
        "base_ref": "main",
        "head_ref": "alice/pagination",
        "is_merged": True,
        "labels": ["enhancement", "frontend"],
        "files": [
            {"path": "frontend/src/Filters.tsx", "additions": 80, "deletions": 20,
             "change_type": "modified"},
            {"path": "frontend/src/Filters.test.tsx", "additions": 40, "deletions": 5,
             "change_type": "modified"},
            {"path": "frontend/src/paginate.ts", "additions": 0, "deletions": 20,
             "change_type": "removed"},
        ],
        "reviews": [
            {
                "reviewer_login": "bob",
                "state": "APPROVED",
                "submitted_at": "2026-03-03T12:00:00Z",
                "body": "LGTM",
            },
            {
                "reviewer_login": "carol",
                "state": "CHANGES_REQUESTED",
                "submitted_at": "2026-03-02T11:00:00Z",
                "body": "nit: rename helper",
            },
        ],
        "timeline_events": [
            {
                "event_type": "commit_pushed",
                "actor_login": "alice",
                "occurred_at": "2026-03-02T13:00:00Z",
                "payload": {"sha": "abc123"},
            },
            {
                "event_type": "cross_referenced",
                "actor_login": "dave",
                "occurred_at": "2026-03-02T16:00:00Z",
                "payload": {"source_type": "PullRequest", "source_number": 99},
            },
        ],
        "closes_issues": [42, 43],
    }


@pytest.fixture()
def sample_issue() -> dict:
    """Representative closed issue matching the store.upsert_issue shape."""
    return {
        "number": 42,
        "author_login": "carol",
        "title": "Filters don't paginate",
        "body": "repro: select 100 filters, page 2 is empty",
        "created_at": "2026-02-15T09:00:00Z",
        "closed_at": "2026-03-03T14:30:00Z",
        "state": "CLOSED",
        "reactions_total": 4,
        "comments_count": 7,
        "labels": ["bug"],
    }


@pytest.fixture()
def sample_commit() -> tuple[dict, list[dict]]:
    """Representative commit with a small file touch-set."""
    commit = {
        "sha": "abc123def456",
        "author_login": "alice",
        "author_email": "alice@example.com",
        "committed_at": "2026-03-02T13:00:00Z",
        "pr_number": 101,
        "message": "Add pagination",
    }
    files = [
        {"path": "frontend/src/Filters.tsx", "additions": 80, "deletions": 20},
        {"path": "frontend/src/paginate.ts", "additions": 0, "deletions": 20},
    ]
    return commit, files
