"""Tests for the Leverage metric and the shared review-graph module.

Fixture scenario (reused across tests):
    Engineers: alice, bob, carol, dave
    PRs (10 total, all merged inside the window):
        - alice authors #101..#104 (one big file-X edit, a few smaller ones)
        - bob authors #201, #202 (touches file-Y)
        - carol authors #301, #302
        - dave authors #401, #402
    Review patterns:
        - alice reviews every non-alice PR (6 reviews; some trigger post-review commits)
        - bob is reviewed by everyone but reviews nothing (zero reviews -> INSUFFICIENT)
        - carol only APPROVES (no CHANGES_REQUESTED weighting)
        - dave only CHANGES_REQUESTED (double-weighted)

The main-thread audit expects reviewer-of-all to top `reviews_weighted`, an
engineer whose reviews cause author commits to top `review_revision_ratio`, and
the reviewer-of-nothing to carry INSUFFICIENT confidence.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import networkx as nx
import pytest

from impact.config import Window
from impact.graph.review_graph import build_review_graph, compute_pagerank
from impact.metrics import leverage
from impact.metrics.contract import Confidence

WINDOW_END = datetime(2026, 4, 19, tzinfo=UTC)
WINDOW_START = WINDOW_END - timedelta(days=90)
WINDOW = Window(start=WINDOW_START, end=WINDOW_END)

ENGINEERS = ["alice", "bob", "carol", "dave"]


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _insert_pr(
    conn: sqlite3.Connection,
    number: int,
    author: str,
    merged_at: datetime,
    title: str = "",
    body: str = "",
    additions: int = 60,
    deletions: int = 0,
) -> None:
    conn.execute(
        """
        INSERT INTO pull_requests
            (number, author_login, title, body, created_at, merged_at, closed_at,
             additions, deletions, changed_files, base_ref, head_ref, is_merged,
             labels_json, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'main', 'feat', 1, '[]', ?)
        """,
        (
            number,
            author,
            title or f"PR #{number}",
            body,
            _iso(merged_at - timedelta(days=1)),
            _iso(merged_at),
            _iso(merged_at),
            additions,
            deletions,
            _iso(WINDOW_END),
        ),
    )


def _insert_pr_file(
    conn: sqlite3.Connection, pr_number: int, path: str
) -> None:
    conn.execute(
        """
        INSERT INTO pr_files (pr_number, path, additions, deletions, change_type)
        VALUES (?, ?, 10, 5, 'modified')
        """,
        (pr_number, path),
    )


def _insert_review(
    conn: sqlite3.Connection,
    pr_number: int,
    reviewer: str,
    state: str,
    submitted_at: datetime,
) -> None:
    conn.execute(
        """
        INSERT INTO reviews (pr_number, reviewer_login, state, submitted_at, body)
        VALUES (?, ?, ?, ?, '')
        """,
        (pr_number, reviewer, state, _iso(submitted_at)),
    )


def _insert_commit_pushed(
    conn: sqlite3.Connection,
    pr_number: int,
    actor: str,
    occurred_at: datetime,
) -> None:
    conn.execute(
        """
        INSERT INTO pr_timeline_events
            (pr_number, event_type, actor_login, occurred_at, payload_json)
        VALUES (?, 'commit_pushed', ?, ?, '{}')
        """,
        (pr_number, actor, _iso(occurred_at)),
    )


@pytest.fixture()
def populated_cache(cache_conn: sqlite3.Connection) -> sqlite3.Connection:
    """Cache with 4 engineers, 10 PRs, and a mix of review patterns."""
    base = WINDOW_START + timedelta(days=10)

    author_prs = {
        "alice": [101, 102, 103, 104],
        "bob": [201, 202],
        "carol": [301, 302],
        "dave": [401, 402],
    }
    all_prs: list[int] = []
    for author, numbers in author_prs.items():
        for offset, number in enumerate(numbers):
            merged = base + timedelta(days=number % 30 + offset)
            _insert_pr(cache_conn, number, author, merged, title=f"{author} change #{number}")
            all_prs.append(number)

    # Alice's PR #101 touches file-X; two other authors also touch file-X later in window.
    _insert_pr_file(cache_conn, 101, "frontend/shared.ts")
    _insert_pr_file(cache_conn, 201, "frontend/shared.ts")
    _insert_pr_file(cache_conn, 301, "frontend/shared.ts")

    _populate_reviews(cache_conn, all_prs)
    _populate_citations(cache_conn)
    return cache_conn


def _populate_reviews(conn: sqlite3.Connection, all_prs: list[int]) -> None:
    """Wire up the four review patterns described in the module docstring."""
    review_time = WINDOW_START + timedelta(days=15)

    # alice reviews every non-alice PR, CHANGES_REQUESTED on two so downstream
    # commits are possible; post-review author commits occur for #201 and #301
    # (so alice's review_revision_ratio = 2 / 6).
    for pr_number in all_prs:
        if pr_number < 200:
            continue
        state = "CHANGES_REQUESTED" if pr_number in {201, 301} else "APPROVED"
        submitted = review_time + timedelta(hours=pr_number)
        _insert_review(conn, pr_number, "alice", state, submitted)
        if pr_number in {201, 301}:
            author = "bob" if pr_number == 201 else "carol"
            _insert_commit_pushed(conn, pr_number, author, submitted + timedelta(hours=1))

    # carol reviews PRs #101 and #104, APPROVED only.
    _insert_review(conn, 101, "carol", "APPROVED", review_time + timedelta(days=1))
    _insert_review(conn, 104, "carol", "APPROVED", review_time + timedelta(days=2))

    # dave reviews PR #102 with CHANGES_REQUESTED (double-weighted).
    _insert_review(conn, 102, "dave", "CHANGES_REQUESTED", review_time + timedelta(days=3))

    # bob reviews nothing -> INSUFFICIENT confidence.


def _populate_citations(conn: sqlite3.Connection) -> None:
    """Bob's PR #201 body references alice's PR #101 via `#101`."""
    conn.execute(
        "UPDATE pull_requests SET body = ? WHERE number = ?",
        ("Building on #101, this adds caching.", 201),
    )


