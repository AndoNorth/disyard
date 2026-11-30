"""The scenario and ledger models hold the keys of the contract, and the schemas say so."""

import json
from pathlib import Path

import pytest
from dsy_loadgen.models import SCENARIO_SCHEMA, Ledger, Scenario
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[3]
SCENARIO = {
    "schema": SCENARIO_SCHEMA,
    "name": "x",
    "seed": 1,
    "tenants": [{"name": "acme", "shape": "s"}],
    "shapes": [{"name": "s"}],
    "arrival": {"kind": "burst"},
    "jobs": 1,
}


def test_a_scenario_takes_the_defaults_of_the_contract():
    scenario = Scenario.model_validate(SCENARIO)
    assert (scenario.platform, scenario.verify, scenario.arrival.calls_in_flight) == ("ci", 0.0, 1)
    assert (scenario.tenants[0].priority_class, scenario.tenants[0].job_class) == (
        "standard",
        "short",
    )
    assert scenario.observers.grafana.mode == "auto"
    assert scenario.observers.prometheus.wait_timeout_s == 600


@pytest.mark.parametrize(
    "kind, keys",
    [
        ("burst", set()),
        ("steady", {"rate_per_s", "entries_per_call", "process"}),
        ("ramp", {"from_rate_per_s", "to_rate_per_s", "duration_s", "entries_per_call"}),
        ("hold-depth", {"k", "headroom", "poll_s", "max_call"}),
    ],
)
def test_each_arrival_kind_has_its_own_keys_beside_calls_in_flight(kind, keys):
    schema = json.loads((ROOT / "contracts/load/scenario.schema.json").read_text())
    arrival = next(
        d for d in schema["$defs"].values() if d["properties"].get("kind", {}).get("const") == kind
    )
    assert set(arrival["properties"]) == {"kind", "calls_in_flight", *keys}


def test_the_burst_does_not_take_the_keys_of_another_kind():
    with pytest.raises(ValidationError):
        Scenario.model_validate({**SCENARIO, "arrival": {"kind": "burst", "rate_per_s": 5}})


def test_a_scenario_with_a_key_the_contract_lacks_is_refused():
    with pytest.raises(ValidationError):
        Scenario.model_validate({**SCENARIO, "tenant": []})


def test_a_ledger_line_is_told_by_its_kind():
    note = {"kind": "note", "ts": "2026-11-30T10:00:00Z", "run_id": "r", "text": "hello"}
    assert Ledger.model_validate(note).root.text == "hello"
    with pytest.raises(ValidationError):
        Ledger.model_validate({**note, "kind": "heartbeat"})
