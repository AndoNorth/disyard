"""The planner: tenants, bundle variants, the 100,000-entry split, and the shape of each process."""

import pytest
from dsy_loadgen.arrival import apportion, hold_policy, plan, schedule
from dsy_loadgen.models import ENTRIES_MAX

from .conftest import scenario

STEADY_5 = {"kind": "steady", "rate_per_s": 5, "entries_per_call": 1}


def test_the_mean_inter_arrival_of_5_calls_a_second_is_within_2_percent():
    calls = plan(scenario(jobs=10_000, arrival=STEADY_5))
    offsets = [c.offset_us for c in calls]
    gaps = [b - a for a, b in zip(offsets, offsets[1:], strict=False)]
    assert len(calls) == 10_000
    assert sum(gaps) / len(gaps) == pytest.approx(200_000, rel=0.02)


def test_a_fixed_interval_is_exact():
    calls = plan(scenario(jobs=5, arrival={**STEADY_5, "process": "fixed"}))
    assert [c.offset_us for c in calls] == [0, 200_000, 400_000, 600_000, 800_000]


def test_offsets_are_integers_and_never_fall():
    for arrival in (
        STEADY_5,
        {
            "kind": "ramp",
            "from_rate_per_s": 2,
            "to_rate_per_s": 8,
            "duration_s": 10,
            "entries_per_call": 1,
        },
    ):
        offsets = [c.offset_us for c in plan(scenario(jobs=500, arrival=arrival))]
        assert all(isinstance(o, int) for o in offsets)
        assert offsets == sorted(offsets)


def test_a_ramp_follows_its_rates_and_then_holds_the_last():
    arrival = {
        "kind": "ramp",
        "from_rate_per_s": 2,
        "to_rate_per_s": 20,
        "duration_s": 100,
        "entries_per_call": 1,
    }
    offsets = [c.offset_us / 1e6 for c in plan(scenario(jobs=3_000, arrival=arrival))]
    # The expected calls by 100 s are the area under the ramp, 100 * (2 + 20) / 2 = 1,100.
    assert sum(t <= 100 for t in offsets) == pytest.approx(1_100, rel=0.06)
    early = sum(t <= 10 for t in offsets)
    late = sum(90 < t <= 100 for t in offsets)
    assert late > 3 * early
    held = [t for t in offsets if t > 100]
    assert len(held) / (offsets[-1] - 100) == pytest.approx(20, rel=0.1)


def test_a_falling_ramp_is_planned_too():
    arrival = {
        "kind": "ramp",
        "from_rate_per_s": 20,
        "to_rate_per_s": 2,
        "duration_s": 50,
        "entries_per_call": 1,
    }
    offsets = [c.offset_us for c in plan(scenario(jobs=300, arrival=arrival))]
    assert offsets == sorted(offsets)
    assert len(offsets) == 300


def test_the_last_call_takes_the_rest_of_the_jobs():
    calls = plan(scenario(jobs=25, arrival={**STEADY_5, "entries_per_call": 10}))
    assert [c.entries for c in calls] == [10, 10, 5]
    assert [c.job_base for c in calls] == [0, 10, 20]


def test_a_burst_above_the_call_limit_is_split_and_plan_prints_each_size(capsys):
    calls = plan(scenario(jobs=250_000))
    assert [c.entries for c in calls] == [ENTRIES_MAX, ENTRIES_MAX, 50_000]
    assert {c.offset_us for c in calls} == {0}
    lines, _ = schedule(scenario(jobs=250_000))
    assert [line.split()[3] for line in lines[1:4]] == ["100000", "100000", "50000"]


def test_a_burst_of_exactly_the_limit_is_one_call():
    assert [c.entries for c in plan(scenario(jobs=ENTRIES_MAX))] == [ENTRIES_MAX]


def test_a_burst_splits_into_one_call_per_bundle_variant():
    shapes = [{"name": "echo", "aggregate": "digest_list", "bundle": {"variants": 3}}]
    calls = plan(scenario(jobs=10, shapes=shapes))
    assert [(c.variant, c.entries, c.job_base) for c in calls] == [(0, 4, 0), (1, 3, 4), (2, 3, 7)]


def test_a_burst_with_more_variants_than_jobs_skips_the_empty_calls():
    shapes = [{"name": "echo", "aggregate": "digest_list", "bundle": {"variants": 5}}]
    assert [c.entries for c in plan(scenario(jobs=2, shapes=shapes))] == [1, 1]


def test_steady_calls_take_the_bundle_variants_in_turn():
    shapes = [{"name": "echo", "aggregate": "digest_list", "bundle": {"variants": 2}}]
    calls = plan(scenario(jobs=5, shapes=shapes, arrival=STEADY_5))
    assert [c.variant for c in calls] == [0, 1, 0, 1, 0]


def test_tenants_share_the_jobs_by_weight_in_contiguous_numbers():
    tenants = [
        {"name": "acme", "shape": "echo", "weight": 3},
        {"name": "e2e", "shape": "echo", "weight": 1},
    ]
    calls = plan(scenario(jobs=40, tenants=tenants, arrival={**STEADY_5, "entries_per_call": 5}))
    by_tenant = {t: [c for c in calls if c.tenant == t] for t in ("acme", "e2e")}
    assert sum(c.entries for c in by_tenant["acme"]) == 30
    assert sum(c.entries for c in by_tenant["e2e"]) == 10
    assert by_tenant["e2e"][0].job_base == 30
    assert [c.call_index for c in calls] == list(range(len(calls)))
    assert {c.tenant for c in calls[:4]} == {"acme", "e2e"}


@pytest.mark.parametrize(
    ("total", "weights", "expected"),
    [(10, [1, 1, 1], [4, 3, 3]), (7, [1, 0.5], [5, 2]), (0, [1, 1], [0, 0]), (5, [1], [5])],
)
def test_apportion_uses_the_largest_remainder(total, weights, expected):
    assert apportion(total, weights) == expected


def test_the_hold_depth_headroom_defaults_to_20_percent_of_k():
    arrival = scenario(arrival={"kind": "hold-depth", "k": 500}).arrival
    assert hold_policy(arrival).headroom == 100
    explicit = scenario(arrival={"kind": "hold-depth", "k": 500, "headroom": 7}).arrival
    assert hold_policy(explicit).headroom == 7


def test_a_hold_depth_plan_hashes_the_policy_and_nothing_else():
    def digest(**changes) -> str:
        arrival = {"kind": "hold-depth", "k": 500, "headroom": 50, "poll_s": 2.0, "max_call": 800}
        lines, hashed = schedule(scenario(arrival={**arrival, **changes}))
        assert f"sha256 {hashed}" in lines
        return hashed

    base = digest()
    assert digest(calls_in_flight=2) == base
    for change in ({"k": 501}, {"headroom": 51}, {"poll_s": 3.0}, {"max_call": 799}):
        assert digest(**change) != base
    assert digest() == base


def test_a_hold_depth_plan_has_no_calls():
    with pytest.raises(ValueError, match="hold-depth"):
        plan(scenario(arrival={"kind": "hold-depth", "k": 5}))
