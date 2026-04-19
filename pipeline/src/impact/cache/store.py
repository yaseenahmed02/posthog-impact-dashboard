"""Upsert helpers for the SQLite cache tables.

Each function accepts a normalized dict shape documented in its docstring. Metric
modules and test fixtures depend on these shapes. Upserts are idempotent — re-running
the fetch is safe and will not duplicate rows.

Every composite upsert (PR + its files + reviews + events + closing-issue refs)
runs inside a single SQLite transaction so a mid-operation crash leaves no partial
state.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

# ---- allowed review states (see schema.sql) ----
_REVIEW_STATES = {"APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED", "PENDING"}
_TIMELINE_EVENT_TYPES = {"review_submitted", "commit_pushed", "cross_referenced"}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def upsert_org_members(conn: sqlite3.Connection, members: list[dict[str, Any]]) -> int:
    """Insert org-member rows, preserving existing rows.

    Expected shape per member: {"login": str, ...other REST fields ignored...}.

    Args:
        conn: Open cache connection.
        members: List of member dicts from `/orgs/PostHog/members`.

    Returns:
        Number of rows inserted or replaced (equal to len(members) on normal input).
    """
    if not members:
        return 0
    now = _now_iso()
    rows = [(m["login"], now) for m in members if m.get("login")]
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO org_members (login, fetched_at) VALUES (?, ?)",
            rows,
        )
    return len(rows)


def upsert_pull_request(conn: sqlite3.Connection, pr: dict[str, Any]) -> None:
    """Upsert a PR plus its files, reviews, timeline events, and closing-issue refs.

    Expected shape:
        {
          "number": int,
          "author_login": str,
          "title": str,
          "body": str | None,
          "created_at": ISO-8601 str,
          "merged_at": ISO-8601 str | None,
          "closed_at": ISO-8601 str | None,
          "additions": int,
          "deletions": int,
          "changed_files": int,
          "base_ref": str | None,
          "head_ref": str | None,
          "is_merged": bool,
          "labels": list[str],
          "files": list[{"path", "additions", "deletions", "change_type"}],
          "reviews": list[{"reviewer_login", "state", "submitted_at", "body"}],
          "timeline_events": list[{"event_type", "actor_login", "occurred_at", "payload": dict}],
          "closes_issues": list[int],  # issue numbers
        }
    """
    _validate_pr_shape(pr)
    with conn:
        _insert_pr_row(conn, pr)
        _replace_pr_files(conn, pr["number"], pr.get("files", []))
        _replace_pr_reviews(conn, pr["number"], pr.get("reviews", []))
        _replace_pr_timeline(conn, pr["number"], pr.get("timeline_events", []))
        _replace_pr_closes_issue(conn, pr["number"], pr.get("closes_issues", []))


def upsert_issue(conn: sqlite3.Connection, issue: dict[str, Any]) -> None:
    """Upsert a single issue.

    Expected shape:
        {
          "number": int,
          "author_login": str,
          "title": str,
          "body": str | None,
          "created_at": ISO-8601 str,
          "closed_at": ISO-8601 str | None,
          "state": "OPEN" | "CLOSED",
          "reactions_total": int,
          "comments_count": int,
          "labels": list[str],
        }
    """
    _validate_issue_shape(issue)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO issues "
            "(number, author_login, title, body, created_at, closed_at, state, "
            " reactions_total, comments_count, labels_json, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                issue["number"],
                issue["author_login"],
                issue["title"],
                issue.get("body"),
                issue["created_at"],
                issue.get("closed_at"),
                issue["state"],
                int(issue.get("reactions_total", 0)),
                int(issue.get("comments_count", 0)),
                json.dumps(list(issue.get("labels", []))),
                _now_iso(),
            ),
        )


def upsert_commit(
    conn: sqlite3.Connection, commit: dict[str, Any], files: list[dict[str, Any]]
) -> None:
    """Upsert a commit and its file-touch list.

    Expected shape for `commit`:
        {"sha": str, "author_login": str | None, "author_email": str | None,
         "committed_at": ISO-8601 str, "pr_number": int | None, "message": str | None}

    Expected shape for each file in `files`:
        {"path": str, "additions": int, "deletions": int}
    """
    _validate_commit_shape(commit)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO commits "
            "(sha, author_login, author_email, committed_at, pr_number, message) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                commit["sha"],
                commit.get("author_login"),
                commit.get("author_email"),
                commit["committed_at"],
                commit.get("pr_number"),
                commit.get("message"),
            ),
        )
        conn.execute("DELETE FROM commit_files WHERE sha = ?", (commit["sha"],))
        if files:
            conn.executemany(
                "INSERT INTO commit_files (sha, path, additions, deletions) "
                "VALUES (?, ?, ?, ?)",
                [
                    (
                        commit["sha"],
                        f["path"],
                        int(f.get("additions", 0)),
                        int(f.get("deletions", 0)),
                    )
                    for f in files
                    if f.get("path")
                ],
            )


def write_run_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    """Record a single key/value in `run_meta` with the current timestamp."""
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO run_meta (key, value, updated_at) VALUES (?, ?, ?)",
            (key, value, _now_iso()),
        )


# -------------------- private: row writers --------------------


def _insert_pr_row(conn: sqlite3.Connection, pr: dict[str, Any]) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO pull_requests "
        "(number, author_login, title, body, created_at, merged_at, closed_at, "
        " additions, deletions, changed_files, base_ref, head_ref, is_merged, "
        " labels_json, fetched_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            pr["number"],
            pr["author_login"],
            pr["title"],
            pr.get("body"),
            pr["created_at"],
            pr.get("merged_at"),
            pr.get("closed_at"),
            int(pr.get("additions", 0)),
            int(pr.get("deletions", 0)),
            int(pr.get("changed_files", 0)),
            pr.get("base_ref"),
            pr.get("head_ref"),
            1 if pr.get("is_merged") else 0,
            json.dumps(list(pr.get("labels", []))),
            _now_iso(),
        ),
    )


def _replace_pr_files(conn: sqlite3.Connection, pr_number: int, files: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM pr_files WHERE pr_number = ?", (pr_number,))
    if not files:
        return
    conn.executemany(
        "INSERT INTO pr_files (pr_number, path, additions, deletions, change_type) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            (
                pr_number,
                f["path"],
                int(f.get("additions", 0)),
                int(f.get("deletions", 0)),
                f.get("change_type"),
            )
            for f in files
            if f.get("path")
        ],
    )


def _replace_pr_reviews(conn: sqlite3.Connection, pr_number: int, reviews: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM reviews WHERE pr_number = ?", (pr_number,))
    if not reviews:
        return
    conn.executemany(
        "INSERT OR REPLACE INTO reviews "
        "(pr_number, reviewer_login, state, submitted_at, body) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            (
                pr_number,
                r["reviewer_login"],
                r["state"] if r["state"] in _REVIEW_STATES else "COMMENTED",
                r["submitted_at"],
                r.get("body"),
            )
            for r in reviews
            if r.get("reviewer_login") and r.get("submitted_at")
        ],
    )


def _replace_pr_timeline(
    conn: sqlite3.Connection, pr_number: int, events: list[dict[str, Any]]
) -> None:
    conn.execute("DELETE FROM pr_timeline_events WHERE pr_number = ?", (pr_number,))
    if not events:
        return
    conn.executemany(
        "INSERT INTO pr_timeline_events "
        "(pr_number, event_type, actor_login, occurred_at, payload_json) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            (
                pr_number,
                e["event_type"],
                e.get("actor_login"),
                e["occurred_at"],
                json.dumps(e.get("payload", {})),
            )
            for e in events
            if e.get("event_type") in _TIMELINE_EVENT_TYPES and e.get("occurred_at")
        ],
    )


def _replace_pr_closes_issue(
    conn: sqlite3.Connection, pr_number: int, issue_numbers: list[int]
) -> None:
    conn.execute("DELETE FROM pr_closes_issue WHERE pr_number = ?", (pr_number,))
    if not issue_numbers:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO pr_closes_issue (pr_number, issue_number) VALUES (?, ?)",
        [(pr_number, int(n)) for n in issue_numbers],
    )


# -------------------- private: shape validation --------------------


def _validate_pr_shape(pr: dict[str, Any]) -> None:
    required = ("number", "author_login", "title", "created_at")
    _check_required(pr, required, "pull_request")
    if not isinstance(pr["number"], int):
        raise ValueError(f"PR number must be int, got {type(pr['number']).__name__}")


def _validate_issue_shape(issue: dict[str, Any]) -> None:
    required = ("number", "author_login", "title", "created_at", "state")
    _check_required(issue, required, "issue")
    if issue["state"] not in {"OPEN", "CLOSED"}:
        raise ValueError(f"Issue state must be OPEN|CLOSED, got {issue['state']!r}")


def _validate_commit_shape(commit: dict[str, Any]) -> None:
    required = ("sha", "committed_at")
    _check_required(commit, required, "commit")


def _check_required(payload: dict[str, Any], required: tuple[str, ...], label: str) -> None:
    missing = [k for k in required if k not in payload or payload[k] is None]
    if missing:
        raise ValueError(f"{label} upsert missing required fields: {missing}")
