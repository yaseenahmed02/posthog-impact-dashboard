"""Review-driven signals: reviews_weighted, review_revision_ratio, exemplars."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from impact.config import Window
from impact.metrics._leverage.parsing import parse_iso
from impact.metrics._leverage.types import (
    CHANGES_REQUESTED_WEIGHT,
    MAX_EXEMPLARS,
    NON_TRIVIAL_LOC_THRESHOLD,
    OTHER_REVIEW_WEIGHT,
    PR_URL_TEMPLATE,
    EngineerSignals,
    MetricComputationError,
    ReviewRecord,
)
from impact.metrics.contract import Exemplar


def load_reviews(
    conn: sqlite3.Connection, window: Window, engineers: set[str]
) -> dict[str, list[ReviewRecord]]:
    """Load reviews submitted by any engineer on PRs merged in the window."""
    query = """
        SELECT r.reviewer_login AS reviewer,
               r.pr_number AS pr_number,
               r.state AS state,
               r.submitted_at AS submitted_at,
               pr.title AS pr_title,
               pr.author_login AS pr_author,
               (pr.additions + pr.deletions) AS pr_loc
        FROM reviews r
        JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE pr.merged_at IS NOT NULL
          AND pr.merged_at >= ?
          AND pr.merged_at <= ?
    """
    try:
        rows = conn.execute(
            query, (window.start.isoformat(), window.end.isoformat())
        ).fetchall()
    except sqlite3.Error as exc:
        raise MetricComputationError(f"Failed to load reviews: {exc}") from exc

    by_reviewer: dict[str, list[ReviewRecord]] = {}
    for row in rows:
        reviewer = row["reviewer"]
        if reviewer not in engineers:
            continue
        by_reviewer.setdefault(reviewer, []).append(
            ReviewRecord(
                pr_number=int(row["pr_number"]),
                pr_title=row["pr_title"] or "",
                pr_author=row["pr_author"] or "",
                pr_loc=int(row["pr_loc"] or 0),
                state=(row["state"] or "").upper(),
                submitted_at=parse_iso(row["submitted_at"]),
            )
        )
    return by_reviewer


def load_author_commits_after(
    conn: sqlite3.Connection, window: Window
) -> dict[int, list[tuple[str, datetime]]]:
    """Return `{pr_number: [(actor, occurred_at), ...]}` for commit_pushed events."""
    query = """
        SELECT t.pr_number AS pr_number,
               t.actor_login AS actor,
               t.occurred_at AS occurred_at
        FROM pr_timeline_events t
        JOIN pull_requests pr ON pr.number = t.pr_number
        WHERE t.event_type = 'commit_pushed'
          AND pr.merged_at IS NOT NULL
          AND pr.merged_at >= ?
          AND pr.merged_at <= ?
    """
    try:
        rows = conn.execute(
            query, (window.start.isoformat(), window.end.isoformat())
        ).fetchall()
    except sqlite3.Error as exc:
        raise MetricComputationError(
            f"Failed to load timeline commit events: {exc}"
        ) from exc

    by_pr: dict[int, list[tuple[str, datetime]]] = {}
    for row in rows:
        pr_number = int(row["pr_number"])
        actor = row["actor"] or ""
        occurred = parse_iso(row["occurred_at"])
        by_pr.setdefault(pr_number, []).append((actor, occurred))
    return by_pr


def apply_review_signals(
    signal: EngineerSignals,
    reviews: list[ReviewRecord],
    author_commits: dict[int, list[tuple[str, datetime]]],
) -> None:
    """Fold review records into `signal` and attach top-3 key-review exemplars."""
    signal.reviews_given = len(reviews)
    reviewed_prs: set[int] = set()
    revised_prs: set[int] = set()
    exemplars_scored: list[tuple[int, Exemplar]] = []

    for review in reviews:
        if review.pr_loc >= NON_TRIVIAL_LOC_THRESHOLD:
            signal.reviews_weighted += _weight_for_state(review.state)
        reviewed_prs.add(review.pr_number)
        post_commits = _post_review_author_commits(review, author_commits)
        if post_commits > 0:
            revised_prs.add(review.pr_number)
        exemplars_scored.append((post_commits, _exemplar_for_review(review, post_commits)))

    signal.reviewed_prs = len(reviewed_prs)
    signal.revised_reviewed_prs = len(revised_prs)
    exemplars_scored.sort(key=lambda pair: pair[0], reverse=True)
    signal.exemplars = [ex for _, ex in exemplars_scored[:MAX_EXEMPLARS]]


def _weight_for_state(state: str) -> float:
    return CHANGES_REQUESTED_WEIGHT if state == "CHANGES_REQUESTED" else OTHER_REVIEW_WEIGHT


def _post_review_author_commits(
    review: ReviewRecord,
    author_commits: dict[int, list[tuple[str, datetime]]],
) -> int:
    """Count PR-author commits pushed after the reviewer's submission."""
    events = author_commits.get(review.pr_number, [])
    return sum(
        1
        for actor, occurred in events
        if actor == review.pr_author and occurred > review.submitted_at
    )


def _exemplar_for_review(review: ReviewRecord, post_commits: int) -> Exemplar:
    return Exemplar(
        kind="key_review",
        label=f"{review.pr_title} ({review.state})",
        url=PR_URL_TEMPLATE.format(number=review.pr_number),
        numbers={
            "pr_loc": review.pr_loc,
            "post_review_commits": post_commits,
        },
    )
