"""Revert-relationship detector.

Runs once after fetch completes, before metric computation. Scans `pull_requests`
and populates the `reverts` table with (revert_pr, reverted_pr) pairs.

A PR R is considered a revert of PR P if any of these rules match:

    1. `title_match`    — R.title matches ^Revert ["']<P.title>["']$ (case-insensitive)
    2. `body_reference` — R.body contains `#<P.number>` AND revert phrasing
                          (/revert|reverting|reverted/i)
    3. `timeline_cross_ref` — a timeline cross-reference event links R to P
                              with revert semantics (payload_json carries
                              'revert' or the linked PR is itself a revert
                              of P discovered via rule 1/2).

Further constraints applied to every rule:

    - Both R and P must have been merged (`is_merged = 1`, `merged_at` set).
    - R.merged_at must be within 30 days of P.merged_at AND R.merged_at > P.merged_at.
    - R is discarded if R.author == P.author AND (R.merged_at - P.merged_at) < 1 hour
      (self-amendments within the same dev session are not quality reverts).

Judgment and Blast Radius both consume the `reverts` table downstream.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from impact.config import Window

REVERT_WINDOW_DAYS = 30
SELF_AMENDMENT_MIN_GAP = timedelta(hours=1)
LOOKBACK_DAYS_FOR_REVERTED = 30  # same as REVERT_WINDOW_DAYS, reverted PR can predate window

# ^Revert "Some title" or ^Revert 'Some title' — quotes optional in the real world
# but we follow the brief exactly. Anchored at start; trailing suffixes (e.g. "(#123)")
# after the quoted title are allowed because squash-merge appends them.
TITLE_MATCH_REGEX = re.compile(
    r"""^\s*Revert\s+["'](?P<title>.+?)["']\s*(?:\(#\d+\))?\s*$""",
    re.IGNORECASE | re.DOTALL,
)

BODY_REVERT_PHRASE = re.compile(r"revert|reverting|reverted", re.IGNORECASE)
BODY_PR_REFERENCE = re.compile(r"#(\d+)")


class RevertDetectionError(Exception):
    """Raised when the detector cannot read from or write to the cache."""


@dataclass(frozen=True)
class _PRRow:
    """Lightweight PR view used during detection — avoids re-querying."""

    number: int
    author_login: str
    title: str
    body: str
    merged_at: datetime


def detect_reverts(conn: sqlite3.Connection, window: Window) -> int:
    """Identify revert relationships and populate the `reverts` table.

    Scans every PR merged within `window` looking for revert signals against
    any PR merged within `window` plus the 30-day lookback preceding it (so
    we catch reverts of PRs that merged right before the window opened).

    Args:
        conn: Open SQLite connection. Must have the `reverts` table present.
        window: Impact window. Revert-candidate PRs (R) must merge inside this window.

    Returns:
        Count of `(revert_pr, reverted_pr)` pairs inserted or replaced.

    Raises:
        RevertDetectionError: If reading PRs or writing `reverts` fails.
    """
    candidate_prs = _load_candidate_reverts(conn, window)
    if not candidate_prs:
        return 0

    reverted_universe = _load_reverted_universe(conn, window)
    title_index = _build_title_index(reverted_universe)

    pairs = _collect_pairs(conn, candidate_prs, reverted_universe, title_index)
    return _upsert_reverts(conn, pairs)


def _collect_pairs(
    conn: sqlite3.Connection,
    candidates: list[_PRRow],
    universe: dict[int, _PRRow],
    title_index: dict[str, list[_PRRow]],
) -> list[tuple[int, int, str]]:
    """Evaluate every candidate against every rule and dedupe by (R, P)."""
    seen: dict[tuple[int, int], str] = {}

    for revert_pr in candidates:
        matches = _match_candidate(conn, revert_pr, universe, title_index)
        for reverted_number, rule in matches:
            key = (revert_pr.number, reverted_number)
            # First-matched rule wins; preserve rule-priority order from _match_candidate.
            if key not in seen:
                seen[key] = rule

    return [(r, p, rule) for (r, p), rule in seen.items()]


def _match_candidate(
    conn: sqlite3.Connection,
    revert_pr: _PRRow,
    universe: dict[int, _PRRow],
    title_index: dict[str, list[_PRRow]],
) -> list[tuple[int, str]]:
    """Apply all three rules against a single candidate R. Returns (reverted#, rule)."""
    hits: list[tuple[int, str]] = []

    title_hit = _match_title(revert_pr, title_index)
    if title_hit is not None:
        hits.append((title_hit.number, "title_match"))

    for hit in _match_body(revert_pr, universe):
        hits.append((hit.number, "body_reference"))

    for hit in _match_timeline(conn, revert_pr, universe):
        hits.append((hit.number, "timeline_cross_ref"))

    return [hit for hit in hits if _passes_constraints(revert_pr, universe[hit[0]])]


def _match_title(
    revert_pr: _PRRow, title_index: dict[str, list[_PRRow]]
) -> _PRRow | None:
    """Rule 1: title matches ^Revert "<P.title>"$."""
    m = TITLE_MATCH_REGEX.match(revert_pr.title or "")
    if not m:
        return None

    extracted = m.group("title").strip().lower()
    candidates = title_index.get(extracted, [])
    if not candidates:
        return None

    # Prefer the most recently merged match (closest in time to R).
    return max(candidates, key=lambda pr: pr.merged_at)


