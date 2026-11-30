"""`dsy-load validate`: each check names its code, and a valid scenario exits 0."""

import json
import random

import pytest
from dsy_loadgen.cli import main
from dsy_loadgen.validate import _overlap

from .conftest import LONG_SHAPE, ROOT, codes, scenario

VECTORS = ROOT / "contracts/load/vectors/scenario"
VALID = sorted(VECTORS.glob("valid/*"))
INVALID = sorted(VECTORS.glob("invalid/*/*"))


def run(tmp_path, document, capsys):
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps(document))
    code = main(["validate", str(path)])
    return code, capsys.readouterr()


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_a_valid_vector_exits_0(path, capsys):
    assert main(["validate", str(path)]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.name)
def test_an_invalid_vector_exits_1_with_the_code_of_its_directory(path, capsys):
    assert main(["validate", str(path)]) == 1
    assert f"reason: {path.parent.name}: " in capsys.readouterr().err


def test_a_missing_file_is_a_usage_error(tmp_path, capsys):
    assert main(["validate", str(tmp_path / "none.yaml")]) == 2
    assert "is not a file" in capsys.readouterr().err


def test_a_file_that_is_not_a_scenario_is_a_schema_violation(tmp_path, capsys):
    path = tmp_path / "bad.yaml"
    path.write_text("a: [unclosed")
    assert main(["validate", str(path)]) == 1
    assert capsys.readouterr().err.startswith("reason: schema-violation: .: not readable")


def test_each_issue_is_one_reason_line_of_code_path_and_detail(tmp_path, capsys):
    doc = scenario(tenants=[{"name": "nobody", "shape": "echo", "priority_class": "gold"}])
    code, out = run(tmp_path, doc, capsys)
    assert code == 1
    assert out.err.splitlines() == [
        "reason: unknown-tenant: tenants.0.name: nobody is not one of acme, e2e",
        "reason: unknown-priority-class: tenants.0.priority_class: gold is not one of standard",
    ]


def test_an_unknown_tenant_and_an_unknown_class_are_refused_under_ci():
    assert codes(scenario(tenants=[{"name": "nobody", "shape": "echo"}])) == ["unknown-tenant"]
    gold = scenario(tenants=[{"name": "acme", "shape": "echo", "priority_class": "gold"}])
    assert codes(gold) == ["unknown-priority-class"]
    odd = scenario(tenants=[{"name": "acme", "shape": "echo", "job_class": "medium"}])
    assert codes(odd) == ["unknown-job-class"]


def test_an_unknown_platform_is_one_finding_and_skips_the_platform_checks():
    assert codes(scenario(platform="mars", tenants=[{"name": "x", "shape": "echo"}])) == [
        "unknown-platform"
    ]


def test_a_tenant_class_below_the_hint_of_its_shape_is_refused():
    doc = scenario(
        shapes=[LONG_SHAPE], tenants=[{"name": "acme", "shape": "slow", "job_class": "short"}]
    )
    assert codes(doc) == ["class-below-hint"]
    doc["tenants"][0]["job_class"] = "long"
    assert codes(doc) == []


def test_a_short_shape_may_declare_class_long():
    doc = scenario(tenants=[{"name": "acme", "shape": "echo", "job_class": "long"}])
    assert codes(doc) == []


def test_a_tenant_that_names_a_shape_the_scenario_lacks_is_refused():
    assert codes(scenario(tenants=[{"name": "acme", "shape": "nosuch"}])) == ["unknown-shape"]


def test_two_shapes_and_two_tenants_one_short_and_one_long_are_valid():
    doc = scenario(
        shapes=[{"name": "echo", "aggregate": "digest_list"}, LONG_SHAPE],
        tenants=[
            {"name": "acme", "shape": "echo", "job_class": "short"},
            {"name": "e2e", "shape": "slow", "job_class": "long"},
        ],
    )
    assert codes(doc) == []


def test_verify_needs_an_aggregate_in_every_shape():
    doc = scenario(shapes=[{"name": "echo"}], verify=1.0)
    assert codes(doc) == ["verify-without-aggregate"]
    doc["shapes"][0]["aggregate"] = "digest_list"
    assert codes(doc) == []


def test_a_point_that_asks_for_verify_needs_an_aggregate_too():
    doc = scenario(shapes=[{"name": "echo"}], points=[{"name": "p", "verify": 0.5}])
    assert codes(doc) == ["verify-without-aggregate"]


@pytest.mark.parametrize(
    "jobs, verify, expected",
    [(2001, 0.01, ["verify-above-scale"]), (2001, 0, []), (2000, 1.0, [])],
)
def test_verify_is_refused_above_2000_jobs(jobs, verify, expected):
    assert codes(scenario(jobs=jobs, verify=verify)) == expected


