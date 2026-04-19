"""Thesis + quadrant assignment per engineer.

Given an engineer's dimension percentiles and output volume (z-score), we assign:
  - A scatter-plot quadrant (one of 4)
  - A one-line "thesis" rendered on their card

The thesis composes a quadrant label with the engineer's top dimension. UI hover shows
the quadrant definition (from glossary.QUADRANT_DEFINITIONS) and the dimension one-liner.
"""

from __future__ import annotations

from impact.transform.glossary import DIMENSION_LABELS

QUADRANTS = (
    "quiet_multiplier",
    "force_multiplier",
    "heads_down_shipper",
    "noise",
)


def assign_quadrant(leverage_pct: float, output_z: float, median_output_z: float = 0.0) -> str:
    """Assign a quadrant based on leverage percentile and output volume z-score.

    Thresholds:
        - leverage percentile >= 50 → upper half of y-axis
        - output z-score >= median_output_z → right half of x-axis

    By construction the scatter x-axis is z-scored, so median_output_z defaults to 0.
    Callers can pass the cohort median explicitly if they want a different split.
    """
    high_leverage = leverage_pct >= 50.0
    high_output = output_z >= median_output_z

    if high_leverage and high_output:
        return "force_multiplier"
    if high_leverage and not high_output:
        return "quiet_multiplier"
    if not high_leverage and high_output:
        return "heads_down_shipper"
    return "noise"


def peak_dimension(percentiles: dict[str, float]) -> str:
    """Return the dimension name with the highest percentile. Ties broken by fixed order."""
    order = ("review_capital", "leverage", "blast", "judgment", "gravity")
    return max(order, key=lambda d: percentiles.get(d, 0.0))


def thesis_phrase(quadrant: str, peak_dim: str) -> str:
    """Compose the one-line thesis shown on the engineer card.

    Example output: "Quiet multiplier — peak in Review Capital"
    """
    quadrant_label = {
        "quiet_multiplier": "Quiet multiplier",
        "force_multiplier": "Force multiplier",
        "heads_down_shipper": "Heads-down shipper",
        "noise": "Under-indexed in this window",
    }[quadrant]
    return f"{quadrant_label} — peak in {DIMENSION_LABELS[peak_dim]}"


def thesis_definition(quadrant: str, peak_dim: str) -> str:
    """Definition shown when the thesis phrase is hovered.

    Combines the quadrant explanation with a peak-dimension qualifier.
    """
    from impact.transform.glossary import DIMENSION_ONE_LINERS, QUADRANT_DEFINITIONS

    q = QUADRANT_DEFINITIONS[quadrant]
    dim = DIMENSION_ONE_LINERS[peak_dim]
    return f"{q} Strongest dimension: {DIMENSION_LABELS[peak_dim]} — {dim.lower()}"
