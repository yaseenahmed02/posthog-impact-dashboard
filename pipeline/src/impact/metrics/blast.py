"""Blast Radius metric: the footprint of what an engineer ships.

Five sub-signals feed a single raw score — see :data:`FORMULA_STRING` for the
weighted combination. Each signal is documented inline on the helper that
computes it (``_compute_t_shape``, ``_count_clean_landed_refactors``, etc).
"""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import pstdev

from impact.config import REPO_FULL, Window, get_co_change_window
from impact.graph.co_change import build_co_change_graph, compute_centrality
from impact.metrics._blast_data import (
    PullRequestRow,
    load_files_by_pr,
    load_prs_by_author,
    load_reverted_pr_numbers,
)
from impact.metrics.contract import (
    EngineerMetricResult,
    Exemplar,
    MetricBundle,
    confidence_for_blast,
)

HOTFIX_WINDOW_DAYS = 14
LARGE_REFACTOR_LOC = 500
CROSS_CONSUMER_THRESHOLD = 3

FORMULA_STRING = (
    "0.35*log1p(centrality_weighted_loc) + 0.20*z(modal_subsystems) "
    "+ 0.20*t_shape_score + 0.15*log1p(cross_consumer_merges) "
    "+ 0.10*landed_clean_refactor_bonus"
)


@dataclass(frozen=True)
class _PrContribution:
    """Per-PR centrality-weighted contribution used to rank exemplars."""

    pr: PullRequestRow
    files: tuple[str, ...]
    mean_centrality: float

    @property
    def centrality_weighted_loc(self) -> float:
        return self.pr.loc * self.mean_centrality


@dataclass(frozen=True)
class _BlastContext:
    """Pre-computed signals shared across all engineers in a single compute pass.

    Bundling these once prevents per-engineer recomputation of co-change
    centralities and avoids threading ten arguments through ``_build_result``.
    """

    centrality: dict[str, float]
    prs_by_author: dict[str, list[PullRequestRow]]
    files_by_pr: dict[int, list[tuple[str, int, int]]]
    dir_loc_by_author: dict[str, dict[str, int]]
    file_author_counts: dict[str, set[str]]
    reverted_numbers: set[int]
    hotfix_numbers: set[int]
    modal_counts: dict[str, int]
    modal_mean: float
    modal_std: float


def compute(
    conn: sqlite3.Connection,
    window: Window,
    engineers: list[str],
    co_change_window: Window | None = None,
) -> MetricBundle:
    """Compute the Blast Radius metric bundle for ``engineers``.

    Args:
        conn: Open SQLite connection to the impact cache.
        window: Impact window (90 days) over which PRs are counted.
        engineers: GitHub logins to score. Engineers with no merged PRs in
            window still receive a zeroed result.
        co_change_window: Optional override for the co-change graph window
            (defaults to :func:`get_co_change_window`). Primarily a test hook.

    Returns:
        A :class:`MetricBundle` with one :class:`EngineerMetricResult` per login.
    """
    context = _build_context(conn, window, engineers, co_change_window)
    results = [_build_result(login, context) for login in engineers]
    return MetricBundle(
        metric_name="blast",
        computed_at=datetime.now(UTC),
        results=results,
        formula_string=FORMULA_STRING,
    )


def _build_context(
    conn: sqlite3.Connection,
    window: Window,
    engineers: list[str],
    co_change_window: Window | None,
) -> _BlastContext:
    """Load and precompute everything needed to score each engineer."""
    prs_by_author = load_prs_by_author(conn, window)
    files_by_pr = load_files_by_pr(conn, window)
    dir_loc_by_author = _compute_dir_loc_by_author(files_by_pr, prs_by_author)
    modal_counts = {eng: _count_modal_subsystems(eng, dir_loc_by_author) for eng in engineers}
    modal_mean, modal_std = _mean_std(modal_counts.values())
    return _BlastContext(
        centrality=_load_centrality(conn, co_change_window),
        prs_by_author=prs_by_author,
        files_by_pr=files_by_pr,
        dir_loc_by_author=dir_loc_by_author,
        file_author_counts=_count_authors_per_file(files_by_pr, prs_by_author),
        reverted_numbers=load_reverted_pr_numbers(conn),
        hotfix_numbers=_detect_hotfixed_pr_numbers(prs_by_author, files_by_pr),
        modal_counts=modal_counts,
        modal_mean=modal_mean,
        modal_std=modal_std,
    )


def _load_centrality(
    conn: sqlite3.Connection, co_change_window: Window | None
) -> dict[str, float]:
    """Centrality proxy: 90-day file-touch frequency normalized to [0, 1].

    Originally designed as PageRank on a 180-day co-change graph (see methodology), but
    pulling 180 days of per-commit file diffs costs 30+ minutes of REST calls. We fall
    back to counting distinct PRs that touched each file in the impact window and
    normalizing by the max, which correlates well with co-change centrality while
    running in milliseconds off the already-cached PR data.

    If commits are present in the cache we still prefer the real co-change graph.
    """
    has_commits = conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0] > 0
    if has_commits:
        graph = build_co_change_graph(conn, co_change_window or get_co_change_window())
        return compute_centrality(graph)

    return _file_touch_frequency_centrality(conn)