def test_a_point_that_raises_the_jobs_above_the_scale_inherits_the_verify_it_must_zero():
    base = scenario(verify=1.0, points=[{"name": "big", "jobs": 5000}])
    assert codes(base) == ["verify-above-scale"]
    base["points"][0]["verify"] = 0
    assert codes(base) == []


def test_two_selectors_that_share_a_job_number_are_refused():
    doc = scenario(
        controls=[
            {"at_s": 1, "action": "cancel", "selector": {"start": 0, "stop": 10}},
            {"at_s": 2, "action": "terminate", "selector": {"start": 9, "stop": 20}},
        ]
    )
    assert codes(doc) == ["overlapping-selectors"]


def test_interleaved_selectors_and_a_resume_do_not_overlap():
    doc = scenario(
        shapes=[{"name": "echo", "aggregate": "digest_list", "checkpoint": True}],
        controls=[
            {"at_s": 1, "action": "pause", "selector": {"start": 0, "every": 2}},
            {"at_s": 2, "action": "cancel", "selector": {"start": 1, "every": 2}},
            {"at_s": 3, "action": "resume"},
        ],
    )
    assert codes(doc) == []


def test_an_open_ended_selector_runs_to_the_last_job():
    doc = scenario(
        controls=[
            {"at_s": 1, "action": "cancel", "selector": {"start": 5}},
            {"at_s": 2, "action": "cancel", "selector": {"start": 9, "stop": 10}},
        ]
    )
    assert codes(doc) == ["overlapping-selectors"]
    doc["controls"][1]["selector"] = {"start": 10, "stop": 20}
    assert codes(doc) == []


def test_overlap_agrees_with_listing_the_numbers():
    rng = random.Random(7)
    for _ in range(2000):
        a = (rng.randrange(30), rng.randrange(1, 90), rng.randrange(1, 12))
        b = (rng.randrange(30), rng.randrange(1, 90), rng.randrange(1, 12))
        listed = set(range(*a)) & set(range(*b))
        assert _overlap(a, b) == bool(listed), (a, b)


def test_a_template_that_jobcheck_rejects_reports_each_issue_code(tmp_path, capsys):
    bad = {**LONG_SHAPE, "name": "echo", "nominal_duration_s": 100_000}
    code, out = run(tmp_path, scenario(shapes=[bad]), capsys)
    assert code == 1
    lines = out.err.splitlines()
    assert [line.split(": ")[1] for line in lines] == [
        "critical-path-too-long",
        "run-timeout-too-long",
    ]
    assert lines[1].startswith("reason: run-timeout-too-long: shapes.0.template/tasks/c0-sim/")


def test_a_template_that_is_too_large_is_refused_with_the_code_of_jobcheck():
    assert "too-many-tasks" in codes(scenario(shapes=[{"name": "echo", "chains": 300}]))


def test_a_parameter_that_is_not_a_scalar_or_string_list_is_refused():
    doc = scenario(shapes=[{"name": "echo", "aggregate": "digest_list", "parameters": {"a": {}}}])
    assert "unsupported-parameter" in codes(doc)


def test_an_entry_over_2048_bytes_is_refused():
    big = {"name": "echo", "aggregate": "digest_list", "parameters": {"a": "x" * 2100}}
    assert "entry-too-large" in codes(scenario(shapes=[big]))
    small = {"name": "echo", "aggregate": "digest_list", "parameters": {"a": "x" * 1900}}
    assert "entry-too-large" not in codes(scenario(shapes=[small]))


def test_a_pause_needs_a_shape_that_checkpoints():
    pause = [{"at_s": 1, "action": "pause", "selector": {"start": 0, "stop": 5}}]
    assert codes(scenario(controls=pause)) == ["pause-without-checkpoint"]
    kept = scenario(
        controls=pause, shapes=[{"name": "echo", "aggregate": "digest_list", "checkpoint": True}]
    )
    assert codes(kept) == []


def test_a_burst_above_100000_jobs_passes_with_a_warning_and_no_network_call(
    tmp_path, capsys, no_network
):
    code, out = run(tmp_path, scenario(jobs=100_001), capsys)
    assert code == 0
    assert out.err.startswith("warning: split-into-calls: arrival: ")
    assert out.out.startswith("ok: ")


def test_a_burst_of_exactly_100000_jobs_has_no_warning():
    assert codes(scenario(jobs=100_000)) == []


def test_a_warning_does_not_hide_a_fault(tmp_path, capsys):
    doc = scenario(jobs=100_001, tenants=[{"name": "nobody", "shape": "echo"}])
    code, out = run(tmp_path, doc, capsys)
    assert code == 1
    assert [line.split(": ")[0:2] for line in out.err.splitlines()] == [
        ["reason", "unknown-tenant"],
        ["warning", "split-into-calls"],
    ]