# ---------------------------------------------------------------------------
# Leverage tests
# ---------------------------------------------------------------------------


def test_compute_returns_one_result_per_engineer(populated_cache: sqlite3.Connection) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, ENGINEERS)

    assert [r.login for r in bundle.results] == ENGINEERS


def test_reviewer_of_everyone_tops_reviews_weighted(
    populated_cache: sqlite3.Connection,
) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, ENGINEERS)
    weighted = {r.login: r.signals["reviews_weighted"] for r in bundle.results}

    # alice reviews 6 non-alice PRs (all >=50 LOC); 2 CHANGES_REQUESTED -> 2*2 + 4*1 = 8.
    assert weighted["alice"] == pytest.approx(8.0)
    assert weighted["alice"] > weighted["carol"]
    assert weighted["alice"] > weighted["dave"]


def test_zero_reviews_engineer_marked_insufficient(
    populated_cache: sqlite3.Connection,
) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, ENGINEERS)
    bob = _result_for(bundle, "bob")

    assert bob.signals["reviews_given"] == 0
    assert bob.confidence == Confidence.INSUFFICIENT
    assert bob.raw_score == 0.0


def test_review_revision_ratio_ranks_reviewers_whose_reviews_trigger_commits(
    populated_cache: sqlite3.Connection,
) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, ENGINEERS)
    ratios = {r.login: r.signals["review_revision_ratio"] for r in bundle.results}

    # alice: 2/6 of her reviewed PRs had a post-review author commit.
    assert ratios["alice"] == pytest.approx(2 / 6)
    # carol, dave: no post-review commits on their reviewed PRs.
    assert ratios["carol"] == 0.0
    assert ratios["dave"] == 0.0


def test_zero_reviews_engineer_still_present_in_results(
    populated_cache: sqlite3.Connection,
) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, ENGINEERS)

    assert any(r.login == "bob" for r in bundle.results)


def test_downstream_merges_cap_per_file(cache_conn: sqlite3.Connection) -> None:
    # alice touches file-Z; then 20 other-authored PRs merged within 30 days touch file-Z.
    alice_merged = WINDOW_START + timedelta(days=5)
    _insert_pr(cache_conn, 900, "alice", alice_merged, additions=60)
    _insert_pr_file(cache_conn, 900, "backend/hot.py")

    for i in range(20):
        other_number = 1000 + i
        merged = alice_merged + timedelta(days=i + 1)  # all within 30 days
        _insert_pr(cache_conn, other_number, f"eve{i}", merged, additions=10)
        _insert_pr_file(cache_conn, other_number, "backend/hot.py")

    # alice also needs at least one review so she's in the scoring cohort.
    _insert_review(cache_conn, 1000, "alice", "APPROVED", alice_merged + timedelta(days=2))

    bundle = leverage.compute(cache_conn, WINDOW, ["alice"])
    alice = _result_for(bundle, "alice")

    # 20 downstream merges on one file must be capped at 10.
    assert alice.signals["downstream_merges"] == 10


def test_citations_counts_cross_author_pr_body_references(
    populated_cache: sqlite3.Connection,
) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, ENGINEERS)
    alice = _result_for(bundle, "alice")

    # Only bob's #201 cites alice's #101; cross-author; count = 1.
    assert alice.signals["citations"] == 1


def test_compute_with_empty_engineer_list_returns_empty_bundle(
    populated_cache: sqlite3.Connection,
) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, [])

    assert bundle.results == []
    assert bundle.metric_name == "leverage"


def test_exemplars_are_capped_at_three(populated_cache: sqlite3.Connection) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, ENGINEERS)
    alice = _result_for(bundle, "alice")

    assert len(alice.exemplars) <= 3
    assert all(ex.kind == "key_review" for ex in alice.exemplars)
    assert all(ex.url.startswith("https://github.com/PostHog/posthog/pull/") for ex in alice.exemplars)


