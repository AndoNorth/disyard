"""Scenario matrices: the points a scenario derives, and how a run sends them."""

import pytest
from dsy_loadgen import matrix
from dsy_loadgen.cli import main
from dsy_loadgen.client import batch_key, execute
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.models import Scenario
from dsy_loadgen.testing import FakeApi

from .conftest import codes, scenario

STEADY = {"kind": "steady", "rate_per_s": 500, "entries_per_call": 5, "process": "fixed"}
LEVEL1 = {
    "name": "burn",
    "level": 1,
    "workload": "cpu_burn",
    "nominal_duration_s": 5,
    "aggregate": "digest_list",
}
POINTS = [
    {"name": "slow", "rate_per_s": 100},
    {"name": "fast", "rate_per_s": 1000},
    {"name": "long", "nominal_duration_s": 30},
]


def matrix_scenario(**changes) -> dict:
    base = {
        "arrival": STEADY,
        "jobs": 10,
        "shapes": [LEVEL1],
        "tenants": [{"name": "acme", "shape": "burn"}],
        "points": POINTS,
    }
    return scenario(**{**base, **changes})


def model(**changes) -> Scenario:
    return Scenario.model_validate(matrix_scenario(**changes))


def test_points_returns_one_named_point_per_entry():
    found = matrix.points(model())
    assert [p.name for p in found] == ["slow", "fast", "long"]
    assert [p.scenario.arrival.rate_per_s for p in found] == [100, 1000, 500]
    assert [p.scenario.points for p in found] == [[], [], []]


def test_points_of_one_scenario_share_the_seed_list_digest():
    digests = {p.seed_digest for p in matrix.points(model())}
    assert len(digests) == 1
    assert digests != {p.seed_digest for p in matrix.points(model(seed=2))}


def test_a_scenario_without_points_has_none():
    assert matrix.points(model(points=[])) == []


def test_a_point_changes_only_what_it_names():
    point = {"name": "all", "jobs": 7, "variants": 3, "verify": 0.5, "entries_per_call": 2}
    (found,) = matrix.points(model(points=[point]))
    assert (found.scenario.jobs, found.scenario.verify) == (7, 0.5)
    assert found.scenario.shapes[0].bundle.variants == 3
    assert found.scenario.arrival.entries_per_call == 2
    assert found.scenario.arrival.rate_per_s == 500


def test_the_plan_runs_the_points_in_turn_with_ordinals_that_continue():
    calls = matrix.plan(model())
    assert [c.call_index for c in calls] == list(range(6))
    assert [c.point for c in calls] == ["slow"] * 2 + ["fast"] * 2 + ["long"] * 2
    assert [c.job_base for c in calls] == [0, 5] * 3
    assert [len(g) for g in matrix.in_turn(calls)] == [2, 2, 2]


def test_two_points_never_produce_the_same_batch_key():
    calls = matrix.plan(model())
    keys = [batch_key("t", "r", c.call_index, c.point) for c in calls]
    assert len(set(keys)) == len(keys)
    renamed = [batch_key("t", "r", c.call_index, "same") for c in calls]
    assert len(set(renamed)) == len(renamed)


def test_the_plan_prints_one_line_per_point(tmp_path, capsys):
    path = tmp_path / "m.json"
    import json

    path.write_text(json.dumps(matrix_scenario()))
    assert main(["plan", str(path)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert [line.split()[1] for line in printed if line.startswith("point ")] == [
        "slow",
        "fast",
        "long",
    ]
    assert main(["plan", str(path)]) == 0
    assert capsys.readouterr().out.splitlines() == printed


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"arrival": {"kind": "burst"}}, "point-unused-parameter"),
        (
            {"arrival": {"kind": "hold-depth", "k": 5}, "points": [{"name": "a", "jobs": 3}]},
            "points-with-hold-depth",
        ),
    ],
)
def test_validate_refuses_a_point_the_arrival_cannot_take(changes, code):
    assert code in codes(matrix_scenario(**changes))


def test_validate_accepts_the_matrix():
    assert codes(matrix_scenario()) == []


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))


def run(sc, api, **kwargs):
    return execute(sc, "r1", api.dispatch_endpoint, RunDir("r1"), backoff_s=(0.01,) * 5, **kwargs)


def lines_of():
    return read(RunDir("r1").ledger)[0]


def test_the_ledger_labels_each_call_with_its_point_and_tells_templates_apart(state):
    with FakeApi() as api:
        run(model(), api)
    lines = lines_of()
    run_line = lines[0]
    requests = [x for x in lines if x.kind == "request"]
    assert run_line.points == ["slow", "fast", "long"]
    assert [r.point for r in requests] == ["slow"] * 2 + ["fast"] * 2 + ["long"] * 2
    sha = {}
    for r in requests:
        sha.setdefault(r.point, set()).add(r.template_sha256)
    assert sha["slow"] == sha["fast"]
    assert sha["long"] != sha["slow"]
    assert {s for shas in sha.values() for s in shas} == set(run_line.templates)
    assert len({r.batch_key for r in requests}) == len(requests)


def test_every_point_sends_the_same_seeds(state):
    with FakeApi() as api:
        run(model(), api)
        seeds = [j.seed for j in api._jobs.values()]
    assert len(seeds) == 30
    assert sorted(seeds) == sorted(seeds[:10] * 3)


def test_a_resume_skips_the_points_whose_calls_are_all_answered(state):
    sc = model()
    with FakeApi() as api:
        run(sc, api)
        ledger = RunDir("r1").ledger
        kept = [
            line for line in ledger.read_text().splitlines(keepends=True) if "-long-" not in line
        ]
        ledger.write_text("".join(kept))
        run(sc, api, resume=True)
        assert api.calls["submit"] == 6 + 2
    notes = [x.text for x in lines_of() if x.kind == "note"]
    assert "resumed: 4 calls answered in full are skipped, 2 are sent" in notes
