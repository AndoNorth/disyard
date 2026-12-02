"""`aggregate` lists the results of every job of a run in one index object, submits one
aggregate-only job over it, and with `--verify` compares its summary with the expected one."""

import json
import random
import threading
import time

import pytest
from dsy_dispatchapi.limits import Limits
from dsy_jobcheck import validate
from dsy_loadgen import aggregate_only as agg
from dsy_loadgen import verify
from dsy_loadgen.cli import main
from dsy_loadgen.client import BACKOFF_S
from dsy_loadgen.ledger import read
from dsy_loadgen.models import Scenario
from dsy_loadgen.reconcile import Reads, SystemClock
from dsy_loadgen.status import ApiError
from dsy_loadgen.validate import limits_profile

from .conftest import SCENARIO

CHECK_FAILED = 1
AGG_JOB = "11111111-2222-4333-8444-555555555555"


@pytest.fixture(autouse=True)
def store(api, monkeypatch):
    monkeypatch.setattr(verify, "store_reader", lambda endpoint: api.store.get)


def aggregate(*argv, api):
    return main(["aggregate", *argv, "--control-endpoint", api.control_endpoint])


def finish_jobs(api, run_id, count):
    for job in api.jobs_of("acme", f"s-{run_id}-0"):
        api.set_status("acme", job.job_id, "succeeded", results={"c0-sim": b"{}"})
    assert len(api.jobs_of("acme", f"s-{run_id}-0")) == count


def aggregate_job(api, directory):
    lines, _ = read(directory.ledger)
    note = [line for line in lines if line.kind == "note"][-1].text
    return api.job("acme", note.split()[2])


def expected_over(directory) -> dict:
    lines, _ = read(directory.ledger)
    scenario = Scenario.model_validate_json(directory.scenario.read_bytes())
    return agg.expected_summary("digest_list", scenario, agg.jobs_of(lines, None))


def result_job(n: int) -> tuple[str, str, list[dict]]:
    job_id = f"{n:08x}-0000-4000-8000-000000000000"
    producer = {"job": job_id, "task": "c0-sim", "attempt": "r0a1"}
    sha = f"{n:064x}"
    uri = f"s3://dsy-results/{job_id}/c0-sim/result.json"
    return job_id, "succeeded", [
        {"uri": uri, "sha256": sha, "size": 2, "name": "result.json", "kind": "result",
         "producer": producer}
    ]  # fmt: skip


def test_the_index_of_a_thousand_jobs_is_sorted_stable_and_its_job_is_valid():
    jobs = [result_job(n) for n in range(1_000)]
    sorted_run = agg.build(agg.index_entries(jobs), "acme", AGG_JOB)
    random.Random(1).shuffle(jobs)
    shuffled_run = agg.build(agg.index_entries(jobs), "acme", AGG_JOB)
    assert sorted_run == shuffled_run
    tasks = [json.loads(line)["task"] for line in sorted_run[0].splitlines()[1:]]
    assert len(tasks) == 1_000
    assert tasks == sorted(tasks)

    document = agg.template(sorted_run[1], "digest_list")
    codes = {i.code for i in validate(json.dumps(document).encode(), limits_profile("ci")).issues}
    assert not codes & {"index-and-inputs", "index-job-not-alone"}
    assert validate(json.dumps(document).encode(), limits_profile("ci")).ok


def test_a_job_that_did_not_succeed_stops_the_index():
    jobs = [result_job(1), ("j2", "running", [])]
    with pytest.raises(agg.AggregateError, match="running"):
        agg.index_entries(jobs)


def test_the_right_summary_reads_one_object_and_exits_0_and_a_wrong_one_exits_1_with_its_field(
    api, submit, capsys
):
    directory = submit("a1", per_call=10, scenario=SCENARIO)
    finish_jobs(api, "a1", 10)
    assert aggregate("a1", api=api) == 0
    assert "10 jobs" in capsys.readouterr().out
    assert api.store.read_count == 0

    job = aggregate_job(api, directory)
    right = json.dumps(expected_over(directory)).encode()
    api.set_status("acme", job.job_id, "succeeded", results={"agg": right})
    api.set_results("acme", job.job_id, {"agg": right}, kind="summary")
    assert aggregate("a1", "--verify", api=api) == 0
    assert api.store.read_count == 1

    wrong = expected_over(directory)
    wrong["inputs"] = 9
    api.set_results("acme", job.job_id, {"agg": json.dumps(wrong).encode()}, kind="summary")
    assert aggregate("a1", "--verify", api=api) == CHECK_FAILED
    assert "inputs is 9, expected 10" in capsys.readouterr().err