def _match_body(revert_pr: _PRRow, universe: dict[int, _PRRow]) -> Iterable[_PRRow]:
    """Rule 2: body references a PR# AND body contains revert phrasing."""
    body = revert_pr.body or ""
    if not BODY_REVERT_PHRASE.search(body):
        return []

    referenced_numbers = {int(n) for n in BODY_PR_REFERENCE.findall(body)}
    return [universe[num] for num in referenced_numbers if num in universe]


def _match_timeline(
    conn: sqlite3.Connection,
    revert_pr: _PRRow,
    universe: dict[int, _PRRow],
) -> Iterable[_PRRow]:
    """Rule 3: cross_referenced timeline event with revert semantics."""
    try:
        rows = conn.execute(
            """
            SELECT payload_json
            FROM pr_timeline_events
            WHERE pr_number = ?
              AND event_type = 'cross_referenced'
            """,
            (revert_pr.number,),
        ).fetchall()
    except sqlite3.Error as exc:
        raise RevertDetectionError(
            f"Failed to read timeline for PR {revert_pr.number}: {exc}"
        ) from exc

    matches: list[_PRRow] = []
    for row in rows:
        referenced_number = _extract_timeline_reference(row["payload_json"])
        if referenced_number is None:
            continue
        if referenced_number not in universe:
            continue
        matches.append(universe[referenced_number])
    return matches


def _extract_timeline_reference(payload_json: str) -> int | None:
    """Parse a timeline payload, returning the referenced PR number if revert-flavored."""
    try:
        payload = json.loads(payload_json or "{}")
    except json.JSONDecodeError:
        return None

    if not isinstance(payload, dict):
        return None

    # Only treat it as a revert cross-ref if either an explicit revert flag is
    # set or the source text mentions revert phrasing.
    text = str(payload.get("source_text", "")) + " " + str(payload.get("note", ""))
    is_revert = bool(payload.get("is_revert")) or bool(BODY_REVERT_PHRASE.search(text))
    if not is_revert:
        return None

    ref = payload.get("referenced_pr_number") or payload.get("source_pr_number")
    try:
        return int(ref) if ref is not None else None
    except (TypeError, ValueError):
        return None


def _passes_constraints(revert_pr: _PRRow, reverted_pr: _PRRow) -> bool:
    """Enforce time-window and self-amendment rules after a rule matches."""
    if revert_pr.number == reverted_pr.number:
        return False

    delta = revert_pr.merged_at - reverted_pr.merged_at
    if delta <= timedelta(0):
        return False
    if delta > timedelta(days=REVERT_WINDOW_DAYS):
        return False
    if revert_pr.author_login == reverted_pr.author_login and delta < SELF_AMENDMENT_MIN_GAP:
        return False
    return True


def _build_title_index(universe: dict[int, _PRRow]) -> dict[str, list[_PRRow]]:
    """Bucket reverted-universe PRs by lowercased title for O(1) title-match lookup."""
    index: dict[str, list[_PRRow]] = {}
    for pr in universe.values():
        key = (pr.title or "").strip().lower()
        if not key:
            continue
        index.setdefault(key, []).append(pr)
    return index


def _load_candidate_reverts(conn: sqlite3.Connection, window: Window) -> list[_PRRow]:
    """Candidates (R) are merged PRs inside the impact window."""
    return _load_prs(
        conn,
        "merged_at >= ? AND merged_at <= ?",
        (window.start.isoformat(), window.end.isoformat()),
    )


def _load_reverted_universe(
    conn: sqlite3.Connection, window: Window
) -> dict[int, _PRRow]:
    """Reverted (P) candidates: anything merged from window.start - 30d through window.end."""
    lookback_start = window.start - timedelta(days=LOOKBACK_DAYS_FOR_REVERTED)
    rows = _load_prs(
        conn,
        "merged_at >= ? AND merged_at <= ?",
        (lookback_start.isoformat(), window.end.isoformat()),
    )
    return {pr.number: pr for pr in rows}


def _load_prs(
    conn: sqlite3.Connection, where: str, params: tuple
) -> list[_PRRow]:
    """Fetch merged PRs matching a WHERE clause. Silently skips unparseable dates."""
    query = f"""
        SELECT number, author_login, title, body, merged_at
        FROM pull_requests
        WHERE is_merged = 1
          AND merged_at IS NOT NULL
          AND {where}
    """
    try:
        rows = conn.execute(query, params).fetchall()
    except sqlite3.Error as exc:
        raise RevertDetectionError(f"Failed to load pull_requests: {exc}") from exc

    result: list[_PRRow] = []
    for row in rows:
        parsed = _parse_datetime(row["merged_at"])
        if parsed is None:
            continue
        result.append(
            _PRRow(
                number=int(row["number"]),
                author_login=row["author_login"] or "",
                title=row["title"] or "",
                body=row["body"] or "",
                merged_at=parsed,
            )
        )
    return result


def _parse_datetime(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp, tolerating trailing 'Z'."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _upsert_reverts(
    conn: sqlite3.Connection, pairs: list[tuple[int, int, str]]
) -> int:
    """Insert-or-replace every (R, P, rule) pair into `reverts`. Returns count written."""
    if not pairs:
        return 0

    try:
        conn.executemany(
            """
            INSERT OR REPLACE INTO reverts
              (revert_pr_number, reverted_pr_number, detected_via)
            VALUES (?, ?, ?)
            """,
            pairs,
        )
    except sqlite3.Error as exc:
        raise RevertDetectionError(f"Failed to upsert reverts: {exc}") from exc
    return len(pairs)