def _file_touch_frequency_centrality(conn: sqlite3.Connection) -> dict[str, float]:
    """Count distinct PRs per file in cache, normalize to [0, 1]."""
    rows = conn.execute(
        """
        SELECT path, COUNT(DISTINCT pr_number) AS n
        FROM pr_files
        GROUP BY path
        """
    ).fetchall()
    if not rows:
        return {}
    max_touches = max(int(r["n"]) for r in rows) or 1
    return {r["path"]: int(r["n"]) / max_touches for r in rows}


def _top_level_dir(path: str) -> str:
    """First path segment, or empty string for root-level / empty paths."""
    if not path:
        return ""
    segments = path.split("/", 1)
    return segments[0] if len(segments) > 1 else ""


def _compute_dir_loc_by_author(
    files_by_pr: dict[int, list[tuple[str, int, int]]],
    prs_by_author: dict[str, list[PullRequestRow]],
) -> dict[str, dict[str, int]]:
    """Return ``{top_level_dir: {author: total_loc}}`` for modal-author ranking."""
    dir_loc: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for author, prs in prs_by_author.items():
        for pr in prs:
            for path, adds, dels in files_by_pr.get(pr.number, []):
                directory = _top_level_dir(path)
                if not directory:
                    continue
                dir_loc[directory][author] += adds + dels
    return dir_loc


def _count_authors_per_file(
    files_by_pr: dict[int, list[tuple[str, int, int]]],
    prs_by_author: dict[str, list[PullRequestRow]],
) -> dict[str, set[str]]:
    """Return ``{file_path: {author, ...}}`` across all in-window PRs."""
    file_to_authors: dict[str, set[str]] = defaultdict(set)
    for author, prs in prs_by_author.items():
        for pr in prs:
            for path, _adds, _dels in files_by_pr.get(pr.number, []):
                file_to_authors[path].add(author)
    return file_to_authors


def _detect_hotfixed_pr_numbers(
    prs_by_author: dict[str, list[PullRequestRow]],
    files_by_pr: dict[int, list[tuple[str, int, int]]],
) -> set[int]:
    """Return PR numbers followed within 14 days by a fix-titled PR touching shared files."""
    all_prs = [pr for prs in prs_by_author.values() for pr in prs]
    hotfix_candidates = [pr for pr in all_prs if _is_hotfix_title(pr.title)]
    hotfixed: set[int] = set()
    for pr in all_prs:
        if _has_subsequent_hotfix(pr, files_by_pr, hotfix_candidates):
            hotfixed.add(pr.number)
    return hotfixed


def _is_hotfix_title(title: str) -> bool:
    """True if ``title`` suggests a fix-up PR (hotfix or fix)."""
    lowered = title.lower()
    return "hotfix" in lowered or "fix" in lowered


def _has_subsequent_hotfix(
    original: PullRequestRow,
    files_by_pr: dict[int, list[tuple[str, int, int]]],
    candidates: Iterable[PullRequestRow],
) -> bool:
    """True when a candidate hotfix within 14 days touches a file from ``original``."""
    original_paths = {path for path, *_rest in files_by_pr.get(original.number, [])}
    if not original_paths:
        return False
    cutoff = original.merged_at + timedelta(days=HOTFIX_WINDOW_DAYS)
    for candidate in candidates:
        if candidate.number == original.number:
            continue
        if candidate.merged_at <= original.merged_at or candidate.merged_at > cutoff:
            continue
        candidate_paths = {path for path, *_rest in files_by_pr.get(candidate.number, [])}
        if original_paths & candidate_paths:
            return True
    return False


def _count_modal_subsystems(
    login: str, dir_loc_by_author: dict[str, dict[str, int]]
) -> int:
    """Count top-level directories where ``login`` is the #1 or #2 author by LOC."""
    count = 0
    for author_loc in dir_loc_by_author.values():
        if login not in author_loc:
            continue
        ranked = sorted(author_loc.items(), key=lambda item: (-item[1], item[0]))
        top_two = [author for author, _loc in ranked[:2]]
        if login in top_two:
            count += 1
    return count


def _compute_centrality_contributions(
    prs: list[PullRequestRow],
    files_by_pr: dict[int, list[tuple[str, int, int]]],
    centrality: dict[str, float],
) -> list[_PrContribution]:
    """Per-PR contributions sorted by centrality-weighted LOC desc (for exemplars)."""
    contributions: list[_PrContribution] = []
    for pr in prs:
        file_tuples = files_by_pr.get(pr.number, [])
        paths = tuple(path for path, *_rest in file_tuples)
        if not paths:
            contributions.append(_PrContribution(pr=pr, files=(), mean_centrality=0.0))
            continue
        scores = [centrality.get(path, 0.0) for path in paths]
        mean_c = sum(scores) / len(scores)
        contributions.append(_PrContribution(pr=pr, files=paths, mean_centrality=mean_c))
    contributions.sort(key=lambda c: c.centrality_weighted_loc, reverse=True)
    return contributions


