"""The committed schemas must equal what the models generate."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from dsy_workflow.models import FILES, schema_path

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = [schema_path(name) for name in FILES]
# Renames one field of a model, keeping its config, then runs the drift check against the
# committed schemas. An unchanged rebuild is checked first, so the rename is the only difference.
RENAME = """
import sys
from pydantic import create_model
from dsy_workflow import gen, models
name, field = sys.argv[1:]
model, contract, bound = models.FILES[name]


def rebuild(new):
    fields = {
        (new if key == field else key): (info.annotation, info)
        for key, info in model.model_fields.items()
    }
    config = model.model_config
    return create_model(model.__name__, __config__=config, __doc__=model.__doc__, **fields)


models.FILES[name] = (rebuild(field), contract, bound)
assert gen.main(["--check"]) == 0, "a rebuild without the rename already drifts"
models.FILES[name] = (rebuild("renamed"), contract, bound)
assert '"renamed"' in gen.render(name)
sys.exit(gen.main(["--check"]))
"""


def run(*args):
    return subprocess.run(
        [sys.executable, "-m", "dsy_workflow.gen", *args], capture_output=True, text=True
    )


def test_committed_files_match_the_models():
    result = run("--check")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name,field",
    [
        ("task-input", "cache_key"),
        ("task-result", "log_tail"),
        ("failure-details", "reason"),
        ("heartbeat", "started_at"),
        ("status-query", "control_seq"),
        ("control-signal", "reason"),
    ],
)
def test_a_renamed_model_field_is_reported_with_the_path_of_its_schema(name, field):
    result = subprocess.run(
        [sys.executable, "-c", RENAME, name, field], capture_output=True, text=True, cwd=ROOT
    )
    assert result.returncode == 1
    assert result.stderr == f"drift: {schema_path(name)}\n"


@pytest.mark.parametrize("file", SCHEMAS)
def test_a_drifted_file_is_reported_with_its_path(tmp_path, file):
    for name in SCHEMAS:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    path = tmp_path / file
    path.write_text(path.read_text().replace('"type"', '"typo"', 1))
    result = run("--check", "--root", str(tmp_path))
    assert result.returncode == 1
    assert result.stderr == f"drift: {file}\n"


def test_generation_rewrites_a_drifted_file(tmp_path):
    for name in SCHEMAS:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("{}\n")
    assert run("--root", str(tmp_path)).returncode == 0
    assert run("--check", "--root", str(tmp_path)).returncode == 0


def vectors_with_workloads(root=ROOT):
    """Each simulate params of the activity vectors, with the workload it names."""
    for path in sorted((root / "contracts/activity/vectors/task-input").glob("*/*.json")):
        params = json.loads(path.read_text()).get("params", {})
        if "workload" in params:
            yield path, params["workload"]


# paced_sim is the workload of the checkpoint contract and joins the registry with its guest.
PLANNED = {"paced_sim"}


def unknown_workloads(root=ROOT):
    from dsy_workloads.main import WORKLOADS

    known = set(WORKLOADS) | PLANNED
    return {
        f"{path.relative_to(root)}: {name}"
        for path, name in vectors_with_workloads(root)
        if name not in known
    }


def test_every_simulate_vector_names_a_workload_of_the_registry():
    assert not unknown_workloads()


def test_the_registry_check_refuses_a_workload_that_does_not_exist(tmp_path):
    vector = tmp_path / "contracts/activity/vectors/task-input/invalid/simulate.json"
    vector.parent.mkdir(parents=True)
    vector.write_text(json.dumps({"params": {"workload": "no-such-workload"}}))
    assert unknown_workloads(tmp_path) == {
        "contracts/activity/vectors/task-input/invalid/simulate.json: no-such-workload"
    }


def test_every_checkpoint_in_the_vectors_has_the_object_name_of_the_layout():
    layout = yaml.safe_load((ROOT / "contracts/checkpoint/layout.yaml").read_text())
    names = {
        reference["name"]
        for path in sorted((ROOT / "contracts").glob("*/vectors/**/*"))
        if path.suffix in (".json", ".yaml") and "checkpoint" in path.read_text()
        for reference in walk_checkpoints(yaml.safe_load(path.read_text()))
    }
    assert names == {layout["object_name"]}


def walk_checkpoints(node):
    if isinstance(node, dict):
        if node.get("kind") == "checkpoint" and "name" in node:
            yield node
        for value in node.values():
            yield from walk_checkpoints(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk_checkpoints(value)
