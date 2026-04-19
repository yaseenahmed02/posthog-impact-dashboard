-- SQLite schema for the GitHub data cache.
-- Contract locked in Phase 0. Downstream metric modules depend on these column names.
-- All timestamps are stored as ISO-8601 strings (UTC). All JSON blobs are stored as TEXT.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- Metadata about the pipeline run (window bounds, token used, etc.)
CREATE TABLE IF NOT EXISTS run_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Public org members (from /orgs/PostHog/members)
CREATE TABLE IF NOT EXISTS org_members (
    login TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL
);

-- Pull requests merged in the impact window.
CREATE TABLE IF NOT EXISTS pull_requests (
    number INTEGER PRIMARY KEY,
    author_login TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT,
    created_at TEXT NOT NULL,
    merged_at TEXT,
    closed_at TEXT,
    additions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0,
    changed_files INTEGER NOT NULL DEFAULT 0,
    base_ref TEXT,
    head_ref TEXT,
    is_merged INTEGER NOT NULL DEFAULT 0,
    labels_json TEXT NOT NULL DEFAULT '[]',
    fetched_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pr_author ON pull_requests(author_login);
CREATE INDEX IF NOT EXISTS idx_pr_merged_at ON pull_requests(merged_at);

-- Files changed by each PR. One row per (PR, file).
CREATE TABLE IF NOT EXISTS pr_files (
    pr_number INTEGER NOT NULL,
    path TEXT NOT NULL,
    additions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0,
    change_type TEXT,  -- added | modified | removed | renamed
    PRIMARY KEY (pr_number, path),
    FOREIGN KEY (pr_number) REFERENCES pull_requests(number) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_prfiles_path ON pr_files(path);

-- Reviews on PRs. Multiple reviews per (PR, reviewer) are collapsed to the latest state.
CREATE TABLE IF NOT EXISTS reviews (
    pr_number INTEGER NOT NULL,
    reviewer_login TEXT NOT NULL,
    state TEXT NOT NULL,  -- APPROVED | CHANGES_REQUESTED | COMMENTED | DISMISSED
    submitted_at TEXT NOT NULL,
    body TEXT,
    PRIMARY KEY (pr_number, reviewer_login, submitted_at),
    FOREIGN KEY (pr_number) REFERENCES pull_requests(number) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_reviews_reviewer ON reviews(reviewer_login);
CREATE INDEX IF NOT EXISTS idx_reviews_pr ON reviews(pr_number);

-- Timeline events that matter for metrics: review submissions, commits-after-review, cross-references.
-- event_type: review_submitted | commit_pushed | cross_referenced
-- payload_json holds event-specific data (e.g. referenced PR number, commit sha).
CREATE TABLE IF NOT EXISTS pr_timeline_events (
    pr_number INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    actor_login TEXT,
    occurred_at TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (pr_number) REFERENCES pull_requests(number) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_timeline_pr ON pr_timeline_events(pr_number);
CREATE INDEX IF NOT EXISTS idx_timeline_event_type ON pr_timeline_events(event_type);

-- Issues (in window) for Gravity's cross-author issue-to-PR closure signal.
CREATE TABLE IF NOT EXISTS issues (
    number INTEGER PRIMARY KEY,
    author_login TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT,
    created_at TEXT NOT NULL,
    closed_at TEXT,
    state TEXT NOT NULL,  -- OPEN | CLOSED
    reactions_total INTEGER NOT NULL DEFAULT 0,
    comments_count INTEGER NOT NULL DEFAULT 0,
    labels_json TEXT NOT NULL DEFAULT '[]',
    fetched_at TEXT NOT NULL
);

-- PR -> Issue closure references (from `closingIssuesReferences` on the PR).
CREATE TABLE IF NOT EXISTS pr_closes_issue (
    pr_number INTEGER NOT NULL,
    issue_number INTEGER NOT NULL,
    PRIMARY KEY (pr_number, issue_number),
    FOREIGN KEY (pr_number) REFERENCES pull_requests(number) ON DELETE CASCADE
);

-- Commits on main, covering the co-change window (180 days back from now).
-- Each commit's file-touch set feeds the co-change graph and per-PR file ownership.
CREATE TABLE IF NOT EXISTS commits (
    sha TEXT PRIMARY KEY,
    author_login TEXT,
    author_email TEXT,
    committed_at TEXT NOT NULL,
    pr_number INTEGER,  -- if associable via squash-merge; nullable
    message TEXT
);

CREATE INDEX IF NOT EXISTS idx_commits_committed_at ON commits(committed_at);

-- Files touched by each commit. (commit_sha, path).
CREATE TABLE IF NOT EXISTS commit_files (
    sha TEXT NOT NULL,
    path TEXT NOT NULL,
    additions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (sha, path),
    FOREIGN KEY (sha) REFERENCES commits(sha) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_commit_files_path ON commit_files(path);

-- Revert detection: PR N is a revert of PR M if PR N's title starts with 'Revert "' + PR M's title,
-- or if body references PR M with revert phrasing. Populated by fetch/revert_detector.py.
CREATE TABLE IF NOT EXISTS reverts (
    revert_pr_number INTEGER NOT NULL,
    reverted_pr_number INTEGER NOT NULL,
    detected_via TEXT NOT NULL,  -- 'title_match' | 'body_reference' | 'timeline_cross_ref'
    PRIMARY KEY (revert_pr_number, reverted_pr_number),
    FOREIGN KEY (revert_pr_number) REFERENCES pull_requests(number) ON DELETE CASCADE
);

-- Query-level response cache (GraphQL). Keyed by a hash of (query + variables).
-- Allows the pipeline to be idempotent and fast on re-runs.
CREATE TABLE IF NOT EXISTS gql_cache (
    query_hash TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    variables_json TEXT NOT NULL,
    response_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
