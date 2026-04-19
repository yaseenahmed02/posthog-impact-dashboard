"""Pure transforms: GraphQL response nodes -> store.py upsert dicts.

Isolated from runner.py so shapes can be unit-tested against hand-crafted fixtures
without any I/O or orchestration noise.
"""

from __future__ import annotations

from typing import Any


def _login(author_obj: dict[str, Any] | None, fallback: str = "ghost") -> str:
    """Resolve `author.login`, falling back to 'ghost' for deleted accounts."""
    if not author_obj:
        return fallback
    login = author_obj.get("login")
    return login if login else fallback


def normalize_pr(node: dict[str, Any]) -> dict[str, Any]:
    """Convert a GraphQL PR node into the dict shape expected by `upsert_pull_request`."""
    labels = [lbl["name"] for lbl in node.get("labels", {}).get("nodes", []) if lbl.get("name")]
    files = _normalize_pr_files(node.get("files", {}).get("nodes", []))
    reviews = _normalize_pr_reviews(node.get("reviews", {}).get("nodes", []))
    timeline_events = _normalize_pr_timeline(node.get("timelineItems", {}).get("nodes", []))
    closes = [
        ref["number"]
        for ref in node.get("closingIssuesReferences", {}).get("nodes", [])
        if ref.get("number") is not None
    ]

    return {
        "number": node["number"],
        "author_login": _login(node.get("author")),
        "title": node.get("title", ""),
        "body": node.get("body"),
        "created_at": node["createdAt"],
        "merged_at": node.get("mergedAt"),
        "closed_at": node.get("closedAt"),
        "additions": node.get("additions", 0),
        "deletions": node.get("deletions", 0),
        "changed_files": node.get("changedFiles", 0),
        "base_ref": node.get("baseRefName"),
        "head_ref": node.get("headRefName"),
        "is_merged": bool(node.get("merged")),
        "labels": labels,
        "files": files,
        "reviews": reviews,
        "timeline_events": timeline_events,
        "closes_issues": closes,
    }


def _normalize_pr_files(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "path": f["path"],
            "additions": f.get("additions", 0),
            "deletions": f.get("deletions", 0),
            "change_type": (f.get("changeType") or "").lower() or None,
        }
        for f in nodes
        if f.get("path")
    ]


def _normalize_pr_reviews(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    reviews = []
    for r in nodes:
        if not r.get("submittedAt"):
            continue
        reviews.append(
            {
                "reviewer_login": _login(r.get("author")),
                "state": r.get("state", "COMMENTED"),
                "submitted_at": r["submittedAt"],
                "body": r.get("body"),
            }
        )
    return reviews


def _normalize_pr_timeline(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for node in nodes:
        typename = node.get("__typename")
        if typename == "PullRequestCommit":
            commit = node.get("commit") or {}
            if commit.get("committedDate"):
                user = (commit.get("author") or {}).get("user") or {}
                events.append(
                    {
                        "event_type": "commit_pushed",
                        "actor_login": _login(user),
                        "occurred_at": commit["committedDate"],
                        "payload": {"sha": commit.get("oid")},
                    }
                )
        elif typename == "CrossReferencedEvent" and node.get("createdAt"):
            source = node.get("source") or {}
            events.append(
                {
                    "event_type": "cross_referenced",
                    "actor_login": _login(node.get("actor")),
                    "occurred_at": node["createdAt"],
                    "payload": {
                        "source_type": source.get("__typename"),
                        "source_number": source.get("number"),
                    },
                }
            )
    return events


def normalize_issue(node: dict[str, Any]) -> dict[str, Any]:
    """Convert a GraphQL Issue node into the dict shape expected by `upsert_issue`."""
    labels = [lbl["name"] for lbl in node.get("labels", {}).get("nodes", []) if lbl.get("name")]
    return {
        "number": node["number"],
        "author_login": _login(node.get("author")),
        "title": node.get("title", ""),
        "body": node.get("body"),
        "created_at": node["createdAt"],
        "closed_at": node.get("closedAt"),
        "state": (node.get("state") or "OPEN").upper(),
        "reactions_total": (node.get("reactions") or {}).get("totalCount", 0),
        "comments_count": (node.get("comments") or {}).get("totalCount", 0),
        "labels": labels,
    }


def normalize_commit(node: dict[str, Any]) -> tuple[dict[str, Any], int | None]:
    """Convert a GraphQL commit-history node into a (commit_dict, changed_files_count) tuple.

    The `changed_files_count` is returned separately so the runner can decide whether
    to invoke the REST fallback for the per-file list. Returns None if the field is
    unavailable (which also triggers the REST fallback).
    """
    author = node.get("author") or {}
    user = author.get("user") or {}
    associated_prs = (node.get("associatedPullRequests") or {}).get("nodes") or []
    pr_number = associated_prs[0]["number"] if associated_prs else None
    commit = {
        "sha": node["oid"],
        "author_login": _login(user) if user else None,
        "author_email": author.get("email"),
        "committed_at": node["committedDate"],
        "pr_number": pr_number,
        "message": node.get("messageHeadline"),
    }
    return commit, node.get("changedFilesIfAvailable")
