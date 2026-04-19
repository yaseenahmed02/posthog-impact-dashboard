"""GraphQL query documents used by the fetch runner.

Kept here (rather than inline in runner.py) so the queries can be imported by tests
and the fragments reused across queries without string concatenation sprawl.

Cost note: each `search` page of 50 PRs with all sub-selections is roughly 5-8 points
against the 5000/hour GraphQL budget. The 90-day PostHog window holds ~1500 PRs, so
~30 pages -> ~200 points of budget, well within margin.
"""

from __future__ import annotations

PR_FRAGMENT = """
fragment PRFields on PullRequest {
  number
  title
  body
  author { login }
  createdAt
  mergedAt
  closedAt
  additions
  deletions
  changedFiles
  baseRefName
  headRefName
  merged
  labels(first: 30) { nodes { name } }
  files(first: 100) {
    nodes { path additions deletions changeType }
    pageInfo { hasNextPage endCursor }
  }
  reviews(first: 100) {
    nodes { author { login } state submittedAt body }
  }
  closingIssuesReferences(first: 10) { nodes { number } }
  timelineItems(first: 250, itemTypes: [PULL_REQUEST_COMMIT, CROSS_REFERENCED_EVENT]) {
    nodes {
      __typename
      ... on PullRequestCommit {
        commit { oid committedDate author { user { login } email } }
      }
      ... on CrossReferencedEvent {
        actor { login }
        createdAt
        source {
          __typename
          ... on PullRequest { number }
          ... on Issue { number }
        }
      }
    }
  }
}
"""


ISSUE_FRAGMENT = """
fragment IssueFields on Issue {
  number
  title
  body
  author { login }
  createdAt
  closedAt
  state
  reactions { totalCount }
  comments { totalCount }
  labels(first: 30) { nodes { name } }
}
"""


SEARCH_PRS_QUERY = (
    PR_FRAGMENT
    + """
query SearchMergedPRs($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 50, after: $after) {
    issueCount
    nodes { ... on PullRequest { ...PRFields } }
    pageInfo { hasNextPage endCursor }
  }
  rateLimit { remaining resetAt cost }
}
"""
)


SEARCH_ISSUES_QUERY = (
    ISSUE_FRAGMENT
    + """
query SearchIssues($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 50, after: $after) {
    issueCount
    nodes { ... on Issue { ...IssueFields } }
    pageInfo { hasNextPage endCursor }
  }
  rateLimit { remaining resetAt cost }
}
"""
)


COMMIT_HISTORY_QUERY = """
query CommitHistory(
  $owner: String!, $name: String!, $since: GitTimestamp!, $until: GitTimestamp!, $after: String
) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef {
      target {
        ... on Commit {
          history(since: $since, until: $until, first: 100, after: $after) {
            nodes {
              oid
              committedDate
              messageHeadline
              changedFilesIfAvailable
              additions
              deletions
              author { email user { login } }
              associatedPullRequests(first: 1) { nodes { number } }
            }
            pageInfo { hasNextPage endCursor }
          }
        }
      }
    }
  }
  rateLimit { remaining resetAt cost }
}
"""
