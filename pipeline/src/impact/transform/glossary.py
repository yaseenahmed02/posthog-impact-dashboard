"""Static glossary text for the dashboard UI.

Quadrant definitions + dimension one-liners. The UI renders these on hover so the
text is user-visible — keep it short, plain-English, and editorially sharp.
"""

from __future__ import annotations

QUADRANT_DEFINITIONS: dict[str, str] = {
    "quiet_multiplier": (
        "High leverage, modest output volume. These engineers unblock others and raise "
        "the bar on what ships, without shipping the most PRs themselves."
    ),
    "force_multiplier": (
        "High leverage AND high output. They ship a lot, and they make others ship more. "
        "Force multipliers are the top-right of the plot for a reason — rare and disproportionately valuable."
    ),
    "heads_down_shipper": (
        "High output, modest leverage. They focus on their own contributions. Critical for velocity, "
        "but less of a multiplier on the rest of the team."
    ),
    "noise": (
        "Low on both axes within this 90-day window. Present, but neither shipping at scale "
        "nor multiplying teammates. Often a signal of a narrow timeslice, not a full picture."
    ),
}


DIMENSION_ONE_LINERS: dict[str, str] = {
    "leverage": "Does your work multiply others' work?",
    "blast": "What is the footprint of what you ship?",
    "judgment": "Does your work stay shipped?",
    "gravity": "Are you consistently present, or a drive-by?",
    "review_capital": "Does the org trust you with high-stakes review?",
}


DIMENSION_LABELS: dict[str, str] = {
    "leverage": "Leverage",
    "blast": "Blast Radius",
    "judgment": "Judgment",
    "gravity": "Gravity",
    "review_capital": "Review Capital",
}


DIMENSION_FORMULA_STRINGS: dict[str, str] = {
    "leverage": (
        "leverage_raw = 0.35·z(reviews_weighted) + 0.25·z(review_revision_ratio) "
        "+ 0.25·z(downstream_merges) + 0.15·z(citations)"
    ),
    "blast": (
        "blast_raw = 0.35·log1p(centrality_weighted_loc) + 0.20·z(modal_subsystems) "
        "+ 0.20·t_shape_score + 0.15·log1p(cross_consumer_merges) "
        "+ 0.10·landed_clean_refactor_bonus"
    ),
    "judgment": (
        "judgment_raw = 0.55·(1 − revert_rate) + 0.30·first_approval_rate "
        "− 0.15·hotfix_penalty_normalized"
    ),
    "gravity": (
        "gravity_raw = 0.30·z(continuity_inverse) + 0.25·z(return_to_area_inverse) "
        "+ 0.25·z(cross_author_issue_closure) + 0.20·z(engagement_weeks)"
    ),
    "review_capital": (
        "review_capital_raw = 0.70·z(pagerank) + 0.30·z(stakes_weighted_reviews)"
    ),
}


DIMENSION_SIGNAL_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "leverage": {
        "reviews_weighted": (
            "How many substantive reviews you gave — counted only on PRs of 50+ lines "
            "of code (skip the typo PRs), and worth 2× if you requested changes rather "
            "than just approving. A high number means you actually engage with non-trivial work."
        ),
        "review_revision_ratio": (
            "Of the PRs you reviewed, the fraction where the author pushed new commits "
            "after your review landed. High = your reviews actually change what ships. "
            "Low = you rubber-stamp."
        ),
        "downstream_merges": (
            "For every file you edited, count how many PRs from other engineers touched "
            "that same file in the next 30 days. If people keep building on the files you "
            "just changed, your work was enabling."
        ),
        "citations": (
            "How many PRs by other people reference yours via #123 in their description "
            "or comments. Direct evidence your work was used."
        ),
        "reviews_given": (
            "Raw count of reviews you submitted in the 90-day window (any PR, any state). "
            "Used for the confidence tier, not the score itself."
        ),
    },
    "blast": {
        "centrality_weighted_loc": (
            "Lines of code you changed, weighted by how load-bearing those files are. "
            "Files that show up in lots of PRs across the codebase score higher. Editing "
            "a README counts less than editing a core module everyone else touches."
        ),
        "modal_subsystems": (
            "Count of top-level directories (e.g. frontend/, plugin-server/) where you "
            "are the #1 or #2 author by lines-of-code in the window. Owning a subsystem "
            "means you're the one people ask about it."
        ),
        "t_shape_score": (
            "A T-shape score: rewards you for going deep in one or two areas AND touching "
            "the integration seams between them. Drive-by edits across 30 directories "
            "score lower than deep ownership of a few."
        ),
        "cross_consumer_merges": (
            "Count of files you changed that 3+ other engineers also changed in the window. "
            "Signal that your work touched code with many downstream consumers."
        ),
        "landed_clean_refactor_bonus": (
            "Count of your 500+ line PRs that merged without getting reverted or "
            "followed by a hotfix within 14 days. Clean big refactors are rare and "
            "disproportionately valuable."
        ),
        "merged_prs": (
            "Raw count of PRs you merged in the window. Used for the confidence tier."
        ),
    },
    "judgment": {
        "revert_rate": (
            "Fraction of your merged PRs that got reverted within 30 days. 0.0 is best, "
            "1.0 is every PR reverted (which would be unusual). A revert is detected by "
            "finding a later PR titled `Revert \"<your title>\"` or referencing your PR number."
        ),
        "first_approval_rate": (
            "Fraction of your merged PRs that made it to merge without any reviewer "
            "clicking 'request changes'. 1.0 = every PR passed clean first time. Low "
            "number = lots of back-and-forth on your PRs before they could ship."
        ),
        "hotfix_penalty_normalized": (
            "How often a PR with 'fix:', 'hotfix', or 'bugfix' in its title lands soon "
            "after your recent PRs and touches the same files. Essentially: did you have "
            "to fix your own work? Normalized by your total PR count."
        ),
        "merged_prs": (
            "Raw count of PRs you merged in the window. Used for the confidence tier. "
            "Engineers with fewer than 3 merged PRs get a neutral 50th-percentile score."
        ),
    },
    "gravity": {
        "continuity_inverse": (
            "Inverse standard deviation of your weekly PR counts across the 13-week window. "
            "High = you ship at a steady rhythm (e.g. a few PRs most weeks). Low = you "
            "shipped everything in 2-3 bursts and were quiet otherwise."
        ),
        "return_to_area_inverse": (
            "Inverse of the median gap in days between consecutive PRs touching your most-"
            "edited directory. High = you keep returning to the same area. Low = you touch "
            "it once and disappear."
        ),
        "cross_author_issue_closure": (
            "Count of PRs you merged that closed issues filed by someone else, more than "
            "7 days before your PR merged. Filters out file-and-close-your-own-trivial-"
            "issue gaming. Evidence that you pick up other people's problems."
        ),
        "engagement_weeks": (
            "Number of distinct weeks (out of roughly 13 in the window) where you authored "
            "OR reviewed at least one PR. Directly used for the confidence tier."
        ),
    },
    "review_capital": {
        "pagerank": (
            "Your PageRank centrality on the directed review graph. Imagine a graph where "
            "an arrow goes from A to B if A reviewed B's PR. The PageRank algorithm — the "
            "original Google search thing — then tells you whose reviews are most "
            "influential. High PageRank means senior reviewers keep pulling you into "
            "their PRs, which is the most honest trust signal GitHub can produce."
        ),
        "stakes_weighted_reviews": (
            "Sum of reviews you gave, each weighted by the PR author's Blast Radius "
            "percentile. Reviewing a high-impact engineer's 1000-line refactor counts "
            "for more than reviewing a typo fix."
        ),
        "reviews_given": (
            "Raw count of reviews you submitted in the window. Used for the confidence tier."
        ),
    },
}


