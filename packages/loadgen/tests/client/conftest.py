import copy

from dsy_loadgen.models import SCENARIO_SCHEMA, Scenario

BASE = {
    "schema": SCENARIO_SCHEMA,
    "name": "t",
    "seed": 11,
    "tenants": [{"name": "acme", "shape": "echo"}],
    "shapes": [{"name": "echo", "aggregate": "digest_list"}],
    "arrival": {"kind": "burst"},
    "jobs": 10,
}


def document(**changes) -> dict:
    return {**copy.deepcopy(BASE), **changes}


def scenario(**changes) -> Scenario:
    return Scenario.model_validate(document(**changes))
