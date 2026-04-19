"""Orchestrates the full GitHub fetch: members -> PRs -> issues -> commits.

Every step is idempotent via the gql_cache layer. A mid-run crash leaves partial
rows in the tables but the next run skips already-cached API responses, so recovery
is re-running `impact fetch`.

Progress is printed via `rich.console.Console`. Library modules log through the
standard `logging` module; only this runner module prints to stdout.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from typing import Any

from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn

from impact.cache.connection import open_db
from impact.cache.store import (
    upsert_commit,
    upsert_issue,
    upsert_org_members,
    upsert_pull_request,
    write_run_meta,
)
from impact.config import (
    REPO_FULL,
    REPO_NAME,
    REPO_OWNER,
    get_co_change_window,
    get_github_token,
    get_impact_window,
)
from impact.fetch._normalize import normalize_commit, normalize_issue, normalize_pr
from impact.fetch.github_graphql import GitHubGraphQL
from impact.fetch.graphql_queries import (
    COMMIT_HISTORY_QUERY,
    SEARCH_ISSUES_QUERY,
    SEARCH_PRS_QUERY,
)
from impact.fetch.rest_cache import load_rest_cached, store_rest_cached
from impact.fetch.rest_client import (
    GITHUB_REST_BASE,
    fetch_commit_files,
    fetch_org_members,
)

logger = logging.getLogger(__name__)
console = Console()


def run_fetch() -> None:
    """Entry point for `impact fetch`. Orchestrates all sub-steps in order."""
    token = get_github_token()
    impact_window = get_impact_window()
    cochange_window = get_co_change_window()

    conn = open_db()
    try:
        _record_run_start(conn, impact_window, cochange_window)
        _step_fetch_members(conn, token)
        gql = GitHubGraphQL(token=token, cache_conn=conn)
        try:
            _step_fetch_prs(conn, gql, impact_window)
            _step_fetch_issues(conn, gql, impact_window)
            if os.environ.get("SKIP_COMMITS") == "1":
                console.print(
                    "[yellow]Step 4/4 SKIPPED (SKIP_COMMITS=1). "
                    "Blast Radius will use 90-day file-touch frequency proxy instead of "
                    "180-day co-change PageRank.[/yellow]"
                )
            else:
                _step_fetch_commits(conn, gql, token, cochange_window)
        finally:
            gql.close()
        write_run_meta(conn, "fetch_completed_at", _iso(datetime.utcnow()))
        console.print("[bold green]Fetch complete.[/bold green]")
    except Exception as exc:
        console.print(f"[bold red]Fetch failed:[/bold red] {exc!r}")
        raise
    finally:
        conn.close()


def _record_run_start(conn, impact_window, cochange_window) -> None:
    write_run_meta(conn, "repo", REPO_FULL)
    write_run_meta(conn, "window_start", _iso(impact_window.start))
    write_run_meta(conn, "window_end", _iso(impact_window.end))
    write_run_meta(conn, "cochange_window_start", _iso(cochange_window.start))
    write_run_meta(conn, "cochange_window_end", _iso(cochange_window.end))
    write_run_meta(conn, "fetch_started_at", _iso(datetime.utcnow()))
    console.print(
        f"[bold]Fetch starting[/bold] for [cyan]{REPO_FULL}[/cyan] "
        f"— impact: {impact_window.start.date()} -> {impact_window.end.date()}, "
        f"co-change: {cochange_window.start.date()} -> {cochange_window.end.date()}"
    )


def _step_fetch_members(conn, token: str) -> None:
    console.print("[bold]Step 1/4[/bold] fetching org members")
    members = fetch_org_members(token)
    count = upsert_org_members(conn, members)
    console.print(f"  inserted {count} org members")


def _step_fetch_prs(conn, gql: GitHubGraphQL, window) -> None:
    """GitHub search API caps at 1000 results per query. PostHog ships ~35 merged
    PRs/day, so 30-day buckets hit the cap. 10-day buckets keep each query
    comfortably under 500 results."""
    console.print("[bold]Step 2/4[/bold] fetching merged PRs in impact window (10-day buckets)")
    buckets = _date_buckets(window.start, window.end, days=10)
    pr_count = 0
    with _pr_progress() as progress:
        task = progress.add_task("PRs", total=None)
        for start, end in buckets:
            query_str = _build_pr_search_query(start, end)
            for node in gql.paginate(
                q=SEARCH_PRS_QUERY,
                variables={"q": query_str, "after": None},
                path_to_nodes="search.nodes",
                path_to_pageinfo="search.pageInfo",
            ):
                if not node:
                    continue
                upsert_pull_request(conn, normalize_pr(node))
                pr_count += 1
                progress.update(task, advance=1, description=f"PRs ({pr_count})")
    console.print(f"  stored {pr_count} PRs across {len(buckets)} buckets")


def _step_fetch_issues(conn, gql: GitHubGraphQL, window) -> None:
    """Same 1000-cap applies to issues. 14-day buckets — issues are less dense than PRs."""
    console.print("[bold]Step 3/4[/bold] fetching issues in impact window (14-day buckets)")
    buckets = _date_buckets(window.start, window.end, days=14)
    issue_count = 0
    for start, end in buckets:
        query_str = _build_issue_search_query(start, end)
        for node in gql.paginate(
            q=SEARCH_ISSUES_QUERY,
            variables={"q": query_str, "after": None},
            path_to_nodes="search.nodes",
            path_to_pageinfo="search.pageInfo",
        ):
            if not node:
                continue
            upsert_issue(conn, normalize_issue(node))
            issue_count += 1
    console.print(f"  stored {issue_count} issues across {len(buckets)} buckets")


def _step_fetch_commits(conn, gql: GitHubGraphQL, token: str, window) -> None:
    console.print("[bold]Step 4/4[/bold] fetching commits in co-change window (180d)")
    commit_count = 0
    for node in gql.paginate(
        q=COMMIT_HISTORY_QUERY,
        variables={
            "owner": REPO_OWNER,
            "name": REPO_NAME,
            "since": _iso(window.start),
            "until": _iso(window.end),
            "after": None,
        },
        path_to_nodes="repository.defaultBranchRef.target.history.nodes",
        path_to_pageinfo="repository.defaultBranchRef.target.history.pageInfo",
    ):
        commit, changed_files = normalize_commit(node)
        files = _resolve_commit_files(conn, token, commit["sha"], changed_files)
        upsert_commit(conn, commit, files)
        commit_count += 1
    console.print(f"  stored {commit_count} commits")


def _resolve_commit_files(
    conn, token: str, sha: str, changed_files_if_available: int | None
) -> list[dict[str, Any]]:
    """Return the per-file list for a commit, using the REST fallback when GraphQL is silent.

    GraphQL exposes a scalar `changedFilesIfAvailable` but not the per-file diff list,
    so a secondary REST fetch is mandatory. REST responses are cached via `rest_cache`
    so re-runs are idempotent.
    """
    if changed_files_if_available == 0:
        return []
    url = f"{GITHUB_REST_BASE}/repos/{REPO_OWNER}/{REPO_NAME}/commits/{sha}"
    cached = load_rest_cached(conn, url, None)
    if cached is not None:
        return _rest_files_to_store_shape(cached.get("files", []))
    files_raw = fetch_commit_files(token, sha=sha)
    store_rest_cached(conn, url, None, {"files": files_raw})
    return _rest_files_to_store_shape(files_raw)


def _rest_files_to_store_shape(files_raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "path": f["filename"],
            "additions": int(f.get("additions", 0)),
            "deletions": int(f.get("deletions", 0)),
        }
        for f in files_raw
        if f.get("filename")
    ]


def _build_pr_search_query(start: datetime, end: datetime) -> str:
    return (
        f"repo:{REPO_FULL} is:pr is:merged "
        f"merged:{start.date().isoformat()}..{end.date().isoformat()}"
    )


def _build_issue_search_query(start: datetime, end: datetime) -> str:
    return (
        f"repo:{REPO_FULL} is:issue "
        f"updated:{start.date().isoformat()}..{end.date().isoformat()}"
    )


def _date_buckets(
    start: datetime, end: datetime, days: int
) -> list[tuple[datetime, datetime]]:
    """Split [start, end] into consecutive buckets of `days` length (final bucket
    may be shorter). Returns a list of (bucket_start, bucket_end) pairs."""
    buckets: list[tuple[datetime, datetime]] = []
    cursor = start
    while cursor < end:
        nxt = min(cursor + timedelta(days=days), end)
        buckets.append((cursor, nxt))
        cursor = nxt
    return buckets


def _pr_progress() -> Progress:
    return Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TimeElapsedColumn(),
        console=console,
        transient=False,
    )


def _iso(dt: datetime) -> str:
    """UTC ISO-8601 with 'Z' suffix (GitHub's accepted input format for GitTimestamp)."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# Allow `python -m impact.fetch.runner` for quick manual runs.
if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    run_fetch()
