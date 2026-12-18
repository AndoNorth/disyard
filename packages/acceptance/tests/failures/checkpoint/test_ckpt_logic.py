"""The rules of the checkpoint scenarios that need no cluster: what a record takes from a scenario's
own lines, the invariants read from a job, and the kills of a seeded run (issue C.1 and C.2)."""

from dsy_acceptance.failures.checkpoint import harness, variants

# Lines of the worker kill and the compressed run as the 11 Dec evidence of the checkpoint epic
# records them.
KILL_LINES = [
    "job 0b9f2a64-6c5d-4d0e-9f77-0a1d4c5e8b21",
    "killing pod simulate-worker-774574749-74phh hard at heartbeat progress 0.502",
    "progress at the kill 0.503, resumed 0.450",
    "lost 0.053, allowed 0.200",
]
COMPRESSED_LINES = [
    "job 7d1c3e90-1111-4a2b-8c3d-5e6f7a8b9c0d",
    "day 1: lost 0.0001",
    "day 9: lost 0.0047",
    "largest lost progress 0.0047 of 29 kills, allowed 0.0583",
]


def test_the_lost_progress_of_a_scenario_is_the_largest_its_lines_report():
    assert harness.lost_progress(KILL_LINES) == 0.053
    assert harness.lost_progress(COMPRESSED_LINES) == 0.0047
    assert harness.lost_progress(["job x", "job succeeded"]) is None


def test_the_job_of_a_scenario_is_named_in_its_first_job_line():
    assert harness.job_of(KILL_LINES) == "0b9f2a64-6c5d-4d0e-9f77-0a1d4c5e8b21"
    assert harness.job_of(["no job here"]) is None


def test_a_missed_loss_expectation_breaks_the_loss_invariant_and_no_other():
    missed = ["a hard kill loses at most one interval plus one heartbeat period"]
    assert not harness.loss_held(missed)
    assert harness.loss_held(["the job succeeded"])


def test_a_job_that_completed_once_under_its_last_attempt_holds_every_invariant():
    assert harness.held("succeeded", 1, 1, "a2r1", "a2r1", {"a1r0", "a2r1"}) == {
        "no_job_lost": True,
        "no_job_doubled": True,
        "outputs_per_attempt": True,
    }


def test_each_broken_job_fact_breaks_its_own_invariant():
    base = ("succeeded", 1, 1, "a2r1", "a2r1", {"a2r1"})
    assert not harness.held("paused", *base[1:])["no_job_lost"]
    assert not harness.held(base[0], 2, 1, *base[3:])["no_job_doubled"]
    assert not harness.held(base[0], 1, 2, *base[3:])["no_job_doubled"]
    assert not harness.held(*base[:3], "a1r0", "a2r1", base[5])["outputs_per_attempt"]
    assert not harness.held(*base[:3], "a2r1", "a2r1", {"a1r0"})["outputs_per_attempt"]


def test_the_same_seed_kills_at_the_same_states_and_another_seed_elsewhere():
    assert variants.kill_states(42, 3) == variants.kill_states(42, 3)
    assert variants.kill_states(42, 3) != variants.kill_states(43, 3)


def test_the_kills_of_a_run_rise_inside_the_span():
    marks = [m for m, _ in variants.kill_states(7, 3)]
    assert marks == sorted(marks)
    assert variants.KILL_FROM <= marks[0] and marks[-1] <= variants.KILL_TO


def test_a_ten_minute_job_checkpointing_every_minute_is_killed_three_times():
    assert variants.kill_count(600, 60) == 3
    assert variants.kill_count(30, 60) == 1


def test_the_seed_comes_from_the_environment_when_it_is_set():
    assert variants.seed_of({variants.SEED_ENV: "99"}) == 99


def test_a_loss_is_the_time_since_the_resumed_checkpoint_and_never_negative():
    assert variants.lost_s(1000.0, 1042.5) == 42.5
    assert variants.lost_s(1050.0, 1042.5) == 0.0
    assert variants.lost_s(None, 1042.5, real_s=600) == 600


def test_an_outage_takeover_is_the_attempt_after_the_first_timeout_on_the_same_pod():
    from types import SimpleNamespace as A

    attempts = [
        A(number=1, pod="simulate-worker-x", ended="timed_out:TIMEOUT_TYPE_HEARTBEAT"),
        A(number=2, pod="simulate-worker-x", ended="completed"),
    ]
    assert variants.after_timeout(attempts) == (attempts[0], attempts[1])
    assert variants.after_timeout(attempts[1:]) is None