def _compute_t_shape(
    login: str,
    prs: list[PullRequestRow],
    files_by_pr: dict[int, list[tuple[str, int, int]]],
    dir_loc_by_author: dict[str, dict[str, int]],
) -> float:
    """Return the T-shape score for ``login``.

    ``sum_d (your_loc_in_d / total_loc_in_d) * log1p(distinct_files_in_d)``.
    Rewards depth (authorship share) weighted by breadth (log-file count).
    """
    files_per_dir: dict[str, set[str]] = defaultdict(set)
    for pr in prs:
        for path, _adds, _dels in files_by_pr.get(pr.number, []):
            directory = _top_level_dir(path)
            if directory:
                files_per_dir[directory].add(path)

    total = 0.0
    for directory, files in files_per_dir.items():
        per_author = dir_loc_by_author.get(directory, {})
        total_loc = sum(per_author.values())
        if total_loc <= 0:
            continue
        share = per_author.get(login, 0) / total_loc
        total += share * math.log1p(len(files))
    return total


def _count_cross_consumer_files(
    login: str,
    prs: list[PullRequestRow],
    files_by_pr: dict[int, list[tuple[str, int, int]]],
    file_author_counts: dict[str, set[str]],
) -> int:
    """Count distinct files ``login`` touched that also have >=3 other authors."""
    touched: set[str] = set()
    for pr in prs:
        for path, *_rest in files_by_pr.get(pr.number, []):
            touched.add(path)
    hits = 0
    for path in touched:
        other_authors = file_author_counts.get(path, set()) - {login}
        if len(other_authors) >= CROSS_CONSUMER_THRESHOLD:
            hits += 1
    return hits


def _count_clean_landed_refactors(
    prs: list[PullRequestRow],
    reverted_numbers: set[int],
    hotfix_numbers: set[int],
) -> int:
    """Count >=500 LOC PRs that weren't reverted and weren't hotfixed within 14 days."""
    return sum(
        1
        for pr in prs
        if pr.loc >= LARGE_REFACTOR_LOC
        and pr.number not in reverted_numbers
        and pr.number not in hotfix_numbers
    )


def _mean_std(values: Iterable[int]) -> tuple[float, float]:
    """Population mean and stdev; stdev is 0 for length <= 1."""
    as_list = list(values)
    if not as_list:
        return 0.0, 0.0
    mean_val = sum(as_list) / len(as_list)
    std_val = pstdev(as_list) if len(as_list) > 1 else 0.0
    return mean_val, std_val


def _zscore(value: float, mean_val: float, std_val: float) -> float:
    """Return ``(value - mean) / std``, or 0 when std is 0."""
    if std_val <= 0.0:
        return 0.0
    return (value - mean_val) / std_val


def _build_result(login: str, ctx: _BlastContext) -> EngineerMetricResult:
    """Assemble one :class:`EngineerMetricResult` for ``login`` using ``ctx``."""
    prs = ctx.prs_by_author.get(login, [])
    contributions = _compute_centrality_contributions(prs, ctx.files_by_pr, ctx.centrality)
    cwl = sum(c.centrality_weighted_loc for c in contributions)
    t_shape = _compute_t_shape(login, prs, ctx.files_by_pr, ctx.dir_loc_by_author)
    cross_consumer = _count_cross_consumer_files(login, prs, ctx.files_by_pr, ctx.file_author_counts)
    clean_refactors = _count_clean_landed_refactors(prs, ctx.reverted_numbers, ctx.hotfix_numbers)
    modal_count = ctx.modal_counts.get(login, 0)

    raw = (
        0.35 * math.log1p(cwl)
        + 0.20 * _zscore(modal_count, ctx.modal_mean, ctx.modal_std)
        + 0.20 * t_shape
        + 0.15 * math.log1p(cross_consumer)
        + 0.10 * clean_refactors
    )
    signals = {
        "centrality_weighted_loc": round(cwl, 4),
        "modal_subsystems": modal_count,
        "t_shape_score": round(t_shape, 4),
        "cross_consumer_merges": cross_consumer,
        "landed_clean_refactor_bonus": clean_refactors,
        "merged_prs": len(prs),
    }
    return EngineerMetricResult(
        login=login,
        raw_score=raw,
        signals=signals,
        exemplars=_build_exemplars(contributions),
        confidence=confidence_for_blast(len(prs)),
    )


def _build_exemplars(contributions: list[_PrContribution]) -> list[Exemplar]:
    """Top 3 PRs by centrality-weighted LOC as ``signature_pr`` exemplars."""
    exemplars: list[Exemplar] = []
    for contribution in contributions[:3]:
        if contribution.centrality_weighted_loc <= 0.0:
            continue
        pr = contribution.pr
        exemplars.append(
            Exemplar(
                kind="signature_pr",
                label=pr.title[:80],
                url=f"https://github.com/{REPO_FULL}/pull/{pr.number}",
                numbers={
                    "additions": pr.additions,
                    "deletions": pr.deletions,
                    "mean_centrality": round(contribution.mean_centrality, 4),
                    "files_touched": len(contribution.files),
                },
            )
        )
    return exemplars
