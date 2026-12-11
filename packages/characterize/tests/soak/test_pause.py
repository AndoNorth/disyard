"""The deliberate pause of the 60 h job: where the plan puts it, and the record that a run of it
hands to C14, against a simulated clock and `FakeCluster`."""

import json
from pathlib import Path

import pytest
from dsy_characterize.soak import pause as ps
from dsy_characterize.soak import timetable as tt
from dsy_characterize.soak.criteria.c09_c15 import c14
from dsy_faults.fake import FakeCluster

HOUR = 3600
SEEDS = range(40)
C14_PASS = json.loads((Path(__file__).parent / "fixtures/c14_pass.json").read_text())["evidence"]


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


class JobsDouble:
    """A job that a seeded fault pauses `pause_after_s` in, whose slot frees `release_after_s`
    later, and that runs again `resume_after_s` after the resume is sent."""

    def __init__(
        self,
        clock: Clock,
        pause_after_s: float = 1100,
        release_after_s: float = 30,
        resume_after_s: float = 90,
        outcome: str = "resumed",
        ahead: list[str] | None = None,
    ):
        self.clock = clock
        self.pause_at = pause_after_s
        self.release_at = pause_after_s + release_after_s
        self.resume_after_s = resume_after_s
        self.outcome = outcome
        self.ahead = ahead or []
        self.resumed_sent_at: float | None = None
        self.windows: list[tuple[float, float]] = []

    def view(self, job_id: str) -> ps.JobView:
        t = self.clock.now()
        if self.resumed_sent_at is not None:
            running = t >= self.resumed_sent_at + self.resume_after_s
            return ps.JobView(ps.RUNNING if running else ps.PAUSED, 1 if running else 0)
        if t < self.pause_at:
            return ps.JobView(ps.RUNNING, 1)
        return ps.JobView(ps.PAUSED, 1 if t < self.release_at else 0)

    def resume_patched(self, job_id: str) -> str:
        self.resumed_sent_at = self.clock.now()
        return self.outcome

    def admitted_ahead(self, job_class: str, since_s: float, until_s: float) -> list[str]:
        self.windows.append((since_s, until_s))
        return self.ahead


def run(jobs: JobsDouble, clock: Clock, plan: ps.PausePlan, timeout_s: float = 600):
    cluster = FakeCluster()
    record = ps.run_pause(
        plan, "long-1", jobs, cluster, timeout_s, start=0.0, now=clock.now, sleep=clock.sleep
    )
    return record, cluster


def plan_at(at_s: int, hold_s: int = 1800) -> ps.PausePlan:
    return ps.PausePlan(at_s, hold_s, 1)


def test_the_same_seed_and_timetable_give_the_same_plan_and_another_seed_another_start():
    table = tt.generate(3)
    assert ps.plan(7, table) == ps.plan(7, table)
    assert len({ps.plan(s, table).at_s for s in SEEDS}) > 1


@pytest.mark.parametrize("seed", SEEDS)
def test_the_pause_lies_inside_the_long_job_clear_of_every_disruption_and_the_max_load_window(seed):
    table = tt.generate(seed)
    pause = ps.plan(seed, table)
    end = pause.at_s + pause.hold_s + ps.RESUME_MARGIN_S
    job_start, job_end = tt.long_job_window(table.length_s)
    assert pause.at_s >= job_start + ps.AFTER_START_S
    assert end <= job_end - ps.BEFORE_END_S
    for item in table.entries:
        assert end <= item.at_s or pause.at_s >= item.ends_at_s
    start, stop = table.max_load_window
    assert end <= start or pause.at_s >= stop


def test_a_run_too_short_for_the_long_job_to_pause_has_no_plan():
    with pytest.raises(ps.PauseError, match="no time"):
        ps.plan(1, tt.generate(1, length_s=2 * HOUR, rehearsal=True))


def test_a_run_records_each_step_of_the_pause_in_seconds_from_its_start():
    clock = Clock()
    record, _ = run(JobsDouble(clock), clock, plan_at(1000))
    assert record == {
        "job_id": "long-1",
        "class": "long",
        "paused_at_s": 1100,
        "slot_released_at_s": 1130,
        "resume_requested_at_s": 2900,
        "resumed_at_s": 2990,
        "admitted_ahead": [],
    }


def test_the_run_marks_the_dashboards_at_the_pause_and_the_resume():
    clock = Clock()
    _, cluster = run(JobsDouble(clock), clock, plan_at(1000))
    assert [a.split(": ", 1)[1] for a in cluster.annotations] == [
        "wait for the seeded fault",
        "paused, slot released",
        "resume with the patched bundle",
        "resumed",
    ]


def test_the_record_passes_c14_when_the_slot_freed_before_the_resume():
    clock = Clock()
    record, _ = run(JobsDouble(clock), clock, plan_at(1000))
    result = c14({"caps": C14_PASS["caps"], "pause": record})
    assert result.verdict == "pass"


def test_the_record_fails_c14_when_a_job_of_the_class_was_admitted_ahead_of_the_resume():
    clock = Clock()
    record, _ = run(JobsDouble(clock, ahead=["long-9"]), clock, plan_at(1000))
    result = c14({"caps": C14_PASS["caps"], "pause": record})
    assert result.verdict == "fail"
    assert "long-9 went ahead of the resume in its class" in result.detail


def test_admitted_jobs_are_read_between_the_resume_request_and_the_job_running_again():
    clock = Clock()
    jobs = JobsDouble(clock)
    run(jobs, clock, plan_at(1000))
    assert jobs.windows == [(2900, 2990)]


def test_a_job_that_never_pauses_is_an_error_naming_the_wait():
    clock = Clock()
    with pytest.raises(ps.PauseError, match="did not pause within 600 s"):
        run(JobsDouble(clock, pause_after_s=10**6), clock, plan_at(0))


def test_a_slot_that_stays_held_is_an_error_and_sends_no_resume():
    clock = Clock()
    jobs = JobsDouble(clock, pause_after_s=0, release_after_s=10**6)
    with pytest.raises(ps.PauseError, match="did not release its slot"):
        run(jobs, clock, plan_at(0))
    assert jobs.resumed_sent_at is None


def test_a_refused_resume_is_an_error_naming_the_answer():
    clock = Clock()
    with pytest.raises(ps.PauseError, match="answered refused"):
        run(JobsDouble(clock, pause_after_s=0, outcome="refused"), clock, plan_at(0))


def test_a_job_that_does_not_run_again_after_the_resume_is_an_error():
    clock = Clock()
    with pytest.raises(ps.PauseError, match="did not run again"):
        run(JobsDouble(clock, pause_after_s=0, resume_after_s=10**6), clock, plan_at(0))
