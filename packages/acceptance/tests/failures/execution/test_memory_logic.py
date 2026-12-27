"""memory_pending against stand-ins, without a cluster. A run on preset ci read 1,901 s against the
1,845 s bound with the alert's wait inside the recovery, and the bound is now set from the steps the
record times. The stand-in's history is Temporal's reading of a run of 27 Dec."""

import contextlib
from types import SimpleNamespace

from dsy_acceptance.failures.execution import memory
from dsy_acceptance.failures.execution.surfaces import Job, QueueWait, Span
from dsy_faults.cluster import Alert, Observation
from dsy_faults.record import path_in, read

# The simulate task's two schedulings, the aggregate and the workflow's close, in Unix seconds.
SPANS = [
    Span("sim", 1798394732.9421103, None, 1798396532.9452662),
    Span("sim", 1798396533.107354, 1798396549.2852278, 1798396601.4003959),
    Span("agg", 1798396601.6974807, 1798396601.7086287, 1798396608.0905209),
]
CLOSED = 1798396608.2852013
SCHEDULED = "the simulate task is scheduled and no worker started it"
RESCHEDULED = "the first wait timed out and the task was scheduled again"
ENDED = "the job ended"
ALERTED = "the schedule-to-start alert is firing"


class Clock:
    """The scenario's clock, which moves only when a stand-in wait takes time."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return SPANS[0].scheduled + self.now


class Platform:
    """The surfaces and the cluster of one memory_pending run. Each wait takes the time `takes`
    gives its state on the clock, and the order of the scale calls and waits is kept."""

    def __init__(self, clock: Clock, takes: dict[str, float]):
        self.cluster = self
        self.clock = clock
        self.takes = takes
        self.calls: list[str] = []
        self.alert_cause = None

    def scale(self, deployment, replicas):
        self.calls.append(f"scale to {replicas}")

    def wait_for(self, state, deadline_s):
        self.calls.append(state.name)
        self.clock.now += self.takes.get(state.name, 0.0)
        return Observation(True, "answered by the stand-in")

    def alerts(self):
        return [Alert(memory.ALERT, "firing", "2026-12-27T18:36:21Z")]

    def submit_task(self, simulate, memory_mib=None, seed=1):
        return Job("00b11697-7354-53fe-ac5f-4662c23ecd5b", "failx-0d450429d1d9", None, "e2e")

    def sim_waits(self, job):
        return [
            QueueWait(1800.0, False, "TIMEOUT_TYPE_SCHEDULE_TO_START"),
            QueueWait(3600.0, False, None),
        ]

    def status(self, job):
        return {"status": "succeeded"}

    def events(self, job):
        return [
            SimpleNamespace(type="dev.dsy.job.succeeded.v1", task_id=None, body="{}", attempt=None)
        ]

    def executions(self, job):
        return 1

    def spans(self, job):
        return SPANS, CLOSED


def run(monkeypatch, tmp_path, takes: dict[str, float]):
    clock = Clock()
    platform = Platform(clock, takes)

    @contextlib.contextmanager
    def live():
        yield platform

    monkeypatch.setattr(memory, "live", live)
    monkeypatch.setattr(memory, "time", clock)
    monkeypatch.setattr(memory, "deployment", lambda surfaces: {"spec": {"replicas": 1}})
    monkeypatch.setenv("DSY_FAILURES_RUN_DIR", str(tmp_path))
    monkeypatch.setenv("DSY_PRESET", "ci")
    monkeypatch.setenv("DSY_HOST", "test-host")
    monkeypatch.setenv("DSY_SHA", "0" * 40)
    memory.memory_pending()
    return platform, read(path_in(tmp_path, "memory_pending"))


def test_the_alert_wait_is_not_part_of_the_recovery(monkeypatch, tmp_path):
    """The sightings of the run of 24 Dec: the re-schedule 1,801 s after the first wait, the
    alert 24 s after that, and the job's end 74.8 s after the re-schedule as on 27 Dec."""
    takes = {RESCHEDULED: 1801.0, ALERTED: 24.0, ENDED: 74.8}
    platform, record = run(monkeypatch, tmp_path, takes)
    assert record.durations.recovery_s == 1801.0 + 74.8
    assert platform.calls.index("scale to 1") < platform.calls.index(ENDED)
    assert platform.calls.index(ENDED) < platform.calls.index(ALERTED)
    assert f"{memory.ALERT} fired at 2026-12-27T18:36:21Z" in record.observed


def test_the_first_wait_is_timed_by_temporal_not_by_the_sightings(monkeypatch, tmp_path):
    """The run of 27 Dec saw the first wait 0.9 s after Temporal scheduled it and the re-schedule
    0.7 s after the timeout, so its sightings were 1,799.8 s apart for a wait of 1,800.003 s."""
    takes = {SCHEDULED: 0.9, RESCHEDULED: 1799.8, ENDED: 74.8}
    _, record = run(monkeypatch, tmp_path, takes)
    assert record.verdict == "pass"
    assert "first timeout 1800 s, timed out 1800.0 s after it was scheduled" in record.observed


def test_the_steps_are_read_from_temporals_history():
    assert memory.steps(SPANS, CLOSED, {}) == (
        "steps from the first simulate scheduling: first wait timed out 1800.0 s, simulate "
        "scheduled again 1800.2 s, simulate started 1816.3 s, simulate ended 1868.5 s, aggregate "
        "scheduled 1868.8 s, aggregate started 1868.8 s, aggregate ended 1875.1 s, job closed "
        "1875.3 s"
    )
