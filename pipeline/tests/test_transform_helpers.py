"""Tests for main-thread transform helpers: percentile ranking + thesis assignment."""

from __future__ import annotations

import pytest

from impact.transform.percentile import composite_percentile, percentile_ranks
from impact.transform.thesis import (
    QUADRANTS,
    assign_quadrant,
    peak_dimension,
    thesis_definition,
    thesis_phrase,
)


class TestPercentileRanks:
    def test_empty_input_returns_empty(self):
        assert percentile_ranks([]) == []

    def test_single_value_is_100_percentile(self):
        result = percentile_ranks([42.0])
        assert result == [100.0]

    def test_distinct_values_get_evenly_spaced_percentiles(self):
        result = percentile_ranks([1.0, 2.0, 3.0, 4.0])
        assert result == [25.0, 50.0, 75.0, 100.0]

    def test_ties_share_average_rank(self):
        result = percentile_ranks([1.0, 1.0, 2.0])
        assert result[0] == pytest.approx(result[1])
        assert result[2] > result[0]

    def test_negative_and_positive_values_both_rank(self):
        result = percentile_ranks([-5.0, 0.0, 5.0])
        assert result == [pytest.approx(33.333, abs=0.01), pytest.approx(66.666, abs=0.01), 100.0]


class TestCompositePercentile:
    def test_unweighted_mean_of_five(self):
        assert composite_percentile([20.0, 40.0, 60.0, 80.0, 100.0]) == 60.0

    def test_all_zero_yields_zero(self):
        assert composite_percentile([0.0, 0.0, 0.0, 0.0, 0.0]) == 0.0

    def test_all_hundred_yields_hundred(self):
        assert composite_percentile([100.0, 100.0, 100.0, 100.0, 100.0]) == 100.0

    def test_fewer_than_five_raises(self):
        with pytest.raises(ValueError, match="5 dimension percentiles"):
            composite_percentile([50.0, 50.0, 50.0, 50.0])


class TestAssignQuadrant:
    def test_high_leverage_high_output_is_force_multiplier(self):
        assert assign_quadrant(leverage_pct=80.0, output_z=1.0) == "force_multiplier"

    def test_high_leverage_low_output_is_quiet_multiplier(self):
        assert assign_quadrant(leverage_pct=80.0, output_z=-1.0) == "quiet_multiplier"

    def test_low_leverage_high_output_is_heads_down_shipper(self):
        assert assign_quadrant(leverage_pct=20.0, output_z=1.0) == "heads_down_shipper"

    def test_low_leverage_low_output_is_noise(self):
        assert assign_quadrant(leverage_pct=20.0, output_z=-1.0) == "noise"

    def test_boundary_at_50_percentile_counts_as_high(self):
        assert assign_quadrant(leverage_pct=50.0, output_z=0.0) == "force_multiplier"

    def test_custom_median_threshold_respected(self):
        # shifted median means what was "above" becomes "below"
        assert (
            assign_quadrant(leverage_pct=80.0, output_z=0.5, median_output_z=1.0)
            == "quiet_multiplier"
        )


class TestPeakDimension:
    def test_highest_percentile_wins(self):
        percentiles = {
            "leverage": 40.0,
            "blast": 90.0,
            "judgment": 70.0,
            "gravity": 20.0,
            "review_capital": 50.0,
        }
        assert peak_dimension(percentiles) == "blast"

    def test_tie_broken_by_fixed_order_favors_review_capital(self):
        # Tie on 80 between review_capital and leverage — review_capital wins (order position 0).
        percentiles = {
            "leverage": 80.0,
            "blast": 50.0,
            "judgment": 50.0,
            "gravity": 50.0,
            "review_capital": 80.0,
        }
        assert peak_dimension(percentiles) == "review_capital"


class TestThesisPhrase:
    def test_quiet_multiplier_composition(self):
        phrase = thesis_phrase("quiet_multiplier", "review_capital")
        assert phrase == "Quiet multiplier — peak in Review Capital"

    def test_all_four_quadrants_produce_phrases(self):
        for q in QUADRANTS:
            phrase = thesis_phrase(q, "leverage")
            assert "Leverage" in phrase
            assert len(phrase) > 10


class TestThesisDefinition:
    def test_definition_includes_quadrant_and_dimension_copy(self):
        defn = thesis_definition("quiet_multiplier", "review_capital")
        assert "high leverage" in defn.lower()
        assert "review capital" in defn.lower()
