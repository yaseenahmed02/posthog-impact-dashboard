"""Shared data contracts for metric modules.

Locked in Phase 0. Every metric module (leverage, blast, judgment, gravity, review_capital)
returns a list of `EngineerMetricResult` — one per engineer in the ranked cohort.

The contract is intentionally narrow: `raw_score` is the per-metric numeric, `signals` is a
free-form dict for transparency on the methodology page, and `exemplars` carries concrete
pieces of evidence that the main-thread audit step inspects to catch broken metrics.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Confidence(StrEnum):
    """Per-dimension confidence tier driven by sample-size thresholds."""

    HIGH = "high"
    LIMITED = "limited"
    INSUFFICIENT = "insufficient"


class Exemplar(BaseModel):
    """A concrete artifact used to justify an engineer's score on a dimension.

    Main-thread audit reports inspect exemplars to catch broken metrics:
    if an engineer's "signature PR" exemplar is a dependabot bump, the metric is wrong.
    """

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(
        description="Exemplar category (e.g. 'signature_pr', 'key_review', 'dominant_subsystem')."
    )
    label: str = Field(description="Short human-readable summary shown in the UI.")
    url: str | None = Field(default=None, description="Permalink (PR URL, file URL).")
    numbers: dict[str, float | int] = Field(
        default_factory=dict,
        description="Numeric evidence (e.g. {'additions': 812, 'files_touched': 23}).",
    )


class EngineerMetricResult(BaseModel):
    """The output shape every metric module must return, one per ranked engineer.

    Percentile and confidence are populated by the transform layer (not the metric module)
    because they require the full cohort distribution. Metric modules set raw_score + signals + exemplars.
    """

    model_config = ConfigDict(extra="forbid")

    login: str = Field(description="GitHub login of the engineer.")
    raw_score: float = Field(
        description="The metric's raw numeric output for this engineer. "
        "Units are metric-specific; transform layer percentile-ranks across the cohort."
    )
    signals: dict[str, float | int] = Field(
        default_factory=dict,
        description="The sub-signals that went into raw_score. "
        "Keys are stable and referenced by the UI hover-cards (e.g. 'reviews_weighted', "
        "'centrality_weighted_loc'). Values are the raw numbers substituted into formulas.",
    )
    exemplars: list[Exemplar] = Field(
        default_factory=list,
        description="Up to 3 concrete artifacts justifying the score. Inspected by main-thread audit.",
    )
    # Populated by transform layer from sample-size:
    percentile: float | None = Field(default=None, ge=0.0, le=100.0)
    confidence: Confidence | None = None


class MetricBundle(BaseModel):
    """A metric module's full output: its name plus the per-engineer results."""

    model_config = ConfigDict(extra="forbid")

    metric_name: str  # 'leverage' | 'blast' | 'judgment' | 'gravity' | 'review_capital'
    computed_at: datetime
    results: list[EngineerMetricResult]
    formula_string: str = Field(
        description="Human-readable formula rendered on the methodology page and hover-cards. "
        "Placeholders like {reviews_weighted} are substituted with signals values in the UI."
    )


def confidence_for_blast(merged_prs: int) -> Confidence:
    return Confidence.HIGH if merged_prs >= 3 else Confidence.LIMITED


def confidence_for_judgment(merged_prs: int) -> Confidence:
    if merged_prs >= 5:
        return Confidence.HIGH
    if merged_prs >= 3:
        return Confidence.LIMITED
    return Confidence.INSUFFICIENT


def confidence_for_gravity(active_weeks: int) -> Confidence:
    # 90-day window spans ~13 weeks; >=6 weeks (~50% presence) is the high-confidence bar.
    return Confidence.HIGH if active_weeks >= 6 else Confidence.LIMITED


def confidence_for_leverage(reviews_given: int) -> Confidence:
    if reviews_given >= 5:
        return Confidence.HIGH
    if reviews_given >= 1:
        return Confidence.LIMITED
    return Confidence.INSUFFICIENT


def confidence_for_review_capital(reviews_given: int) -> Confidence:
    # Same thresholds as leverage — both are reviews-driven.
    return confidence_for_leverage(reviews_given)


def reason_for_confidence(dimension: str, confidence: Confidence, sample_n: int) -> str:
    """Human-readable reason surfaced by the UI confidence-dot hover.

    Used both server-side (written into data.json) and client-side (rendered verbatim).
    """
    unit = {
        "blast": "merged PRs",
        "judgment": "merged PRs",
        "gravity": "active weeks",
        "leverage": "reviews given",
        "review_capital": "reviews given",
    }[dimension]

    if confidence == Confidence.HIGH:
        return f"high confidence: {sample_n} {unit} in window"
    if confidence == Confidence.LIMITED:
        return f"limited data: only {sample_n} {unit} in window"
    return f"insufficient data: {sample_n} {unit} in window"


ALL_DIMENSIONS: tuple[str, ...] = (
    "leverage",
    "blast",
    "judgment",
    "gravity",
    "review_capital",
)
