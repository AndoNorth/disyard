"""What the compressed run concludes from what it read (spec 22, E.3): thirty simulated days,
a kill at each of the 29 day boundaries inside them, and a run that must stay under an hour."""

from dsy_acceptance.checkpoint import compressed
from dsy_acceptance.checkpoint.progress import Loss
from dsy_acceptance.checkpoint.worker_kill import Result


def test_a_30_day_run_is_killed_at_29_day_boundaries_of_which_3_are_hard():
    days = compressed.kill_days()
    assert (len(days), days[0], days[-1]) == (29, 1, 29)
    assert [d for d in days if compressed.is_hard(d)] == [9, 19, 29]


def test_a_segment_is_6_simulated_hours_and_a_day_is_40_real_seconds():
    assert compressed.SEGMENT_S == 10
    assert compressed.DAY_S / compressed.PACE == 40


def test_the_straight_summary_follows_the_seed_and_the_simulated_length():
    def digest(seed: int, sim_seconds: int) -> str:
        return compressed.straight_summary(seed, sim_seconds)["digests"][0]["digest"]

    assert digest(3, 500) == digest(3, 500)
    assert len({digest(3, 500), digest(4, 500), digest(3, 501)}) == 3


def test_the_bound_on_one_kill_is_70_seconds_of_the_1200_second_run():
    # (10 s interval + 60 s heartbeat) / (2,592,000 / 2,160 = 1,200 s)
    assert round(compressed.loss_bound(), 4) == 0.0583


def judged(wall_s=3000.0, kills=29, history=1600, losses=None, infra_left=10) -> Result:
    losses = [Loss(0.5, 0.5)] * (kills - 1) + [Loss(0.504, 0.5)] if losses is None else losses
    out = Result()
    compressed.judge(out, wall_s, kills, history, 10000, losses, infra_left, 10)
    return out


def test_a_clean_run_passes():
    assert judged().failed == []


def test_a_run_over_the_line_or_short_of_kills_or_over_the_history_fails():
    assert [len(judged(wall_s=3600.0).failed), len(judged(history=10000).failed)] == [1, 1]
    assert len(judged(kills=28).failed) == 1


def test_a_kill_that_lost_more_than_the_bound_fails_and_the_largest_is_found():
    losses = [Loss(0.5, 0.5)] * 28 + [Loss(0.70, 0.60)]
    assert compressed.largest_loss(losses) == Loss(0.70, 0.60)
    assert len(judged(losses=losses).failed) == 1
    assert judged(losses=[Loss(0.5, 0.5)] * 28 + [Loss(0.58, 0.55)]).failed == []


def test_a_spent_infrastructure_cap_fails():
    assert len(judged(infra_left=9).failed) == 1


def attempt(number, pod, ended="failed:stopped"):
    from dsy_acceptance.checkpoint.history import Attempt

    return Attempt(number, 0, pod, ended, None, None, None)


def test_the_takeover_of_a_killed_pod_is_the_attempt_after_its_last_and_is_found_once_scheduled():
    # A graceful delete ends the killed pod's attempt `stopped`, like each segment before it.
    first, second, last_on_a = attempt(1, "a"), attempt(2, "a"), attempt(3, "a")
    assert compressed.takeover([first, second, last_on_a], "a") is None
    scheduled = attempt(4, None, "open")
    assert compressed.takeover([first, second, last_on_a, scheduled], "a") == (last_on_a, scheduled)
    assert compressed.takeover([first], "b") is None


def test_a_kill_loses_the_run_time_since_its_checkpoint_at_the_runs_pace():
    # 5 s at 2,160 simulated seconds a second of a 2,592,000 s run
    assert round(compressed.lost_progress(105.0, 100.0), 6) == round(5 / 1200, 6)
    assert compressed.lost_progress(100.0, 103.0) == 0.0


def test_a_kill_whose_takeover_found_no_checkpoint_lost_the_whole_run_so_far():
    attempts = [attempt(1, "a", "timed_out:TIMEOUT_TYPE_HEARTBEAT"), attempt(2, None, "open")]
    assert compressed.kill_loss(None, attempts, "a", 100.0) == Loss(1.0, 0.0)


def test_a_run_whose_kills_all_lost_nothing_did_not_measure_the_loss():
    assert len(judged(losses=[Loss(0.5, 0.5)] * 29).failed) == 1


def test_a_hard_kill_waits_half_an_interval_after_its_checkpoint_and_a_graceful_one_does_not():
    assert [compressed.hold_s(day) for day in (8, 9, 10, 19)] == [0.0, 5.0, 0.0, 5.0]
