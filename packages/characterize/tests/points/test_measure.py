"""Issue #1045 (P.1): the saturation point is the first rate at which completions per second stop
rising by 5 percent, and the latency percentiles come from the histogram gain of a load window."""

import math

import pytest
from dsy_characterize.points.measure import (
    StepRate,
    achieved_rate,
    completion_rates,
    histogram_measurement,
    quantile,
    saturation,
)


def test_saturation_is_the_first_step_that_rose_under_five_percent():
    # One simulate slot at 0.89 jobs/s: it keeps up to 0.5/s and flattens from 1/s.
    steps = [
        StepRate(0.25, 0.25),
        StepRate(0.5, 0.49),
        StepRate(1.0, 0.88),
        StepRate(2.0, 0.89),
        StepRate(4.0, 0.89),
    ]
    assert saturation(steps) == StepRate(2.0, 0.89)


def test_saturation_is_none_when_every_step_still_rose():
    assert saturation([StepRate(1, 1.0), StepRate(2, 1.9), StepRate(4, 3.7)]) is None


def test_a_rise_of_exactly_five_percent_is_not_saturated():
    assert saturation([StepRate(1, 1.0), StepRate(2, 1.05)]) is None


def test_saturation_orders_steps_by_rate():
    assert saturation([StepRate(2, 0.89), StepRate(0.5, 0.5), StepRate(1, 0.88)]) == StepRate(
        2, 0.89
    )


def test_completion_rates_drop_the_bucket_holding_the_last_end():
    ends = [100.0, 101.0, 105.0, 112.0, 118.0, 125.0]
    assert completion_rates(ends, bucket_s=10.0) == [0.3, 0.2]


def test_completion_rates_of_a_single_bucket_keep_it():
    assert completion_rates([1.0, 2.0, 3.0], bucket_s=10.0) == [0.3]


def test_achieved_rate_counts_jobs_from_the_first_acceptance_to_the_last_end():
    assert achieved_rate(100.0, [110.0, 150.0, 200.0]) == pytest.approx(3 / 100)


def test_achieved_rate_of_nothing_is_zero():
    assert achieved_rate(100.0, []) == 0.0


BUCKETS = [(0.1, 10.0), (1.0, 90.0), (5.0, 100.0), (math.inf, 100.0)]


def test_quantile_interpolates_inside_the_bucket_like_prometheus():
    # The median is the 50th of 100 observations: 40 of the 80 inside (0.1, 1].
    assert quantile(BUCKETS, 0.5) == pytest.approx(0.1 + 0.9 * 40 / 80)
    assert quantile(BUCKETS, 0.99) == pytest.approx(1.0 + 4.0 * 9 / 10)


def test_a_quantile_in_the_inf_bucket_is_the_last_finite_bound():
    assert quantile([(1.0, 5.0), (math.inf, 10.0)], 0.9) == 1.0


def test_histogram_measurement_reports_count_percentiles_and_max_bucket():
    m = histogram_measurement("admission_wait_s", "s", BUCKETS, 52.0, "q")
    assert (m.n, m.min, m.max, m.mean) == (100, 0.0, 5.0, 0.52)
    assert m.p50 <= m.p90 <= m.p99 <= m.max
    assert m.p90 == pytest.approx(quantile(BUCKETS, 0.9))


def test_a_histogram_that_gained_nothing_has_no_measurement():
    assert histogram_measurement("x", "s", [(1.0, 0.0), (math.inf, 0.0)], 0.0, "q") is None
