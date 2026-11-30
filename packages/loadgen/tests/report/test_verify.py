"""`reconcile --verify` reads the summary of a sample of the succeeded jobs, and refuses before it
reads anything when the run directory cannot be trusted, or the run is large or has no summary."""

import json

import pytest
from dsy_loadgen import verify
from dsy_loadgen.cli import main
from dsy_loadgen.ledger import read
from dsy_loadgen.models import Scenario

from .conftest import SCENARIO


@pytest.fixture(autouse=True)
def store(api, monkeypatch):
    monkeypatch.setattr(verify, "store_reader", lambda endpoint: api.store.get)


def reconcile(*argv, api):
    return main(["reconcile", *argv, "--control-endpoint", api.control_endpoint])


def summary_of(directory, index=0) -> bytes:
    lines, _ = read(directory.ledger)
    scenario = Scenario.model_validate_json(directory.scenario.read_bytes())
    request = next(x for x in lines if x.kind == "request")
    return json.dumps(verify.expected_for(scenario, request, index)).encode()


def succeed(api, run_id, data: bytes):
    job = api.jobs_of("acme", f"s-{run_id}-0")[0]
    api.set_status("acme", job.job_id, "succeeded")
    api.set_results("acme", job.job_id, {"agg": data}, kind="summary")


def test_the_right_summary_is_completed_and_a_wrong_one_is_unexpected_with_its_field(
    api, submit, capsys
):
    directory = submit("v1", per_call=1, scenario=SCENARIO)
    succeed(api, "v1", summary_of(directory))
    assert reconcile("v1", "--verify", "1.0", api=api) == 0
    assert "completed: 1" in capsys.readouterr().out
    assert api.store.read_count == 1

    wrong = json.loads(summary_of(directory))
    wrong["inputs"] = 9
    succeed(api, "v1", json.dumps(wrong).encode())
    assert reconcile("v1", "--verify", "1.0", api=api) == 1
    out = capsys.readouterr().out
    assert "unexpected: 1" in out
    assert "inputs is 9, expected 1" in out


def test_only_the_sampled_jobs_are_read(api, submit):
    directory = submit("v2", per_call=4, scenario=SCENARIO)
    for job in api.jobs_of("acme", "s-v2-0"):
        index = int(job.key.rsplit("/", 1)[1])
        api.set_status("acme", job.job_id, "succeeded")
        api.set_results("acme", job.job_id, {"agg": summary_of(directory, index)}, kind="summary")
    assert reconcile("v2", "--verify", "0.25", api=api) == 0
    assert api.store.read_count == 1


def test_two_result_references_for_one_task_are_duplicated(api, submit):
    directory = submit("v3", per_call=1, scenario=SCENARIO)
    succeed(api, "v3", summary_of(directory))
    job = api.jobs_of("acme", "s-v3-0")[0]
    job.results = [*job.results, job.results[0]]
    assert reconcile("v3", "--verify", "1.0", api=api) == 1
    assert json.loads((directory.path / "reconcile.json").read_text())["counts"]["duplicated"] == 1


def test_a_summary_that_does_not_hash_to_its_reference_is_unexpected(api, submit):
    directory = submit("v4", per_call=1, scenario=SCENARIO)
    succeed(api, "v4", summary_of(directory))
    job = api.jobs_of("acme", "s-v4-0")[0]
    api.store.put(job.results[0].uri, b"{}")
    assert reconcile("v4", "--verify", "1.0", api=api) == 1
    assert json.loads((directory.path / "reconcile.json").read_text())["counts"]["unexpected"] == 1


def test_above_the_scale_limit_it_is_refused_and_reads_no_object_while_plain_reconcile_runs(
    api, submit, capsys
):
    submit("big", per_call=2_001, scenario=SCENARIO)
    api.calls.clear()
    assert reconcile("big", "--verify", "0.01", api=api) == 2
    assert "verify-above-scale" in capsys.readouterr().err
    assert api.store.read_count == 0
    assert sum(api.calls.values()) == 0
    assert reconcile("big", api=api) == 0
    assert "in_progress: 2001" in capsys.readouterr().out
    assert api.store.read_count == 0


def test_a_shape_with_no_aggregate_is_refused(api, submit, capsys):
    scenario = {**SCENARIO, "shapes": [{"name": "sim", "aggregate": "none"}]}
    submit("v5", per_call=1, scenario=scenario)
    assert reconcile("v5", "--verify", "1.0", api=api) == 2
    assert "verify-without-aggregate" in capsys.readouterr().err
    assert api.store.read_count == 0


def test_an_edited_scenario_is_refused(api, submit, capsys):
    directory = submit("v6", per_call=1, scenario=SCENARIO)
    directory.scenario.write_text(json.dumps({**SCENARIO, "seed": 8}))
    assert reconcile("v6", "--verify", "1.0", api=api) == 2
    assert "scenario-changed" in capsys.readouterr().err
    assert api.store.read_count == 0


def test_a_rebuilt_template_that_differs_from_the_run_line_is_refused(api, submit):
    directory = submit("v7", per_call=1, scenario=SCENARIO)
    lines, _ = read(directory.ledger)
    with pytest.raises(verify.Refused) as refusal:
        verify.check(lines, directory.path, templates=lambda scenario: ["b" * 64])
    assert refusal.value.code == "scenario-changed"
    assert verify.check(lines, directory.path, templates=lambda scenario: ["a" * 64])


def test_a_run_without_a_scenario_copy_is_refused(api, submit, capsys):
    submit("v8", per_call=1)
    assert reconcile("v8", "--verify", "1.0", api=api) == 2
    assert "scenario-changed" in capsys.readouterr().err


@pytest.mark.parametrize("fraction", ["0", "1.5", "-1"])
def test_a_fraction_outside_zero_to_one_is_a_usage_error(api, submit, fraction):
    submit("v9", per_call=1, scenario=SCENARIO)
    assert reconcile("v9", "--verify", fraction, api=api) == 2


def test_the_sample_is_seeded_and_at_least_one():
    keys = [f"k{n}" for n in range(1_000)]
    assert verify.sample_of(keys, 0.01, 7) == verify.sample_of(keys, 0.01, 7)
    assert len(verify.sample_of(keys, 0.01, 7)) == 10
    assert len(verify.sample_of(keys, 0.0001, 7)) == 1
    assert verify.sample_of(keys, 0, 7) == frozenset()


def test_the_seed_of_a_job_is_the_documented_hash():
    import hashlib

    digest = hashlib.sha256(b"7:3").digest()
    assert verify.seed_of(7, 3) == int.from_bytes(digest[:8], "big") & (2**53 - 1)
