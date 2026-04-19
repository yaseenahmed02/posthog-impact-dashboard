"""Shared dataclasses and constants for the Leverage metric's internal helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from impact.metrics.contract import Exemplar

FORMULA_STRING = (
    "0.35 * z(reviews_weighted) + 0.25 * z(review_revision_ratio) "
    "+ 0.25 * z(downstream_merges) + 0.15 * z(citations)"
)

PR_URL_TEMPLATE = "https://github.com/PostHog/posthog/pull/{number}"
NON_TRIVIAL_LOC_THRESHOLD = 50
CHANGES_REQUESTED_WEIGHT = 2.0
OTHER_REVIEW_WEIGHT = 1.0
DOWNSTREAM_WINDOW_DAYS = 30
DOWNSTREAM_PER_FILE_CAP = 10
MAX_EXEMPLARS = 3
CITATION_PATTERN = re.compile(r"#(\d+)")

Z_WEIGHT_REVIEWS = 0.35
Z_WEIGHT_REVISION = 0.25
Z_WEIGHT_DOWNSTREAM = 0.25
Z_WEIGHT_CITATIONS = 0.15


class MetricComputationError(Exception):
    """Raised when a metric module cannot compute its result from cached data."""


@dataclass(frozen=True)
class ReviewRecord:
    """A single review submitted by an engineer on a window-merged PR."""

    pr_number: int
    pr_title: str
    pr_author: str
    pr_loc: int
    state: str
    submitted_at: datetime


@dataclass
class EngineerSignals:
    """Accumulator for every sub-signal used in the Leverage formula."""

    reviews_weighted: float = 0.0
    reviews_given: int = 0
    reviewed_prs: int = 0
    revised_reviewed_prs: int = 0
    downstream_merges: int = 0
    citations: int = 0
    exemplars: list[Exemplar] = field(default_factory=list)

    @property
    def review_revision_ratio(self) -> float:
        """Fraction of reviewed PRs that had a subsequent author commit."""
        if self.reviewed_prs == 0:
            return 0.0
        return self.revised_reviewed_prs / self.reviewed_prs
