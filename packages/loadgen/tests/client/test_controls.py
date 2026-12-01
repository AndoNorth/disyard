"""`run` fires the `controls` of a scenario while it sends, and returns after the last."""

import json
import time

import pytest
from dsy_loadgen.cli import main
from dsy_loadgen.client import ClientError, execute
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.testing import FakeApi

from .conftest import document, scenario

RUN = "c1"
PAUSE_RESUME = [
    {"at_s": 0.3, "action": "pause", "selector": {}},
    {"at_s": 0.9, "action": "resume"},
]


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))


def argv(tmp_path, api, controls, *extra):
    path = tmp_path / "scenario.json"
    shapes = [{"name": "echo", "level": 1, "workload": "cpu_burn", "checkpoint": True}]
    path.write_text(
        json.dumps(
            document(
                jobs=3,
                shapes=shapes,
                controls=controls,
                observers={"prometheus": {"mode": "off"}, "grafana": {"mode": "off"}},
            )
        )
    )
    return [
        "run", str(path), "--run-id", RUN, "--endpoint", api.dispatch_endpoint,
        "--control-endpoint", api.control_endpoint, *extra,
    ]  # fmt: skip


def controls_of(run_id=RUN):
    return [line for line in read(RunDir(run_id).ledger)[0] if line.kind == "control"]


def test_run_fires_the_scheduled_controls_and_waits_for_the_last(tmp_path):
    with FakeApi() as api:
        started = time.monotonic()
        assert main(argv(tmp_path, api, PAUSE_RESUME)) == 0
        took = time.monotonic() - started
        assert took >= 0.9
        assert api.calls["control-job"] == 6
        assert {j.status for j in api.jobs_of("acme", f"t-{RUN}-0")} == {"accepted"}
    first, second = controls_of()
    assert (first.action, first.counts.applied) == ("pause", 3)
    assert (second.action, second.counts.applied) == ("resume", 3)
    assert [x.kind for x in read(RunDir(RUN).ledger)[0]].count("observation") == 2


def test_a_resumed_run_does_not_fire_a_control_again(tmp_path):
    with FakeApi() as api:
        assert main(argv(tmp_path, api, PAUSE_RESUME)) == 0
        before = api.calls["control-job"]
        assert main(["run", "--resume", RUN, "--endpoint", api.dispatch_endpoint,
                     "--control-endpoint", api.control_endpoint]) == 0  # fmt: skip
        assert api.calls["control-job"] == before
    assert [c.action for c in controls_of()] == ["pause", "resume"]


def test_a_scenario_with_controls_needs_a_control_endpoint(tmp_path):
    with FakeApi() as api, pytest.raises(ClientError, match="control endpoint"):
        execute(scenario(controls=PAUSE_RESUME), RUN, api.dispatch_endpoint, RunDir(RUN))
