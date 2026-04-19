"""Audit reports — main thread emits these at each checkpoint per the orchestration plan.

Called from CLI commands:
  - impact audit-fetch
  - impact audit-engineers
  - impact audit --metric <name>
"""

from __future__ import annotations

import json
from typing import Any

from rich.console import Console
from rich.table import Table

from impact.cache.connection import open_db
from impact.config import DATA_JSON_PATH, REPO_FULL, Window, get_impact_window
from impact.engineers import identification_report
from impact.metrics import ALL_DIMENSIONS
from impact.transform.glossary import DIMENSION_LABELS

console = Console()


def audit_fetch() -> None:
    """Post-fetch audit: PR/review/author counts + date range + top-5 authors.

    Stop criteria (plan §Orchestration):
      - < 500 PRs in 90 days → fetch broken
      - date range mismatched → window misconfigured
      - bots in top 5 → filter needed downstream
    """
    window = get_impact_window()
    conn = open_db()
    try:
        counts = _fetch_summary_counts(conn, window)
        _print_fetch_summary(counts, window)
        _print_top_authors(conn, window, limit=5)
        _print_stop_check(counts)
    finally:
        conn.close()


def audit_engineer_identification() -> None:
    """Post-identify audit: employee split + bot exclusions + top 10 by PR count."""
    window = get_impact_window()
    conn = open_db()
    try:
        report = identification_report(conn, window)
        _print_identification_report(report)
    finally:
        conn.close()


def audit_metric(metric: str | None) -> None:
    """Per-metric audit: top 5 engineers on the given metric + one exemplar each.

    Reads from `pipeline/out/data.json`, so this runs AFTER `impact compute`.
    """
    if not DATA_JSON_PATH.exists():
        console.print(f"[red]data.json not found at {DATA_JSON_PATH}. Run 'impact compute' first.[/red]")
        return

    data = json.loads(DATA_JSON_PATH.read_text())

    if metric is None:
        for dim in ALL_DIMENSIONS:
            _audit_single_metric(data, dim)
    else:
        _audit_single_metric(data, metric)


def _audit_single_metric(data: dict[str, Any], metric: str) -> None:
    ranked = sorted(
        data["engineers"],
        key=lambda e: e["scores"][metric]["percentile"],
        reverse=True,
    )[:5]

    table = Table(
        title=f"Top 5 by {DIMENSION_LABELS[metric]}",
        show_header=True,
        header_style="bold",
    )
    table.add_column("#", justify="right", style="dim")
    table.add_column("Login")
    table.add_column("Percentile", justify="right")
    table.add_column("Confidence")
    table.add_column("Raw")
    table.add_column("Exemplar")

    for i, eng in enumerate(ranked, start=1):
        s = eng["scores"][metric]
        exemplar_label = "(none)"
        if s["exemplars"]:
            exemplar_label = s["exemplars"][0]["label"][:60]
        table.add_row(
            str(i),
            eng["login"],
            f"{s['percentile']:.1f}",
            s["confidence"],
            f"{s['raw_score']:.3f}",
            exemplar_label,
        )

    console.print(table)
    _print_suspicious_exemplars(ranked, metric)


def _print_suspicious_exemplars(ranked: list[dict], metric: str) -> None:
    suspicious = []
    for eng in ranked:
        for exemplar in eng["scores"][metric]["exemplars"]:
            label_lower = exemplar["label"].lower()
            is_bot_bump = "dependabot" in label_lower or "bump" in label_lower
            is_revert = label_lower.startswith("revert")
            if is_bot_bump or is_revert:
                suspicious.append(
                    f"  [yellow]⚠ {eng['login']} / {metric}: '{exemplar['label']}'[/yellow]"
                )

    if suspicious:
        console.print("[yellow bold]Suspicious exemplars detected:[/yellow bold]")
        for line in suspicious:
            console.print(line)


