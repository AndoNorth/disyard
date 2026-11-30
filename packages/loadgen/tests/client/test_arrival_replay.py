"""`dsy-load plan` prints the same bytes for the same scenario, on every run and every platform."""

import hashlib
import json

import pytest
from dsy_loadgen.cli import main

from .conftest import document

STEADY = document(
    name="steady",
    seed=20260101,
    jobs=2000,
    arrival={"kind": "steady", "rate_per_s": 5, "entries_per_call": 10},
)
RAMP = document(
    name="ramp",
    seed=7,
    jobs=3000,
    arrival={
        "kind": "ramp",
        "from_rate_per_s": 1,
        "to_rate_per_s": 20,
        "duration_s": 120,
        "entries_per_call": 50,
    },
)
BURST = document(name="burst", seed=3, jobs=250_000)
FIXED = document(
    name="fixed",
    jobs=100,
    arrival={"kind": "steady", "rate_per_s": 4, "entries_per_call": 10, "process": "fixed"},
)

# The sha256 of the plan output, pinned so that a host whose arithmetic differs fails here.
PINNED = {
    "steady": "ffea5114ed5dd244ecc355b7fed8f9a3739e9c3bc8105e031ee8d4227d5bf888",
    "ramp": "4d2471671efa976f7787bb11c010db7ee0356359ee34471d8919d9d6041be04c",
}


def plan_output(tmp_path, capsys, doc) -> str:
    path = tmp_path / f"{doc['name']}.json"
    path.write_text(json.dumps(doc))
    assert main(["plan", str(path)]) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("doc", [STEADY, RAMP, BURST, FIXED], ids=lambda d: d["name"])
def test_two_runs_print_the_same_bytes(doc, tmp_path, capsys):
    first = plan_output(tmp_path, capsys, doc)
    assert plan_output(tmp_path, capsys, doc) == first
    assert first.splitlines()[-1].startswith("sha256 ")


@pytest.mark.parametrize("doc", [STEADY, RAMP], ids=lambda d: d["name"])
def test_the_plan_hash_is_pinned_across_platforms(doc, tmp_path, capsys):
    out = plan_output(tmp_path, capsys, doc)
    assert hashlib.sha256(out.encode()).hexdigest() == PINNED[doc["name"]]


def test_another_seed_changes_the_schedule(tmp_path, capsys):
    first = plan_output(tmp_path, capsys, STEADY)
    assert plan_output(tmp_path, capsys, {**STEADY, "seed": 21}) != first
