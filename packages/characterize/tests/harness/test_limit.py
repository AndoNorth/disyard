"""The limit detector over series recorded from real runs of Temporal and Postgres containers.

Intent: a characterization run reports the first limit it reached (spec section 4, issue H.2) and
aborts on a stall instead of waiting for an OOM kill that never comes. Spike S3b found that a
Temporal short of memory wedges with `OOMKilled` false, so the stalled series is the one where a
detector that reads only `OOMKilled` finds nothing.
"""

import json
from pathlib import Path

import pytest
from dsy_characterize.harness.limit import Limit, Sample, first_limit, oom_killed

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> tuple[str, list[Sample]]:
    recorded = json.loads((FIXTURES / f"{name}.json").read_text())
    return recorded["component"], [Sample(**s) for s in recorded["samples"]]


def test_stalled_run_is_a_memory_stall_that_an_oom_only_detector_misses():
    component, samples = load("stalled")

    assert oom_killed(component, samples) is None
    found = first_limit(component, samples)
    assert found is not None
    assert (found.component, found.signal) == ("temporal", "memory_stall")
    # The stall shows long before the run's end, where an OOM-only detector is still waiting.
    assert found.t < samples[-1].t - 600


def test_oom_killed_run():
    component, samples = load("oom_killed")

    assert first_limit(component, samples) == Limit("temporal", "oom_killed", samples[-1].t)


def test_full_disk_run_names_the_volume():
    component, samples = load("disk_full")

    found = first_limit(component, samples)
    assert found is not None
    assert (found.component, found.signal) == ("postgres_data", "disk_full")


def test_healthy_run_has_no_limit():
    component, samples = load("healthy")

    assert first_limit(component, samples) is None


@pytest.mark.parametrize(
    ("timeouts", "expected"),
    [(5, None), (6, "timeout_storm")],
)
def test_timeout_storm_fires_above_five_in_fifteen_minutes(timeouts, expected):
    # DsyHeartbeatTimeoutStorm: more than 5 timeouts in 15 minutes.
    component, samples = load("healthy")
    storm = [Sample(**{**s.__dict__, "timeouts_15m": timeouts}) for s in samples]

    found = first_limit(component, storm)
    assert (found.signal if found else None) == expected


def test_a_finished_run_with_nothing_in_flight_is_not_a_stall():
    component, samples = load("healthy")
    idle = [Sample(**{**s.__dict__, "in_flight": 0, "completed": 4000}) for s in samples]

    assert first_limit(component, idle) is None