def _fetch_summary_counts(conn, window: Window) -> dict[str, int]:
    start, end = window.start.isoformat(), window.end.isoformat()
    pr_count = conn.execute(
        "SELECT COUNT(*) FROM pull_requests WHERE merged_at >= ? AND merged_at < ?",
        (start, end),
    ).fetchone()[0]
    review_count = conn.execute(
        """
        SELECT COUNT(*) FROM reviews r JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE pr.merged_at >= ? AND pr.merged_at < ?
        """,
        (start, end),
    ).fetchone()[0]
    unique_authors = conn.execute(
        "SELECT COUNT(DISTINCT author_login) FROM pull_requests WHERE merged_at >= ? AND merged_at < ?",
        (start, end),
    ).fetchone()[0]
    unique_reviewers = conn.execute(
        """
        SELECT COUNT(DISTINCT r.reviewer_login)
        FROM reviews r JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE pr.merged_at >= ? AND pr.merged_at < ?
        """,
        (start, end),
    ).fetchone()[0]
    commit_count = conn.execute(
        "SELECT COUNT(*) FROM commits",
    ).fetchone()[0]

    return {
        "pr_count": int(pr_count),
        "review_count": int(review_count),
        "unique_authors": int(unique_authors),
        "unique_reviewers": int(unique_reviewers),
        "commit_count": int(commit_count),
    }


def _print_fetch_summary(counts: dict[str, int], window: Window) -> None:
    table = Table(title=f"Fetch audit — {REPO_FULL}", show_header=False)
    table.add_column("metric", style="dim")
    table.add_column("value", justify="right")
    table.add_row("window", f"{window.start.date()} → {window.end.date()} ({window.days}d)")
    table.add_row("merged PRs", f"{counts['pr_count']:,}")
    table.add_row("reviews (in-window PRs)", f"{counts['review_count']:,}")
    table.add_row("unique authors", f"{counts['unique_authors']:,}")
    table.add_row("unique reviewers", f"{counts['unique_reviewers']:,}")
    table.add_row("commits (co-change window)", f"{counts['commit_count']:,}")
    console.print(table)


def _print_top_authors(conn, window: Window, limit: int) -> None:
    rows = conn.execute(
        """
        SELECT author_login, COUNT(*) AS n
        FROM pull_requests
        WHERE merged_at >= ? AND merged_at < ?
        GROUP BY author_login
        ORDER BY n DESC
        LIMIT ?
        """,
        (window.start.isoformat(), window.end.isoformat(), limit),
    ).fetchall()

    table = Table(title=f"Top {limit} authors by raw PR count")
    table.add_column("#", justify="right", style="dim")
    table.add_column("login")
    table.add_column("PRs", justify="right")
    for i, row in enumerate(rows, start=1):
        table.add_row(str(i), row["author_login"], f"{row['n']:,}")
    console.print(table)


def _print_stop_check(counts: dict[str, int]) -> None:
    if counts["pr_count"] < 500:
        console.print(
            f"[red bold]⛔ STOP: only {counts['pr_count']} PRs in 90 days. "
            f"Expected ≥ 500. Fetch may be broken.[/red bold]"
        )
        return
    if counts["pr_count"] > 5000:
        console.print(
            f"[yellow]⚠ {counts['pr_count']} PRs is higher than expected (~2000). "
            f"Verify window isn't too wide.[/yellow]"
        )
        return
    console.print("[green]✓ fetch audit passed baseline checks[/green]")


def _print_identification_report(report: dict) -> None:
    table = Table(title="Engineer identification", show_header=False)
    table.add_column("metric", style="dim")
    table.add_column("value", justify="right")
    table.add_row("from /orgs/PostHog/members", f"{report['org_member_count']}")
    table.add_row("added by activity heuristic", f"{report['heuristic_added_count']}")
    table.add_row("bots excluded", f"{len(report['bots_excluded'])}")
    console.print(table)

    if report["bots_excluded"]:
        console.print("[dim]bot logins excluded: " + ", ".join(report["bots_excluded"]) + "[/dim]")

    if report.get("top_10_by_pr_count"):
        t2 = Table(title="Top 10 ranked engineers by PR count (sanity check)")
        t2.add_column("#", justify="right", style="dim")
        t2.add_column("login")
        t2.add_column("PRs", justify="right")
        for i, (login, n) in enumerate(report["top_10_by_pr_count"], start=1):
            is_bot_like = "bot" in login.lower() or "[bot]" in login
            login_display = f"[red]{login}[/red]" if is_bot_like else login
            t2.add_row(str(i), login_display, str(n))
        console.print(t2)

        botlike = [login for login, _ in report["top_10_by_pr_count"] if "bot" in login.lower()]
        if botlike:
            console.print(
                f"[red bold]⛔ STOP: bot-like login(s) in top 10: {botlike}. "
                f"Fix BOT_LOGIN_REGEX before computing metrics.[/red bold]"
            )
        else:
            console.print("[green]✓ no bot-like logins in top 10[/green]")
