"""Repeats of a point: the median run, the spread and the noise flag.

Intent (issue R.2, contract rule of contracts/baseline): a point's report keeps the median run
chosen by the point's primary measurement and its spread, flags a spread over 10 percent as noisy,
and a point that ran once carries `single_run` and no spread. Every expected number below is worked
out from the inputs in the comment beside it.
"""

import importlib.util
from pathlib import Path

import pytest
from dsy_characterize.model import Measurement
from dsy_characterize.report import repeats
from dsy_characterize.report.repeats import RepeatError, summarize

CHECK = Path(__file__).resolve().parents[4] / "contracts/baseline/check.py"


def run(p50: float, other: float = 1.0) -> list[Measurement]:
    """One run: the primary measurement `jobs_per_s` with the given p50, then a second one."""

    def m(name: str, v: float) -> Measurement:
        return Measurement(
            name=name, unit="1/s", n=10, warmup_discarded=2, min=v, p50=v, p90=v, p99=v, max=v,
            mean=v, stdev=0.0, query="ledger:completed",
        )  # fmt: skip

    return [m("jobs_per_s", p50), m("latency_s", other)]


def test_three_runs_spread_4_percent_is_not_noisy():
    # p50 of 102, 98 and 100: median 100 is run 3, range 102 - 98 = 4, 4 / 100 = 4 percent.
    result = summarize([run(102), run(98), run(100)])
    assert (result.repeats.runs, result.repeats.median_run) == (3, 3)
    assert result.repeats.spread_pct == pytest.approx(4.0)
    assert result.repeats.noisy is False
    assert result.flags == []


def test_three_runs_spread_14_percent_is_noisy():
    # p50 of 100, 107 and 93: median 100 is run 1, range 107 - 93 = 14, 14 / 100 = 14 percent.
    result = summarize([run(100), run(107), run(93)])
    assert result.repeats.median_run == 1
    assert result.repeats.spread_pct == pytest.approx(14.0)
    assert result.repeats.noisy is True


def test_the_median_run_follows_the_primary_measurement_and_not_the_others():
    # The primary p50 is 10, 30, 20, so run 3 is the median. The second measurement is 5, 1, 9,
    # whose median 5 is run 1, so a point that chose by it would keep the wrong run.
    result = summarize([run(10, 5), run(30, 1), run(20, 9)])
    assert result.repeats.median_run == 3
    assert result.median[0].p50 == 20 and result.median[1].p50 == 9


def test_an_even_number_of_runs_keeps_the_lower_middle_run():
    # p50 of 40, 10, 30, 20 sort to 10, 20, 30, 40: the lower middle is 20, run 4.
    result = summarize([run(40), run(10), run(30), run(20)])
    assert result.repeats.median_run == 4
    # Range 40 - 10 = 30 over the kept 20 is 150 percent.
    assert result.repeats.spread_pct == pytest.approx(150.0)


def test_a_single_run_carries_single_run_and_no_spread():
    result = summarize([run(100)])
    assert result.repeats.model_dump() == {
        "runs": 1, "median_run": 1, "spread_pct": 0.0, "noisy": False,
    }  # fmt: skip
    assert result.flags == ["single_run"]


def test_runs_that_agree_exactly_have_no_spread_even_at_zero():
    result = summarize([run(0), run(0), run(0)])
    assert result.repeats.spread_pct == 0.0 and not result.repeats.noisy


@pytest.mark.parametrize(
    "runs, message",
    [
        ([], "no run"),
        ([[]], "no measurement"),
        ([run(1), [run(1)[0]]], "different things"),
        ([run(0), run(5), run(0)], "median p50 is 0"),
    ],
)
def test_runs_that_cannot_be_compared_are_refused_with_the_reason(runs, message):
    with pytest.raises(RepeatError, match=message):
        summarize(runs)


def test_the_noise_threshold_is_the_one_the_contract_loader_applies():
    spec = importlib.util.spec_from_file_location("baseline_check", CHECK)
    loader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loader)
    assert repeats.NOISE_PCT == loader.NOISE_PCT
