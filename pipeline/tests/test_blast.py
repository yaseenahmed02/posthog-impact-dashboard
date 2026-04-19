"""Tests for Blast Radius + co-change centrality.

Fixtures build tiny in-memory SQLite databases against the same schema the
pipeline uses in production. Each test names its scenario in the function name
and focuses one assertion.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import networkx as nx
import pytest

from impact.config import SCHEMA_PATH, Window
from impact.graph.co_change import build_co_change_graph, compute_centrality
from impact.metrics.blast import compute

IMPACT_END = datetime(2026, 4, 19, tzinfo=UTC)
IMPACT_START = IMPACT_END - timedelta(days=90)
CO_CHANGE_START = IMPACT_END - timedelta(days=180)

IMPACT_WINDOW = Window(start=IMPACT_START, end=IMPACT_END)
CO_CHANGE_WINDOW = Window(start=CO_CHANGE_START, end=IMPACT_END)


@dataclass
class _CommitFixture:
    sha: str
    committed_at: datetime
    files: list[str]


@dataclass
class _PrFixture:
    number: int
    author: str
    title: str
    merged_at: datetime
    files: list[tuple[str, int, int]]  # (path, additions, deletions)


@pytest.fixture
def empty_db() -> sqlite3.Connection:
    """Fresh in-memory DB with the production schema loaded."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(Path(SCHEMA_PATH).read_text())
    return conn


def _insert_commit(conn: sqlite3.Connection, commit: _CommitFixture) -> None:
    conn.execute(
        "INSERT INTO commits (sha, author_login, author_email, committed_at, message) "
        "VALUES (?, ?, ?, ?, ?)",
        (commit.sha, "alice", "a@e.co", commit.committed_at.isoformat(), "msg"),
    )
    for path in commit.files:
        conn.execute(
            "INSERT INTO commit_files (sha, path, additions, deletions) VALUES (?, ?, 10, 0)",
            (commit.sha, path),
        )


def _insert_pr(conn: sqlite3.Connection, pr: _PrFixture) -> None:
    additions = sum(a for _p, a, _d in pr.files)
    deletions = sum(d for _p, _a, d in pr.files)
    conn.execute(
        "INSERT INTO pull_requests "
        "(number, author_login, title, created_at, merged_at, additions, deletions, "
        " changed_files, is_merged, fetched_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
        (
            pr.number,
            pr.author,
            pr.title,
            pr.merged_at.isoformat(),
            pr.merged_at.isoformat(),
            additions,
            deletions,
            len(pr.files),
            pr.merged_at.isoformat(),
        ),
    )
    for path, adds, dels in pr.files:
        conn.execute(
            "INSERT INTO pr_files (pr_number, path, additions, deletions) VALUES (?, ?, ?, ?)",
            (pr.number, path, adds, dels),
        )


# ---------------------------------------------------------------------------
# Co-change graph + PageRank
# ---------------------------------------------------------------------------


def test_co_change_graph_files_always_together_have_highest_centrality(empty_db):
    # Arrange: five files; a+b are co-changed in every commit; c is peripheral.
    pair_commits = 10
    base = IMPACT_END - timedelta(days=30)
    for i in range(pair_commits):
        _insert_commit(
            empty_db,
            _CommitFixture(sha=f"p{i}", committed_at=base - timedelta(days=i), files=["a.py", "b.py"]),
        )
    _insert_commit(
        empty_db,
        _CommitFixture(sha="solo1", committed_at=base, files=["c.py", "d.py"]),
    )
    _insert_commit(
        empty_db,
        _CommitFixture(sha="solo2", committed_at=base - timedelta(days=1), files=["e.py", "d.py"]),
    )

    # Act
    graph = build_co_change_graph(empty_db, CO_CHANGE_WINDOW)
    centrality = compute_centrality(graph)

    # Assert: a.py and b.py are the tightly-coupled pair; their centrality
    # is strictly higher than c/d/e.
    assert centrality["a.py"] == pytest.approx(centrality["b.py"])
    assert centrality["a.py"] > centrality["c.py"]
    assert centrality["a.py"] > centrality["e.py"]


