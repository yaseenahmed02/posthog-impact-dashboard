"""Judgment metric — does your work stay shipped?

Per the plan, Judgment measures three observable signals and combines them:

    judgment_raw = 0.55 * (1 - revert_rate)
                 + 0.30 * first_approval_rate
                 - 0.15 * hotfix_penalty_normalized

Sub-signals:
    revert_rate               reverts_against_you / your_merged_prs  (0 if denom = 0)
    first_approval_rate       fraction of merged PRs with no CHANGES_REQUESTED review
                              (neutral 0.5 if the engineer had 0 reviewed PRs)
    hotfix_penalty_normalized count of merged 'fix/hotfix/bug/bugfix' PRs that touch a
                              file the engineer also modified in a PR merged in the
                              previous 14 days, normalized by merged PR count.

Insufficient-sample rule: engineers with < 3 merged PRs are returned with
raw_score = 0.5, confidence = INSUFFICIENT, and a single 'insufficient_sample'
exemplar — they are not excluded from the cohort.

The v2 line-survival signal (git-blame-based) is intentionally deferred — see
the plan section "Judgment" for the justification.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from impact.config import REPO_FULL, Window
from impact.fetch.revert_detector import _parse_datetime  # shared util
from impact.metrics.contract import (
    Confidence,
    EngineerMetricResult,
    Exemplar,
    MetricBundle,
    confidence_for_judgment,
)

INSUFFICIENT_SAMPLE_THRESHOLD = 3
NEUTRAL_RAW_SCORE = 0.5
NEUTRAL_FIRST_APPROVAL_RATE = 0.5
HOTFIX_LOOKBACK_DAYS = 14

WEIGHT_REVERT = 0.55
WEIGHT_FIRST_APPROVAL = 0.30
WEIGHT_HOTFIX_PENALTY = 0.15

HOTFIX_TITLE_REGEX = re.compile(r"\bfix:|\bbug:|\bhotfix\b|\bbugfix\b", re.IGNORECASE)

FORMULA_STRING = (
    "judgment_raw = 0.55 * (1 - revert_rate) "
    "+ 0.30 * first_approval_rate "
    "- 0.15 * hotfix_penalty_normalized"
)


@dataclass(frozen=True)
class _MergedPR:
    number: int
    title: str
    merged_at: datetime


@dataclass
class _EngineerJudgmentData:
    """All derived numbers we need to score one engineer."""

    login: str
    merged_prs: list[_MergedPR]
    reverts_against: list[tuple[int, int]]  # (reverted_pr, days_until_reverted)
    prs_with_changes_requested: set[int]
    hotfix_pr_numbers: list[int]


def compute(
    conn: sqlite3.Connection,
    window: Window,
    engineers: list[str],
) -> MetricBundle:
    """Compute Judgment scores for every engineer in the provided list.

    Args:
        conn: Open SQLite connection to the impact cache.
        window: Impact window; PRs merged in this range are counted.
        engineers: GitHub logins to score. Order is preserved in the output.

    Returns:
        MetricBundle with metric_name='judgment' and one `EngineerMetricResult`
        per engineer. Engineers with < 3 merged PRs get a neutral score and a
        single 'insufficient_sample' exemplar.

    Raises:
        sqlite3.Error: If cache reads fail (bubbles up with context).
    """
    computed_at = datetime.now(UTC)
    results = [_score_engineer(conn, window, login) for login in engineers]
    return MetricBundle(
        metric_name="judgment",
        computed_at=computed_at,
        results=results,
        formula_string=FORMULA_STRING,
    )


def _score_engineer(
    conn: sqlite3.Connection, window: Window, login: str
) -> EngineerMetricResult:
    """Score a single engineer, gating on the insufficient-sample threshold."""
    data = _gather_engineer_data(conn, window, login)

    if len(data.merged_prs) < INSUFFICIENT_SAMPLE_THRESHOLD:
        return _build_insufficient_result(data)

    revert_rate = _compute_revert_rate(data)
    first_approval_rate = _compute_first_approval_rate(data)
    hotfix_penalty = _compute_hotfix_penalty_normalized(data)

    raw_score = (
        WEIGHT_REVERT * (1.0 - revert_rate)
        + WEIGHT_FIRST_APPROVAL * first_approval_rate
        - WEIGHT_HOTFIX_PENALTY * hotfix_penalty
    )

    signals = {
        "merged_prs": len(data.merged_prs),
        "reverts_against": len(data.reverts_against),
        "revert_rate": round(revert_rate, 4),
        "first_approval_rate": round(first_approval_rate, 4),
        "hotfix_penalty_normalized": round(hotfix_penalty, 4),
        "hotfix_prs_against_own_recent_work": len(data.hotfix_pr_numbers),
    }

    return EngineerMetricResult(
        login=data.login,
        raw_score=round(raw_score, 4),
        signals=signals,
        exemplars=_build_exemplars(conn, data, hotfix_penalty),
        confidence=confidence_for_judgment(len(data.merged_prs)),
    )


def _build_insufficient_result(data: _EngineerJudgmentData) -> EngineerMetricResult:
    """Return a neutral result for engineers below the sample threshold."""
    signals = {
        "merged_prs": len(data.merged_prs),
        "reverts_against": 0,
        "revert_rate": 0.0,
        "first_approval_rate": NEUTRAL_FIRST_APPROVAL_RATE,
        "hotfix_penalty_normalized": 0.0,
        "hotfix_prs_against_own_recent_work": 0,
    }
    exemplars = [
        Exemplar(
            kind="insufficient_sample",
            label=f"neutral score: only {len(data.merged_prs)} merged PRs in window",
            numbers={"merged_prs": len(data.merged_prs)},
        )
    ]
    return EngineerMetricResult(
        login=data.login,
        raw_score=NEUTRAL_RAW_SCORE,
        signals=signals,
        exemplars=exemplars,
        confidence=Confidence.INSUFFICIENT,
    )


def _compute_revert_rate(data: _EngineerJudgmentData) -> float:
    if not data.merged_prs:
        return 0.0
    return len(data.reverts_against) / len(data.merged_prs)


def _compute_first_approval_rate(data: _EngineerJudgmentData) -> float:
    """Fraction of merged PRs where no review had CHANGES_REQUESTED.

    Per the brief, denominator is "of merged PRs" — a PR with zero reviews vacuously
    has no CHANGES_REQUESTED and counts toward the numerator. The neutral-0.5 guard
    only triggers when the engineer has zero merged PRs at all (handled upstream by
    the insufficient-sample branch).
    """
    if not data.merged_prs:
        return NEUTRAL_FIRST_APPROVAL_RATE
    merged_numbers = {pr.number for pr in data.merged_prs}
    dirty_count = len(data.prs_with_changes_requested & merged_numbers)
    return (len(merged_numbers) - dirty_count) / len(merged_numbers)


def _compute_hotfix_penalty_normalized(data: _EngineerJudgmentData) -> float:
    if not data.merged_prs:
        return 0.0
    return len(data.hotfix_pr_numbers) / len(data.merged_prs)


def _build_exemplars(
    conn: sqlite3.Connection,
    data: _EngineerJudgmentData,
    hotfix_penalty: float,
) -> list[Exemplar]:
    """Assemble up to 3 exemplars: clean streak, revert, hotfix."""
    exemplars: list[Exemplar] = []

    streak = _find_clean_streak(data)
    if streak > 0:
        exemplars.append(
            Exemplar(
                kind="clean_streak",
                label=f"{streak} merged PRs without request-changes",
                numbers={"streak_length": streak},
            )
        )

    if data.reverts_against:
        exemplars.append(_build_revert_exemplar(data))

    if hotfix_penalty > 0 and data.hotfix_pr_numbers:
        hotfix_exemplar = _build_hotfix_exemplar(conn, data.hotfix_pr_numbers[0])
        if hotfix_exemplar is not None:
            exemplars.append(hotfix_exemplar)

    return exemplars[:3]


def _find_clean_streak(data: _EngineerJudgmentData) -> int:
    """Longest trailing run of merged PRs with no CHANGES_REQUESTED and no revert.

    PRs are sorted newest-first; we walk until we hit a "dirty" PR. This matches the
    brief's "most recent streak of merged PRs in window with 0 CHANGES_REQUESTED reviews
    and not reverted."
    """
    reverted_numbers = {pr for pr, _ in data.reverts_against}
    streak = 0
    for pr in sorted(data.merged_prs, key=lambda p: p.merged_at, reverse=True):
        if pr.number in data.prs_with_changes_requested:
            break
        if pr.number in reverted_numbers:
            break
        streak += 1
    return streak


def _build_revert_exemplar(data: _EngineerJudgmentData) -> Exemplar:
    """Most recent revert against the engineer — carries days-until-reverted."""
    reverted_number, days_until_reverted = min(
        data.reverts_against, key=lambda pair: pair[1]
    )
    reverted_pr = next(
        (pr for pr in data.merged_prs if pr.number == reverted_number), None
    )
    title = reverted_pr.title if reverted_pr else f"PR #{reverted_number}"
    return Exemplar(
        kind="reverted_pr",
        label=title,
        url=f"https://github.com/{REPO_FULL}/pull/{reverted_number}",
        numbers={"days_until_reverted": days_until_reverted},
    )


def _build_hotfix_exemplar(
    conn: sqlite3.Connection, pr_number: int
) -> Exemplar | None:
    """Return a hotfix-chain exemplar for the first flagged hotfix PR."""
    try:
        row = conn.execute(
            "SELECT title FROM pull_requests WHERE number = ?",
            (pr_number,),
        ).fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    return Exemplar(
        kind="hotfix_chain",
        label=row["title"] or f"PR #{pr_number}",
        url=f"https://github.com/{REPO_FULL}/pull/{pr_number}",
        numbers={"pr_number": pr_number},
    )


def _gather_engineer_data(
    conn: sqlite3.Connection, window: Window, login: str
) -> _EngineerJudgmentData:
    """Single-pass gather of all per-engineer inputs Judgment needs."""
    merged_prs = _load_engineer_merged_prs(conn, window, login)
    merged_numbers = {pr.number for pr in merged_prs}

    reverts_against = _load_reverts_against(conn, merged_numbers, merged_prs)
    changes_requested = _load_prs_with_changes_requested(conn, merged_numbers)
    hotfix_pr_numbers = _detect_hotfix_chain_prs(conn, login, merged_prs)

    return _EngineerJudgmentData(
        login=login,
        merged_prs=merged_prs,
        reverts_against=reverts_against,
        prs_with_changes_requested=changes_requested,
        hotfix_pr_numbers=hotfix_pr_numbers,
    )


def _load_engineer_merged_prs(
    conn: sqlite3.Connection, window: Window, login: str
) -> list[_MergedPR]:
    rows = conn.execute(
        """
        SELECT number, title, merged_at
        FROM pull_requests
        WHERE author_login = ?
          AND is_merged = 1
          AND merged_at IS NOT NULL
          AND merged_at >= ?
          AND merged_at <= ?
        ORDER BY merged_at ASC
        """,
        (login, window.start.isoformat(), window.end.isoformat()),
    ).fetchall()

    result: list[_MergedPR] = []
    for row in rows:
        parsed = _parse_datetime(row["merged_at"])
        if parsed is None:
            continue
        result.append(
            _MergedPR(number=int(row["number"]), title=row["title"] or "", merged_at=parsed)
        )
    return result


def _load_reverts_against(
    conn: sqlite3.Connection,
    merged_numbers: set[int],
    merged_prs: list[_MergedPR],
) -> list[tuple[int, int]]:
    """Return (reverted_pr_number, days_until_reverted) for each revert against login."""
    if not merged_numbers:
        return []

    placeholders = ",".join("?" for _ in merged_numbers)
    rows = conn.execute(
        f"""
        SELECT r.reverted_pr_number AS reverted,
               rev_pr.merged_at     AS revert_merged_at
        FROM reverts r
        JOIN pull_requests rev_pr ON rev_pr.number = r.revert_pr_number
        WHERE r.reverted_pr_number IN ({placeholders})
          AND rev_pr.merged_at IS NOT NULL
        """,
        tuple(merged_numbers),
    ).fetchall()

    merged_at_by_number = {pr.number: pr.merged_at for pr in merged_prs}
    result: list[tuple[int, int]] = []
    for row in rows:
        reverted = int(row["reverted"])
        revert_merged_at = _parse_datetime(row["revert_merged_at"])
        if revert_merged_at is None or reverted not in merged_at_by_number:
            continue
        days = max(0, (revert_merged_at - merged_at_by_number[reverted]).days)
        result.append((reverted, days))
    return result


def _load_prs_with_changes_requested(
    conn: sqlite3.Connection, merged_numbers: set[int]
) -> set[int]:
    """Return PR numbers (from merged_numbers) with at least one CHANGES_REQUESTED review."""
    if not merged_numbers:
        return set()

    placeholders = ",".join("?" for _ in merged_numbers)
    query = f"""
        SELECT DISTINCT pr_number
        FROM reviews
        WHERE pr_number IN ({placeholders})
          AND state = ?
    """
    rows = conn.execute(query, (*merged_numbers, "CHANGES_REQUESTED")).fetchall()
    return {int(r["pr_number"]) for r in rows}


def _detect_hotfix_chain_prs(
    conn: sqlite3.Connection, login: str, merged_prs: list[_MergedPR]
) -> list[int]:
    """Find hotfix PRs by the engineer that touch files from their recent prior PRs.

    A PR qualifies if:
      - Its title matches HOTFIX_TITLE_REGEX.
      - It touches at least one file also modified by the same author in a
        PR merged within the previous HOTFIX_LOOKBACK_DAYS.
    """
    hotfix_candidates = [pr for pr in merged_prs if HOTFIX_TITLE_REGEX.search(pr.title)]
    if not hotfix_candidates:
        return []

    file_timeline = _load_authored_file_timeline(conn, login, merged_prs)
    return list(_iter_hotfix_chain(hotfix_candidates, file_timeline))


def _iter_hotfix_chain(
    hotfix_candidates: list[_MergedPR],
    file_timeline: dict[str, list[tuple[int, datetime]]],
) -> Iterable[int]:
    """Yield PR numbers whose files overlap with the engineer's prior 14-day window."""
    for pr in hotfix_candidates:
        overlap = False
        hotfix_files = [f for f, touches in file_timeline.items() if _pr_touched_file(pr.number, touches)]
        for path in hotfix_files:
            for prior_pr_number, prior_merged_at in file_timeline[path]:
                if prior_pr_number == pr.number:
                    continue
                delta = pr.merged_at - prior_merged_at
                if timedelta(0) < delta <= timedelta(days=HOTFIX_LOOKBACK_DAYS):
                    overlap = True
                    break
            if overlap:
                break
        if overlap:
            yield pr.number


def _pr_touched_file(pr_number: int, touches: list[tuple[int, datetime]]) -> bool:
    return any(num == pr_number for num, _ in touches)


def _load_authored_file_timeline(
    conn: sqlite3.Connection, login: str, merged_prs: list[_MergedPR]
) -> dict[str, list[tuple[int, datetime]]]:
    """Map file path -> list of (pr_number, merged_at) for the engineer's merged PRs."""
    if not merged_prs:
        return {}

    merged_numbers = {pr.number for pr in merged_prs}
    placeholders = ",".join("?" for _ in merged_numbers)
    rows = conn.execute(
        f"""
        SELECT pr_number, path
        FROM pr_files
        WHERE pr_number IN ({placeholders})
        """,
        tuple(merged_numbers),
    ).fetchall()

    merged_at_by_number = {pr.number: pr.merged_at for pr in merged_prs}
    timeline: dict[str, list[tuple[int, datetime]]] = {}
    for row in rows:
        pr_number = int(row["pr_number"])
        merged_at = merged_at_by_number.get(pr_number)
        if merged_at is None:
            continue
        timeline.setdefault(row["path"], []).append((pr_number, merged_at))
    return timeline
