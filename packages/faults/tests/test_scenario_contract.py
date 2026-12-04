"""The loader of contracts/scenario accepts every valid vector and refuses each invalid one with the
reason of its
directory, the committed schemas are the ones the models generate, and the catalogue holds the ids
that the lanes
of epic #15 build on (section 4 of docs/delivery/epics/23-failure-scenarios.md)."""

import ast
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from dsy_faults import bounds, contract, gen
from dsy_faults.scenario import FILES, SCENARIOS, Catalogue, schema_path

ROOT = Path(__file__).resolve().parents[3]
SCENARIO = ROOT / "contracts/scenario"
VALID = sorted(SCENARIO.glob("vectors/*/valid/*"))
INVALID = sorted(SCENARIO.glob("vectors/*/invalid/*/*"))
REASONS = {
    "catalogue": [
        "bad-formula",
        "bound-is-typed-number",
        "duplicate-id",
        "duration-trigger",
        "formula-unknown-input",
        "missing-trigger",
        "schema-violation",
        "unknown-contract-key",
        "unknown-invariant",
        "unknown-scenario",
    ],
    "record": [
        "bound-without-inputs",
        "invariant-false-on-pass",
        "over-mismatch",
        "schema-violation",
    ],
}
# The ids that section 0.1 of the spec pins; lanes X, E, N, A and C name them in their acceptance
# lines.
PINNED_IDS = [
    "worker_crash_hard",
    "worker_crash_graceful",
    "worker_restart",
    "lost_completion",
    "scheduler_restart",
    "memory_unschedulable",
    "memory_pending",
    "memory_oom",
    "flood",
    "rollout_workflow_worker",
    "rollout_pool_worker",
    "node_loss",
    "engine_temporal_short",
    "engine_temporal_long",
    "engine_appdb_short",
    "engine_appdb_long",
    "engine_tempdb_short",
    "engine_tempdb_long",
    "control_in_outage",
    "api_killed_100k",
    "broker_restart",
    "intake_redelivery",
    "crash_window_manifest",
    "crash_window_links",
    "crash_window_rows",
    "crash_window_answer",
    "crash_window_publish",
    "crash_window_receipt",
    "crash_window_claim",
    "crash_window_start_ack",
    "crash_window_grant",
    "poison_message",
    "poison_replay_terminal",
    "poison_previous_major",
    "poison_schema_invalid",
    "poison_task",
    "cancel_single",
    "cancel_batch",
    "terminate_single",
    "terminate_batch",
    "store_down",
    "store_corrupt",
    "compile_oom",
    "compile_mirror_down",
    "cached_wasm_corrupt",
    "compile_killed",
    "compile_stampede",
    "malformed_block",
    "aggregate_input_lost",
    "aggregate_oom",
    "aggregate_killed",
    "bucket_write_role",
    "ckpt_worker_kill",
    "ckpt_worker_kill_graceful",
    "ckpt_fail_at_97_patch_resume",
    "ckpt_corrupt_head_fallback",
    "ckpt_format_refused",
    "ckpt_compressed_30d",
    "ckpt_engine_outage",
    "ckpt_rollout",
    "ckpt_random_kills",
    "ckpt_pause_resume",
    "ckpt_state_layout_change",
]
ISSUES = {
    "X.1",
    "X.2",
    "X.3",
    "X.4",
    "X.5",
    "E.1",
    "E.2",
    "N.1",
    "N.2",
    "N.3",
    "N.4",
    "A.1",
    "A.2",
    "A.3",
    "A.4",
    "C.1",
    "C.2",
}


def vector_id(path: Path) -> str:
    return str(path.relative_to(SCENARIO))


def load_catalogue() -> Catalogue:
    return Catalogue.model_validate(yaml.safe_load((SCENARIO / "catalogue.yaml").read_text()))


def refusal(path: Path, root: Path = ROOT) -> str | None:
    name = contract.name_of(path, None)
    try:
        contract.check_file(path, name, root)
    except contract.Refused as refused:
        return refused.code
    return None


@pytest.mark.parametrize("path", VALID, ids=vector_id)
def test_loader_accepts_a_valid_vector(path):
    assert refusal(path) is None


@pytest.mark.parametrize("path", INVALID, ids=vector_id)
def test_loader_refuses_an_invalid_vector_with_the_reason_of_its_directory(path):
    assert refusal(path) == path.parent.name


def test_every_schema_has_a_vector_for_each_reason_and_two_valid_vectors():
    found: dict[str, set[str]] = {}
    for path in INVALID:
        found.setdefault(path.parent.parent.parent.name, set()).add(path.parent.name)
    assert {name: sorted(codes) for name, codes in found.items()} == REASONS
    assert set(REASONS) == set(FILES)
    counts = {name: 0 for name in FILES}
    for path in VALID:
        counts[path.parent.parent.name] += 1
    assert {name for name, count in counts.items() if count < 2} == set()