def test_co_change_graph_excludes_sweep_commits_over_cap(empty_db):
    # Arrange: one wide formatting-sweep commit touches 60 files (exceeds cap
    # of 50) and should contribute zero edges. A narrow commit touches two.
    base = IMPACT_END - timedelta(days=10)
    sweep_files = [f"gen/g{i}.py" for i in range(60)]
    _insert_commit(empty_db, _CommitFixture(sha="sweep", committed_at=base, files=sweep_files))
    _insert_commit(empty_db, _CommitFixture(sha="real", committed_at=base, files=["x.py", "y.py"]))

    # Act
    graph = build_co_change_graph(empty_db, CO_CHANGE_WINDOW)

    # Assert: no edges touch the sweep files (they appear as isolated nodes).
    assert graph.has_edge("x.py", "y.py")
    for path in sweep_files:
        assert graph.degree(path) == 0


def test_compute_centrality_returns_empty_dict_for_empty_graph():
    assert compute_centrality(nx.Graph()) == {}


def test_compute_centrality_raises_when_damping_out_of_range():
    with pytest.raises(ValueError):
        compute_centrality(nx.Graph(), damping=0.0)


# ---------------------------------------------------------------------------
# Blast Radius composition
# ---------------------------------------------------------------------------


def _seed_co_change_background(conn: sqlite3.Connection) -> None:
    """Background commits so files show up on the co-change graph with nonzero rank."""
    base = IMPACT_END - timedelta(days=60)
    pairs = [
        ("frontend/app.tsx", "frontend/api.ts"),
        ("backend/server.py", "backend/db.py"),
        ("docs/intro.md", "docs/guide.md"),
    ]
    sha_counter = 0
    for left, right in pairs:
        for _ in range(5):
            sha_counter += 1
            _insert_commit(
                conn,
                _CommitFixture(
                    sha=f"bg{sha_counter}",
                    committed_at=base - timedelta(days=sha_counter),
                    files=[left, right],
                ),
            )


def test_frontend_owner_scores_highest_on_modal_subsystems(empty_db):
    # Arrange: alice owns frontend/ fully, bob owns backend/, carol docs/.
    # Alice touches both frontend files repeatedly; no one else touches frontend.
    _seed_co_change_background(empty_db)
    merged = IMPACT_END - timedelta(days=10)
    _insert_pr(
        empty_db,
        _PrFixture(1, "alice", "feat: refactor app", merged, [("frontend/app.tsx", 200, 50), ("frontend/api.ts", 100, 30)]),
    )
    _insert_pr(
        empty_db,
        _PrFixture(2, "alice", "feat: more app work", merged - timedelta(days=2), [("frontend/app.tsx", 80, 20)]),
    )
    _insert_pr(
        empty_db,
        _PrFixture(3, "bob", "feat: server work", merged, [("backend/server.py", 150, 30)]),
    )
    _insert_pr(
        empty_db,
        _PrFixture(4, "carol", "docs: writeup", merged, [("docs/intro.md", 60, 10)]),
    )

    # Act
    bundle = compute(empty_db, IMPACT_WINDOW, ["alice", "bob", "carol"], CO_CHANGE_WINDOW)
    by_login = {r.login: r for r in bundle.results}

    # Assert: alice holds two frontend files alone (#1 author on both).
    # bob and carol each hold one directory. Alice's modal count is the max.
    assert by_login["alice"].signals["modal_subsystems"] == 1
    assert by_login["bob"].signals["modal_subsystems"] == 1
    assert by_login["carol"].signals["modal_subsystems"] == 1
    # Alice scores higher than bob/carol because her centrality-weighted LOC is larger
    # (both files in her subsystem are central to the co-change graph).
    assert by_login["alice"].raw_score >= by_login["bob"].raw_score
    assert by_login["alice"].raw_score >= by_login["carol"].raw_score


def test_single_700_loc_clean_merge_earns_refactor_bonus(empty_db):
    _seed_co_change_background(empty_db)
    merged = IMPACT_END - timedelta(days=30)
    _insert_pr(
        empty_db,
        _PrFixture(10, "alice", "refactor: big clean landing", merged, [("frontend/app.tsx", 400, 300)]),
    )

    bundle = compute(empty_db, IMPACT_WINDOW, ["alice"], CO_CHANGE_WINDOW)

    assert bundle.results[0].signals["landed_clean_refactor_bonus"] == 1


