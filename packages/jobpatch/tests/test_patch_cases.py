"""Every patch vector is compiled, bound and checked, and the codes and lists must match."""

from pathlib import Path

import pytest
import yaml
from dsy_jobpatch import patch_check

ROOT = Path(__file__).resolve().parents[3]
VECTORS = ROOT / "contracts/job/vectors/patch"
CASES = sorted(p for p in VECTORS.glob("*/*") if p.is_dir())

REQUIRED_OK = {
    "bundle-changed",
    "args-changed",
    "aggregate-changed",
    "checkpoint-args-changed",
    "depends-only-compile-changed",
}


def patch_codes():
    errors = yaml.safe_load((ROOT / "contracts/job/errors.yaml").read_text())["codes"]
    return {code for code, entry in errors.items() if entry["class"] == "patch"}


@pytest.mark.parametrize("case", CASES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_case(case, load_case):
    old, new, completed, expected = load_case(case)
    report = patch_check(old, new, completed)
    assert sorted({i.code for i in report.issues}) == expected["codes"]
    assert list(report.recompile) == expected["recompile"]
    assert list(report.changed) == expected["changed"]
    assert report.compatible == (case.parent.name == "ok")
    if case.parent.name != "ok":
        assert case.parent.name in expected["codes"]


def test_every_row_has_a_case():
    verdicts = {p.parent.name for p in CASES}
    assert verdicts >= patch_codes() | {"ok"}
    assert {p.name for p in CASES if p.parent.name == "ok"} >= REQUIRED_OK
    frozen = [p for p in CASES if p.parent.name == "frozen-field-changed"]
    assert {"task-added", "dependency-changed"} <= {p.name for p in frozen}


def test_a_directory_names_a_known_verdict():
    assert {p.parent.name for p in CASES} <= patch_codes() | {"ok"}


F = "frozen-field-changed"
FIELD = "a patch may not change this field"
SEED = "a checkpoint written under the old seed would be resumed under another"
ISSUES = {
    "build-changed-after-result/one-of-two-simulates-completed": [
        (
            "build-changed-after-result",
            "/tasks/build",
            "a simulate task of this build already completed",
        )
    ],
    "build-changed-after-result/simulate-completed": [
        (
            "build-changed-after-result",
            "/tasks/build",
            "a simulate task of this build already completed",
        )
    ],
    "completed-task-changed/aggregate-args": [
        ("completed-task-changed", "/tasks/agg", "the aggregate task already completed")
    ],
    "completed-task-changed/frozen-field-of-completed-simulate": [
        ("completed-task-changed", "/tasks/sim", "the simulate task already completed")
    ],
    "completed-task-changed/simulate-args": [
        ("completed-task-changed", "/tasks/sim", "the simulate task already completed")
    ],
    "frozen-field-changed/allow-partial-changed": [(F, "/tasks/agg/allow_partial", FIELD)],
    "frozen-field-changed/checkpoint-changed": [
        (F, "/tasks/sim/checkpoint", FIELD),
        (F, "/tasks/sim/checkpoint_interval_s", FIELD),
        (F, "/tasks/sim/segment_s", FIELD),
    ],
    "frozen-field-changed/dependency-changed": [(F, "/tasks/sim/depends_on", FIELD)],
    "frozen-field-changed/frozen-and-changed-together": [(F, "/tasks/sim/run_timeout_s", FIELD)],
    "frozen-field-changed/index-changed": [
        (F, "/tasks/agg/params/index", "a patch may not change this")
    ],
    "frozen-field-changed/input-changed": [
        (F, "/tasks/sim/depends_on", FIELD),
        (F, "/tasks/sim/inputs", FIELD),
    ],
    "frozen-field-changed/max-parallel-changed": [(F, "/max_parallel", FIELD)],
    "frozen-field-changed/parameter-declaration-changed": [(F, "/parameters", FIELD)],
    "frozen-field-changed/resources-changed": [(F, "/tasks/sim/memory_mib", FIELD)],
    "frozen-field-changed/retries-changed": [(F, "/tasks/sim/retries", FIELD)],
    "frozen-field-changed/task-added": [(F, "/tasks/extra", "a patch may not add a task")],
    "frozen-field-changed/task-removed": [(F, "/tasks/agg", "a patch may not remove a task")],
    "frozen-field-changed/timeout-changed": [(F, "/tasks/sim/run_timeout_s", FIELD)],
    "frozen-field-changed/type-changed": [
        (F, f"/tasks/agg/{field}", FIELD)
        for field in ("cpu_milli", "inputs", "memory_mib", "pool", "retries", "type")
    ],
    "seed-changed-on-checkpoint-task/seed-changed": [
        ("seed-changed-on-checkpoint-task", "/tasks/sim/params/seed", SEED)
    ],
    "unknown-completed-task/added-by-the-patch": [
        (F, "/tasks/extra", "a patch may not add a task"),
        ("unknown-completed-task", "/tasks/extra", "not a task of the plan"),
    ],
    "unknown-completed-task/not-in-plan": [
        ("unknown-completed-task", "/tasks/nope", "not a task of the plan")
    ],
}


@pytest.mark.parametrize("case", CASES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_the_issues_say_which_field_and_why(case, load_case):
    old, new, completed, _ = load_case(case)
    got = [(i.code, i.path, i.message) for i in patch_check(old, new, completed).issues]
    assert got == ISSUES.get(f"{case.parent.name}/{case.name}", [])


def test_a_params_field_that_only_the_new_plan_has_is_frozen_when_the_rule_does_not_name_it(
    bound_plan,
):
    old_doc = (VECTORS / "frozen-field-changed/dependency-changed/old.json").read_bytes()
    new_doc = (VECTORS / "frozen-field-changed/index-changed/new.json").read_bytes()
    report = patch_check(bound_plan(old_doc, {}), bound_plan(new_doc, {}), set())
    assert (F, "/tasks/agg/params/index", "a patch may not change this") in [
        (i.code, i.path, i.message) for i in report.issues
    ]