def test_the_loader_exits_1_with_a_reason_line_and_2_for_usage():
    invalid = SCENARIO / "vectors/catalogue/invalid/missing-trigger/no-trigger.yaml"
    run = lambda *args: subprocess.run(  # noqa: E731
        [sys.executable, "-m", "dsy_faults.contract", *args], capture_output=True, text=True
    )
    refused = run("--check", str(invalid))
    assert (
        refused.returncode,
        refused.stderr.startswith("reason: missing-trigger: entries.0.trigger: "),
    ) == (1, True)
    assert run("--check", str(SCENARIO / "nothing.yaml")).returncode == 2


def test_the_committed_schemas_are_the_ones_the_models_generate(tmp_path):
    assert gen.main(["--check"]) == 0
    assert gen.main(["--check", "--root", str(tmp_path)]) == 1
    assert {schema_path(name) for name in FILES} == {
        str(p.relative_to(ROOT)) for p in SCENARIO.glob("*.schema.json")
    }


def test_the_catalogue_is_valid():
    assert refusal(SCENARIO / "catalogue.yaml") is None


def test_the_catalogue_holds_the_pinned_ids_once_each():
    assert sorted(e.id for e in load_catalogue().entries) == sorted(PINNED_IDS)


def test_every_one_of_the_27_scenarios_has_an_entry_and_every_entry_names_an_owning_issue():
    entries = load_catalogue().entries
    assert len(SCENARIOS) == 27
    assert set(SCENARIOS) - {e.scenario for e in entries} == set()
    assert {e.issue for e in entries} == ISSUES


def test_a_bound_input_naming_a_key_that_moved_is_refused(tmp_path):
    moved = tmp_path / "contracts/temporal"
    moved.mkdir(parents=True)
    pools = yaml.safe_load((ROOT / "contracts/temporal/pools.yaml").read_text())
    for pool in pools["pools"].values():
        pool["heartbeat_seconds"] = pool.pop("heartbeat_s")
    (moved / "pools.yaml").write_text(yaml.safe_dump(pools))
    shutil.copytree(ROOT / "deploy/presets", tmp_path / "deploy/presets")
    assert refusal(SCENARIO / "catalogue.yaml", tmp_path) == "unknown-contract-key"


def test_every_bound_input_of_the_catalogue_reads_from_its_contract_file():
    for entry in load_catalogue().entries:
        for name, item in entry.bound.inputs.items():
            if item.kind == "contract":
                assert bounds.read_contract_input(item, ROOT) > 0, f"{entry.id} {name}"


def test_the_worker_crash_bound_is_the_heartbeat_timeout_plus_the_two_estimates():
    entry = next(e for e in load_catalogue().entries if e.id == "worker_crash_hard")
    value, inputs = bounds.bound_s(entry, ROOT)
    heartbeat = yaml.safe_load((ROOT / "contracts/temporal/pools.yaml").read_text())["pools"][
        "simulate"
    ]["heartbeat_s"]
    assert (value, heartbeat) == (115.0, 60)
    assert {name: r.estimate for name, r in inputs.items()} == {
        "heartbeat_s": False,
        "backoff_s": True,
        "pod_restart_s": True,
    }


def test_the_cancel_promise_bound_is_eight_tenths_of_the_heartbeat_timeout():
    entry = next(e for e in load_catalogue().entries if e.id == "cancel_single")
    assert (entry.promise, bounds.bound_s(entry, ROOT)[0]) == (True, 48.0)


@pytest.mark.parametrize(
    "formula", ["__import__('os')", "heartbeat_s ** 2", "heartbeat_s if 1 else 2", "'a'"]
)
def test_a_formula_may_only_add_subtract_multiply_and_divide(formula):
    with pytest.raises(bounds.BoundError) as raised:
        bounds.evaluate(formula, {"heartbeat_s": 60.0})
    assert raised.value.code == "bad-formula"


def test_the_two_wrapped_end_to_end_tests_exist():
    wrapped = [e.test for e in load_catalogue().entries if "/tests/e2e/" in e.test]
    assert sorted(wrapped) == [
        "packages/acceptance/tests/e2e/test_negative_intake.py::test_malformed_and_unsupported_major_events_dead_letter",
        "packages/acceptance/tests/e2e/test_negative_jobs.py::test_malformed_block",
    ]
    for node in wrapped:
        file, name = node.split("::")
        functions = {
            n.name
            for n in ast.walk(ast.parse((ROOT / file).read_text()))
            if isinstance(n, ast.FunctionDef)
        }
        assert name in functions
