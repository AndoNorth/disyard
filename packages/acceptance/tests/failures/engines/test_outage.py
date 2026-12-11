"""The verdict of an engine outage run, against a platform that follows what the cluster shows.

Intent: issue #1020, E.1 acceptance: a long outage records a new attempt for the in-flight tasks and
the job `succeeded` once, a short one records zero re-runs, and the lengths come from the heartbeat
timeout of the contract. The scenario catalogue's `engine_appdb_long` entry narrows the long case:
the heartbeats do not need the app database, so its long outage re-runs nothing. The catalogue's
bound for a long outage ends when every in-flight task started its new attempt.
"""

from datetime import UTC, datetime, timedelta

import pytest
from dsy_acceptance.failures.engines import outage
from dsy_acceptance.failures.engines.outage import ENGINES, JobEvidence, run_outage
from dsy_faults import FakeCluster, Observation
from dsy_faults.runner import catalogue

ENTRIES = {e.id: e for e in catalogue() if e.issue == "E.1"}
DOWN_AT = datetime(2026, 12, 6, 6, 20, tzinfo=UTC)
# When the in-flight attempt and its re-run began, relative to the engine going down.
FIRST_S, AGAIN_S = -40.0, 150.0


class Clock:
    """Each read is five seconds later, as the waits of a `FakeCluster` count their steps."""

    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 5.0
        return self.now


class FakePlatform:
    def __init__(self, rerun: bool, doubled: bool = False, stale: bool = False):
        self.rerun, self.doubled, self.stale = rerun, doubled, stale
        self.scaled: list[tuple[str, int]] = []
        self.jobs: list[str] = []

    def submit(self, count):
        self.jobs = [f"job-{n}" for n in range(count)]
        return self.jobs

    def simulating(self, job_ids):
        return job_ids[:1]

    def engine(self, engine, replicas):
        self.scaled.append((engine.workload, replicas))

    def engine_ready(self, engine):
        return Observation(self.scaled[-1][1] == 1, "ready")

    def rerunning(self, job_ids):
        return job_ids[:1] if self.rerun else []

    def finished(self, job_ids):
        return Observation(True, "ended")

    def read(self, job_ids):
        out = []
        for n, job_id in enumerate(job_ids):
            attempts = [1, 2] if self.rerun and n == 0 else [1]
            began = [DOWN_AT + timedelta(seconds=s) for s in (FIRST_S, AGAIN_S)][: len(attempts)]
            final = f"r0a{max(attempts)}"
            shown = "r0a1" if self.stale else final
            out.append(
                JobEvidence(
                    job_id=job_id,
                    status="succeeded",
                    started=attempts,
                    started_at=began,
                    succeeded_events=2 if self.doubled else 1,
                    executions=1,
                    result_attempt=shown,
                    result_uri=f"s3://results/acme/{job_id}/sim/{shown}/results.xml",
                )
            )
        return out

    def heartbeat_timeouts(self):
        return 1.0 if self.rerun and self.scaled else 0.0


def perform(entry_id, platform):
    engine, length = outage.parse(entry_id)
    entry = ENTRIES[entry_id]
    run = run_outage(
        entry, platform, FakeCluster(), engine, length, 2, clock=Clock(), now=lambda: DOWN_AT
    )
    return entry, engine, length, run


def test_a_long_outage_records_the_new_attempt_of_the_in_flight_task():
    platform = FakePlatform(rerun=True)
    entry, engine, length, run = perform("engine_temporal_long", platform)
    assert platform.scaled == [("temporal-frontend", 0), ("temporal-frontend", 1)]
    assert run.in_flight == ["job-0"] and run.reran == ["job-0"]
    assert all(outage.invariants(entry, run).values())
    sentences, as_expected = outage.observed(engine, length, run)
    assert as_expected
    assert "1 of 1 in-flight simulate tasks ran again" in sentences[1]


def test_a_long_outage_recovers_when_the_new_attempt_began_not_when_the_run_saw_it():
    _, _, _, run = perform("engine_tempdb_long", FakePlatform(rerun=True))
    assert run.recovery_s == AGAIN_S
    assert run.seen_s is not None and run.seen_s != AGAIN_S


def test_a_short_outage_with_no_re_run_is_as_expected_and_a_re_run_is_not():
    _, engine, length, quiet = perform("engine_appdb_short", FakePlatform(rerun=False))
    assert outage.observed(engine, length, quiet)[1]
    _, engine, length, disturbed = perform("engine_appdb_short", FakePlatform(rerun=True))
    sentences, as_expected = outage.observed(engine, length, disturbed)
    assert not as_expected and sentences[-1] == "expected nothing to re-run after the short outage"


def test_a_long_outage_that_re_runs_nothing_is_not_as_expected():
    _, engine, length, run = perform("engine_tempdb_long", FakePlatform(rerun=False))
    assert not outage.observed(engine, length, run)[1]


def test_a_long_app_database_outage_is_as_expected_only_when_nothing_re_runs():
    platform = FakePlatform(rerun=False)
    _, engine, length, quiet = perform("engine_appdb_long", platform)
    assert platform.scaled == [("appdb", 0), ("appdb", 1)]
    assert outage.observed(engine, length, quiet)[1]
    # The run did not wait for a new attempt that this outage never starts.
    assert quiet.missed is None
    _, engine, length, disturbed = perform("engine_appdb_long", FakePlatform(rerun=True))
    sentences, as_expected = outage.observed(engine, length, disturbed)
    assert not as_expected and sentences[-1] == "expected nothing to re-run after the long outage"


def test_a_job_completed_twice_breaks_the_doubled_invariant_only():
    entry, _, _, run = perform("engine_temporal_long", FakePlatform(rerun=True, doubled=True))
    assert outage.invariants(entry, run) == {
        "no_job_lost": True,
        "no_job_doubled": False,
        "outputs_per_attempt": True,
        "every_admitted_task_ran": True,
    }


def test_a_result_under_an_earlier_attempt_breaks_the_per_attempt_invariant():
    entry, _, _, run = perform("engine_temporal_long", FakePlatform(rerun=True, stale=True))
    assert outage.invariants(entry, run)["outputs_per_attempt"] is False


@pytest.mark.parametrize(
    ("scenario_id", "seconds"),
    [
        ("engine_temporal_short", 30),
        ("engine_appdb_short", 30),
        ("engine_tempdb_short", 30),
        ("engine_temporal_long", 120),
        ("engine_appdb_long", 120),
        ("engine_tempdb_long", 120),
    ],
)
def test_the_outage_is_half_and_twice_the_heartbeat_timeout_of_the_pools_contract(
    scenario_id, seconds
):
    engine, length = outage.parse(scenario_id)
    assert outage.outage_s(ENTRIES[scenario_id], length) == seconds
    assert engine in ENGINES.values()


def test_an_id_outside_the_six_is_refused():
    with pytest.raises(ValueError, match="control_in_outage"):
        outage.parse("control_in_outage")
