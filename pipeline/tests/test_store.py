"""Tests for the SQLite upsert helpers in impact.cache.store."""

from __future__ import annotations

import json

import pytest

from impact.cache.store import (
    upsert_commit,
    upsert_issue,
    upsert_org_members,
    upsert_pull_request,
    write_run_meta,
)


def test_upsert_org_members_inserts_expected_count(cache_conn):
    members = [{"login": "alice"}, {"login": "bob"}, {"login": "carol"}]

    count = upsert_org_members(cache_conn, members)

    assert count == 3
    stored = {row["login"] for row in cache_conn.execute("SELECT login FROM org_members")}
    assert stored == {"alice", "bob", "carol"}


def test_upsert_org_members_is_idempotent(cache_conn):
    members = [{"login": "alice"}]
    upsert_org_members(cache_conn, members)

    upsert_org_members(cache_conn, members)

    total = cache_conn.execute("SELECT COUNT(*) AS n FROM org_members").fetchone()["n"]
    assert total == 1


def test_upsert_org_members_skips_empty_list(cache_conn):
    count = upsert_org_members(cache_conn, [])

    assert count == 0


def test_upsert_pull_request_persists_top_level_fields(cache_conn, sample_pr):
    upsert_pull_request(cache_conn, sample_pr)

    row = cache_conn.execute(
        "SELECT * FROM pull_requests WHERE number = ?", (sample_pr["number"],)
    ).fetchone()
    assert row["author_login"] == "alice"
    assert row["is_merged"] == 1
    assert json.loads(row["labels_json"]) == ["enhancement", "frontend"]


def test_upsert_pull_request_persists_files(cache_conn, sample_pr):
    upsert_pull_request(cache_conn, sample_pr)

    files = cache_conn.execute(
        "SELECT path, additions, deletions, change_type FROM pr_files WHERE pr_number = ?",
        (sample_pr["number"],),
    ).fetchall()
    paths = sorted(f["path"] for f in files)
    assert paths == [
        "frontend/src/Filters.test.tsx",
        "frontend/src/Filters.tsx",
        "frontend/src/paginate.ts",
    ]


def test_upsert_pull_request_persists_reviews(cache_conn, sample_pr):
    upsert_pull_request(cache_conn, sample_pr)

    states = sorted(
        row["state"]
        for row in cache_conn.execute(
            "SELECT state FROM reviews WHERE pr_number = ?", (sample_pr["number"],)
        )
    )
    assert states == ["APPROVED", "CHANGES_REQUESTED"]


def test_upsert_pull_request_persists_timeline_events(cache_conn, sample_pr):
    upsert_pull_request(cache_conn, sample_pr)

    rows = cache_conn.execute(
        "SELECT event_type, actor_login FROM pr_timeline_events WHERE pr_number = ?",
        (sample_pr["number"],),
    ).fetchall()
    event_types = sorted(r["event_type"] for r in rows)
    assert event_types == ["commit_pushed", "cross_referenced"]


def test_upsert_pull_request_persists_closing_issue_refs(cache_conn, sample_pr):
    upsert_pull_request(cache_conn, sample_pr)

    issues = sorted(
        r["issue_number"]
        for r in cache_conn.execute(
            "SELECT issue_number FROM pr_closes_issue WHERE pr_number = ?",
            (sample_pr["number"],),
        )
    )
    assert issues == [42, 43]


def test_upsert_pull_request_is_idempotent(cache_conn, sample_pr):
    upsert_pull_request(cache_conn, sample_pr)
    upsert_pull_request(cache_conn, sample_pr)

    pr_count = cache_conn.execute("SELECT COUNT(*) AS n FROM pull_requests").fetchone()["n"]
    file_count = cache_conn.execute("SELECT COUNT(*) AS n FROM pr_files").fetchone()["n"]
    review_count = cache_conn.execute("SELECT COUNT(*) AS n FROM reviews").fetchone()["n"]
    assert pr_count == 1
    assert file_count == 3
    assert review_count == 2


def test_upsert_pull_request_raises_on_missing_required_field(cache_conn):
    bad_pr = {"number": 1, "title": "x", "author_login": "a"}  # missing created_at

    with pytest.raises(ValueError, match="created_at"):
        upsert_pull_request(cache_conn, bad_pr)


def test_upsert_issue_persists_fields(cache_conn, sample_issue):
    upsert_issue(cache_conn, sample_issue)

    row = cache_conn.execute(
        "SELECT * FROM issues WHERE number = ?", (sample_issue["number"],)
    ).fetchone()
    assert row["state"] == "CLOSED"
    assert row["reactions_total"] == 4
    assert row["comments_count"] == 7
    assert json.loads(row["labels_json"]) == ["bug"]


def test_upsert_issue_rejects_invalid_state(cache_conn, sample_issue):
    sample_issue["state"] = "WIGGLE"

    with pytest.raises(ValueError, match="OPEN|CLOSED"):
        upsert_issue(cache_conn, sample_issue)


def test_upsert_commit_persists_row_and_files(cache_conn, sample_commit):
    commit, files = sample_commit

    upsert_commit(cache_conn, commit, files)

    row = cache_conn.execute("SELECT * FROM commits WHERE sha = ?", (commit["sha"],)).fetchone()
    assert row["author_login"] == "alice"
    file_rows = cache_conn.execute(
        "SELECT path FROM commit_files WHERE sha = ?", (commit["sha"],)
    ).fetchall()
    assert sorted(r["path"] for r in file_rows) == [
        "frontend/src/Filters.tsx",
        "frontend/src/paginate.ts",
    ]


def test_upsert_commit_replaces_files_on_second_call(cache_conn, sample_commit):
    commit, files = sample_commit
    upsert_commit(cache_conn, commit, files)

    upsert_commit(cache_conn, commit, [{"path": "README.md", "additions": 1, "deletions": 0}])

    paths = [
        r["path"]
        for r in cache_conn.execute(
            "SELECT path FROM commit_files WHERE sha = ?", (commit["sha"],)
        )
    ]
    assert paths == ["README.md"]


def test_foreign_key_cascade_deletes_files_on_pr_delete(cache_conn, sample_pr):
    upsert_pull_request(cache_conn, sample_pr)

    cache_conn.execute("DELETE FROM pull_requests WHERE number = ?", (sample_pr["number"],))

    remaining_files = cache_conn.execute(
        "SELECT COUNT(*) AS n FROM pr_files WHERE pr_number = ?", (sample_pr["number"],)
    ).fetchone()["n"]
    assert remaining_files == 0


def test_write_run_meta_upserts(cache_conn):
    write_run_meta(cache_conn, "repo", "PostHog/posthog")
    write_run_meta(cache_conn, "repo", "PostHog/posthog-updated")

    rows = cache_conn.execute("SELECT value FROM run_meta WHERE key = 'repo'").fetchall()
    assert len(rows) == 1
    assert rows[0]["value"] == "PostHog/posthog-updated"