WHATS_MISSING: list[dict[str, str]] = [
    {
        "title": "Async / Slack discussion",
        "body": (
            "Architectural decisions, design debate, and mentorship happen outside GitHub. "
            "A senior engineer whose PRs look modest may be the person driving decisions in threads."
        ),
    },
    {
        "title": "Incident response & on-call",
        "body": (
            "Who gets paged, who resolves, who writes postmortems. These are high-impact signals "
            "completely invisible to this analysis — they'd require PagerDuty / internal incident data."
        ),
    },
    {
        "title": "Design docs & RFC reviews",
        "body": (
            "Design authorship and review cycles (often in Notion, Google Docs, or internal wikis) "
            "capture planning-phase leverage that never lands in a PR diff."
        ),
    },
    {
        "title": "Peer feedback from 1:1s",
        "body": (
            "The ground-truth of 'this person unblocked me' lives in private conversations, not PR threads. "
            "A production version of this product would surface calibration signals from managers and peers."
        ),
    },
    {
        "title": "Internal tools usage",
        "body": (
            "PostHog uses their own product internally. Dogfood contributions, internal dashboards built, "
            "and experiments run by individual engineers don't appear in posthog/posthog."
        ),
    },
]


V2_SIGNALS: list[dict[str, str]] = [
    {
        "name": "Line-survival (30-day)",
        "reason": (
            "Measures whether lines you wrote are still in main 30 days later. Requires a git-blame "
            "snapshot of the repo — deferred to v2 to keep the first pass within time budget."
        ),
    },
    {
        "name": "Co-change PageRank centrality (180-day)",
        "reason": (
            "The Blast Radius dimension's centrality term was designed as PageRank on a 180-day "
            "file co-change graph. Pulling 180 days of per-commit file diffs costs 30+ minutes of "
            "REST round-trips. For this first pass we substituted a cheaper proxy: 90-day file-touch "
            "frequency (distinct PR count per file, normalized). The two correlate well — files "
            "touched by many PRs tend to also be central in co-change — but the full co-change "
            "PageRank would strengthen the signal, especially for files that move together without "
            "ever appearing in the same PR."
        ),
    },
    {
        "name": "12-month history heuristic (engineer identification)",
        "reason": (
            "The original cohort-identification plan required a secondary heuristic: sprint "
            "contributors (anyone who filed 5+ merged PRs in the 90-day window) would only be "
            "admitted if they also had PR activity in ≥3 distinct months of the preceding year. "
            "We dropped this because fetching 12 months of lookback data costs ~30 min we didn't "
            "have. The heuristic was meant to filter one-off community contributors, but the "
            "metric scoring itself handles them naturally — Gravity's continuity and "
            "engagement-weeks signals, plus Leverage's review-driven components, push shallow "
            "contributors to the bottom of the ranking. For top-5 ranking purposes the filter "
            "turned out to be redundant; a v2 with historical fetch would restore it as a "
            "safeguard for mid-cohort confidence."
        ),
    },
]