def test_exemplar_numbers_include_loc_and_post_review_commits(
    populated_cache: sqlite3.Connection,
) -> None:
    bundle = leverage.compute(populated_cache, WINDOW, ENGINEERS)
    alice = _result_for(bundle, "alice")

    assert alice.exemplars, "alice should have at least one exemplar"
    for ex in alice.exemplars:
        assert "pr_loc" in ex.numbers
        assert "post_review_commits" in ex.numbers


# ---------------------------------------------------------------------------
# Review-graph tests
# ---------------------------------------------------------------------------


def test_build_review_graph_respects_window(populated_cache: sqlite3.Connection) -> None:
    graph = build_review_graph(populated_cache, WINDOW)

    # alice reviewed every non-alice PR -> outbound edges to bob, carol, dave.
    assert set(graph.successors("alice")) == {"bob", "carol", "dave"}
    # bob reviewed nothing.
    assert list(graph.successors("bob")) == []


def test_build_review_graph_excludes_prs_merged_outside_window(
    cache_conn: sqlite3.Connection,
) -> None:
    # One PR merged inside the window, one merged six months ago; review on each.
    in_window_merge = WINDOW_START + timedelta(days=5)
    out_of_window_merge = WINDOW_START - timedelta(days=30)

    _insert_pr(cache_conn, 1, "alice", in_window_merge)
    _insert_pr(cache_conn, 2, "alice", out_of_window_merge)
    _insert_review(cache_conn, 1, "bob", "APPROVED", in_window_merge)
    _insert_review(cache_conn, 2, "bob", "APPROVED", out_of_window_merge)

    graph = build_review_graph(cache_conn, WINDOW)

    # The out-of-window review must not contribute; weight is 1 (single in-window PR).
    assert graph["bob"]["alice"]["weight"] == 1


def test_build_review_graph_drops_self_loops(cache_conn: sqlite3.Connection) -> None:
    merged = WINDOW_START + timedelta(days=5)
    _insert_pr(cache_conn, 50, "alice", merged)
    # Corrupt fixture: alice "reviewing" her own PR (shouldn't happen via GitHub).
    _insert_review(cache_conn, 50, "alice", "APPROVED", merged)

    graph = build_review_graph(cache_conn, WINDOW)

    assert not graph.has_edge("alice", "alice")


def test_build_review_graph_weight_equals_distinct_pr_count(
    populated_cache: sqlite3.Connection,
) -> None:
    graph = build_review_graph(populated_cache, WINDOW)

    # alice reviewed both of bob's PRs (#201, #202) -> weight 2.
    assert graph["alice"]["bob"]["weight"] == 2
    # carol reviewed alice's #101 and #104 -> weight 2.
    assert graph["carol"]["alice"]["weight"] == 2


def test_compute_pagerank_empty_graph_returns_empty_dict() -> None:
    assert compute_pagerank(nx.DiGraph()) == {}


def test_compute_pagerank_rejects_invalid_damping() -> None:
    graph: nx.DiGraph = nx.DiGraph()
    graph.add_edge("a", "b", weight=1)

    with pytest.raises(ValueError):
        compute_pagerank(graph, damping=1.5)


def test_compute_pagerank_matches_hand_calculation_on_star_graph() -> None:
    """Four-node star `a, b, c -> hub`; PageRank must rank hub well above leaves.

    Closed-form derivation with damping d=0.85 and N=4:
        hub is dangling (out-degree 0), so its rank is redistributed uniformly.
        Let x = PR(a) = PR(b) = PR(c), h = PR(hub); budget: 3x + h = 1.
            x = (1 - d) / N + d * h / N
                = 0.0375 + 0.2125 * h
            h = (1 - d) / N + d * (x + x + x + h / N)
                = 0.0375 + 2.55 * x + 0.2125 * h
        Solving: x ~= 0.1527, h ~= 0.5420 (tolerance 0.01 as specified).
    """
    graph: nx.DiGraph = nx.DiGraph()
    graph.add_edge("a", "hub", weight=1)
    graph.add_edge("b", "hub", weight=1)
    graph.add_edge("c", "hub", weight=1)

    ranks = compute_pagerank(graph, damping=0.85)

    assert ranks["hub"] > ranks["a"]
    assert ranks["hub"] == pytest.approx(0.5420, abs=0.01)
    assert ranks["a"] == pytest.approx(0.1527, abs=0.01)
    assert ranks["b"] == pytest.approx(0.1527, abs=0.01)
    assert ranks["c"] == pytest.approx(0.1527, abs=0.01)
    assert sum(ranks.values()) == pytest.approx(1.0, abs=0.01)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _result_for(bundle, login: str):
    for result in bundle.results:
        if result.login == login:
            return result
    raise AssertionError(f"No result for {login}")
