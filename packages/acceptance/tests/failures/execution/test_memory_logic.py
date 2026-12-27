"""memory_pending against stand-ins, without a cluster: the pool comes back as soon as the
re-schedule is seen and the alert is read once the job ended, so the alert's wait is not part of
the recovery. A run on preset ci read 1,901 s against the 1,845 s bound with that wait inside it."""

import contextlib
from types import SimpleNamespace

from dsy_acceptance.failures.execution import memory
from dsy_acceptance.failures.execution.surfaces import Job, QueueWait
from dsy_faults.cluster import Alert, Observation
from dsy_faults.record import path_in, read

# How long each wait of the scenario takes on the stand-in's clock, by the name of its state.
TAKES = {
    "the first wait timed out and the task was scheduled again": 1800.0,
    "the job ended": 50.0,
    "the schedule-to-start alert is firing": 60.0,
}


class Clock:
    """The scenario's clock, which moves only when a stand-in wait takes time."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return 1_798_000_000.0 + self.now


class Platform:
    """The surfaces and the cluster of one memory_pending run, which records the order of its scale
    calls and waits."""

    def __init__(self, clock: Clock):
        self.cluster = self
        self.clock = clock
        self.calls: list[str] = []
        self.alert_cause = None

    def scale(self, deployment, replicas):
        self.calls.append(f"scale to {replicas}")

    def wait_for(self, state, deadline_s):
        self.calls.append(state.name)
        self.clock.now += TAKES.get(state.name, 0.0)
        return Observation(True, "answered by the stand-in")

    def alerts(self):
        return [Alert(memory.ALERT, "firing", "2026-12-24T21:25:51Z")]

    def submit_task(self, simulate, memory_mib=None, seed=1):
        return Job("job", "failx-8ae38aea01d5", None, "e2e")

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
        return [], None


def test_the_alert_wait_is_not_part_of_the_recovery(monkeypatch, tmp_path):
    clock = Clock()
    platform = Platform(clock)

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

    record = read(path_in(tmp_path, "memory_pending"))
    assert record.durations.recovery_s == 1800.0 + 50.0
    assert platform.calls.index("scale to 1") < platform.calls.index("the job ended")
    assert platform.calls.index("the job ended") < platform.calls.index(
        "the schedule-to-start alert is firing"
    )
    assert f"{memory.ALERT} fired at 2026-12-24T21:25:51Z" in record.observed
