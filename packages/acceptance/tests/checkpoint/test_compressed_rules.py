"""What the compressed run concludes from what it read (spec 22, E.3): thirty simulated days,
a kill at each of the 29 day boundaries inside them, and a run that must stay under an hour."""

from dsy_acceptance.checkpoint import compressed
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


def test_a_run_over_the_line_or_short_of_kills_or_over_the_history_fails():
    ok = Result()
    compressed.judge(ok, 3000.0, 29, 1600, 10000)
    assert ok.failed == []
    slow, few, long = Result(), Result(), Result()
    compressed.judge(slow, 3600.0, 29, 1600, 10000)
    compressed.judge(few, 3000.0, 28, 1600, 10000)
    compressed.judge(long, 3000.0, 29, 10000, 10000)
    assert [len(r.failed) for r in (slow, few, long)] == [1, 1, 1]