def test_a_second_run_finds_the_same_job_a_duplicate(api, submit, capsys):
    submit("a2", per_call=3, scenario=SCENARIO)
    finish_jobs(api, "a2", 3)
    assert aggregate("a2", api=api) == 0
    assert aggregate("a2", api=api) == 0
    out = capsys.readouterr().out
    assert " accepted:" in out
    assert " duplicate:" in out


def test_verify_above_the_scale_limit_is_refused_before_any_read(api, submit, capsys):
    submit("a3", per_call=verify.VERIFY_MAX_JOBS + 1, scenario=SCENARIO)
    api.calls.clear()
    assert aggregate("a3", "--verify", api=api) == 2
    assert "verify-above-scale" in capsys.readouterr().err
    assert api.store.read_count == 0
    assert sum(api.calls.values()) == 0


def test_an_edited_scenario_is_refused_before_any_read(api, submit, capsys):
    directory = submit("a4", per_call=1, scenario=SCENARIO)
    directory.scenario.write_text(json.dumps({**SCENARIO, "seed": 8}))
    assert aggregate("a4", "--verify", api=api) == 2
    assert "scenario-changed" in capsys.readouterr().err


def test_a_shape_that_is_itself_aggregate_only_can_be_aggregated(api, submit):
    scenario = {**SCENARIO, "shapes": [{"name": "sim", "aggregate": "none"}]}
    submit("a5", per_call=2, scenario=scenario)
    finish_jobs(api, "a5", 2)
    assert aggregate("a5", api=api) == 0


def test_the_job_reads_run_at_the_in_flight_cap_and_the_rate_is_reported(api, monkeypatch):
    in_flight, peak, lock = 0, 0, threading.Lock()

    def job(self, tenant, job_id):
        nonlocal in_flight, peak
        with lock:
            in_flight += 1
            peak = max(peak, in_flight)
        time.sleep(0.002)
        with lock:
            in_flight -= 1
        return {"status": "succeeded", "results": []}

    monkeypatch.setattr(Reads, "job", job)
    ids = [str(n) for n in range(400)]
    jobs, rate = agg.read_jobs(Reads("x", "y"), "acme", ids, SystemClock())
    assert len(jobs) == 400
    assert peak == agg.READ_IN_FLIGHT
    assert f"read 400 jobs in {rate.seconds:.2f} s" in rate.line()
    assert "reads/s" in rate.line()


def test_a_slow_rate_names_the_revisit_issue():
    assert "revisit" in agg.Rate(reads=10, seconds=10).line()
    assert "revisit" not in agg.Rate(reads=1_000, seconds=1).line()


class StepClock:
    def __init__(self):
        self.slept: list[float] = []

    def now(self) -> float:
        return float(len(self.slept))

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)


def test_a_job_read_refused_for_too_many_calls_is_read_again_after_a_backoff(api, submit, capsys):
    submit("a6", per_call=4, scenario=SCENARIO)
    finish_jobs(api, "a6", 4)
    api.fail("job", "TOO_MANY_CALLS", times=3)
    clock = StepClock()
    reads = Reads(f"http://{api.dispatch_endpoint}", f"http://{api.control_endpoint}")
    ids = [job.job_id for job in api.jobs_of("acme", "s-a6-0")]
    jobs, _ = agg.read_jobs(reads, "acme", ids, clock)
    assert len(jobs) == 4
    assert sorted(clock.slept) and set(clock.slept) <= set(BACKOFF_S)


def test_aggregate_exits_0_when_a_job_read_is_refused_for_too_many_calls(api, submit, capsys):
    submit("a7", per_call=4, scenario=SCENARIO)
    finish_jobs(api, "a7", 4)
    api.fail("job", "TOO_MANY_CALLS", times=2)
    assert aggregate("a7", api=api) == 0
    assert "4 jobs" in capsys.readouterr().out


def test_a_job_read_that_stays_refused_fails_with_the_api_answer(api, submit, capsys):
    submit("a8", per_call=1, scenario=SCENARIO)
    finish_jobs(api, "a8", 1)
    api.fail("job", "TOO_MANY_CALLS", times=None)
    reads = Reads(f"http://{api.dispatch_endpoint}", f"http://{api.control_endpoint}")
    clock = StepClock()
    ids = [job.job_id for job in api.jobs_of("acme", "s-a8-0")]
    with pytest.raises(ApiError, match="TOO_MANY_CALLS"):
        agg.read_jobs(reads, "acme", ids, clock)
    assert clock.slept == list(BACKOFF_S)


def test_the_reads_in_flight_stay_below_the_api_cap_per_process():
    assert agg.READ_IN_FLIGHT < Limits().requests