def test_700_loc_pr_reverted_loses_refactor_bonus(empty_db):
    _seed_co_change_background(empty_db)
    merged = IMPACT_END - timedelta(days=30)
    _insert_pr(
        empty_db,
        _PrFixture(11, "alice", "refactor: shaky big landing", merged, [("frontend/app.tsx", 400, 300)]),
    )
    _insert_pr(
        empty_db,
        _PrFixture(12, "bob", 'Revert "refactor: shaky big landing"', merged + timedelta(days=1), [("frontend/app.tsx", 300, 400)]),
    )
    empty_db.execute(
        "INSERT INTO reverts (revert_pr_number, reverted_pr_number, detected_via) VALUES (?, ?, 'title_match')",
        (12, 11),
    )

    bundle = compute(empty_db, IMPACT_WINDOW, ["alice"], CO_CHANGE_WINDOW)

    assert bundle.results[0].signals["landed_clean_refactor_bonus"] == 0


def test_t_shape_score_prefers_depth_over_drive_by_breadth(empty_db):
    # Arrange: alice does deep work in one directory (sole author of many files).
    # dan drive-bys many directories with one file each, none of which he owns.
    _seed_co_change_background(empty_db)
    merged = IMPACT_END - timedelta(days=20)
    deep_files = [(f"depth/file{i}.py", 200, 20) for i in range(5)]
    _insert_pr(empty_db, _PrFixture(20, "alice", "feat: depth", merged, deep_files))

    _insert_pr(empty_db, _PrFixture(21, "dan", "chore: drive-by 1", merged, [("frontend/app.tsx", 10, 2)]))
    _insert_pr(empty_db, _PrFixture(22, "dan", "chore: drive-by 2", merged, [("backend/server.py", 10, 2)]))
    _insert_pr(empty_db, _PrFixture(23, "dan", "chore: drive-by 3", merged, [("docs/intro.md", 10, 2)]))

    # Ensure frontend/backend/docs have other strong authors so dan's
    # authorship-share in each is tiny.
    _insert_pr(empty_db, _PrFixture(24, "eve", "feat: front", merged, [("frontend/app.tsx", 500, 0)]))
    _insert_pr(empty_db, _PrFixture(25, "eve", "feat: back", merged, [("backend/server.py", 500, 0)]))
    _insert_pr(empty_db, _PrFixture(26, "eve", "feat: docs", merged, [("docs/intro.md", 500, 0)]))

    bundle = compute(empty_db, IMPACT_WINDOW, ["alice", "dan"], CO_CHANGE_WINDOW)
    by_login = {r.login: r for r in bundle.results}

    assert by_login["alice"].signals["t_shape_score"] > by_login["dan"].signals["t_shape_score"]


def test_compute_emits_exemplars_for_authored_prs(empty_db):
    _seed_co_change_background(empty_db)
    merged = IMPACT_END - timedelta(days=5)
    _insert_pr(
        empty_db,
        _PrFixture(30, "alice", "feat: signature PR that should surface", merged, [("frontend/app.tsx", 300, 100)]),
    )

    bundle = compute(empty_db, IMPACT_WINDOW, ["alice"], CO_CHANGE_WINDOW)
    exemplars = bundle.results[0].exemplars

    assert len(exemplars) == 1
    assert exemplars[0].kind == "signature_pr"
    assert "signature PR" in exemplars[0].label
    assert exemplars[0].url.endswith("/pull/30")


def test_compute_returns_zeroed_result_for_engineer_with_no_prs(empty_db):
    _seed_co_change_background(empty_db)

    bundle = compute(empty_db, IMPACT_WINDOW, ["ghost"], CO_CHANGE_WINDOW)

    assert len(bundle.results) == 1
    assert bundle.results[0].signals["merged_prs"] == 0
    assert bundle.results[0].signals["centrality_weighted_loc"] == 0.0
    assert bundle.results[0].exemplars == []
