"""The loader accepts every valid vector and refuses each invalid one with the reason of its
directory, and the committed schemas are the ones the models generate."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from dsy_loadgen import gen
from dsy_loadgen.models import FILES, schema_path

ROOT = Path(__file__).resolve().parents[3]
LOAD = ROOT / "contracts/load"
VALID = sorted(LOAD.glob("vectors/*/valid/*"))
INVALID = sorted(LOAD.glob("vectors/*/invalid/*/*"))
REASONS = {
    "scenario": ["duplicate-name", "schema-violation", "unknown-shape"],
    "ledger": ["schema-violation"],
    "summary": ["schema-violation"],
    "reconcile": ["schema-violation"],
    "calibrate": ["schema-violation"],
}


def loader(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "dsy_loadgen.contract", *map(str, args)],
        capture_output=True,
        text=True,
    )


def vector_id(path: Path) -> str:
    return str(path.relative_to(LOAD))


@pytest.mark.parametrize("path", VALID, ids=vector_id)
def test_loader_accepts_a_valid_vector(path):
    result = loader("--check", path)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("path", INVALID, ids=vector_id)
def test_loader_refuses_an_invalid_vector_with_the_reason_of_its_directory(path):
    result = loader("--check", path)
    assert result.returncode == 1
    assert result.stderr.startswith(f"reason: {path.parent.name}: "), result.stderr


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


def test_check_sh_exits_0_for_each_valid_scenario_and_1_with_a_reason_for_each_invalid_one():
    script = LOAD / "check.sh"
    for path in LOAD.glob("vectors/scenario/valid/*"):
        assert subprocess.run([script, path], capture_output=True).returncode == 0, path
    for path in LOAD.glob("vectors/scenario/invalid/*/*"):
        result = subprocess.run([script, path], capture_output=True, text=True)
        assert result.returncode == 1, path
        assert result.stderr.startswith("reason: "), path
    assert subprocess.run([script], capture_output=True).returncode == 2


def test_loader_reads_off_as_a_string_and_not_a_boolean(tmp_path):
    scenario = tmp_path / "scenario.yaml"
    scenario.write_text(
        (LOAD / "vectors/scenario/valid/two-tenants-steady.yaml")
        .read_text()
        .replace('grafana: {mode: "off"}', "grafana: {mode: false}")
    )
    result = loader("--check", scenario)
    assert result.returncode == 1
    assert result.stderr.startswith("reason: schema-violation: observers.grafana.mode")


def test_loader_takes_the_name_from_as(tmp_path):
    copy = tmp_path / "file.json"
    copy.write_text((LOAD / "vectors/reconcile/valid/clean.json").read_text())
    assert loader("--check", copy, "--as", "reconcile").returncode == 0
    refused = loader("--check", copy, "--as", "calibrate")
    assert refused.returncode == 1
    assert refused.stderr.startswith("reason: schema-violation:")


def test_loader_usage_errors(tmp_path):
    unnamed = tmp_path / "unnamed.json"
    unnamed.write_text("{}\n")
    assert loader("--check", unnamed).returncode == 2
    assert loader("--check", tmp_path / "missing.json", "--as", "summary").returncode == 2
    assert loader(unnamed).returncode == 2


def test_gen_check_passes_on_the_committed_schemas():
    assert gen.main(["--check"]) == 0


def test_gen_check_names_the_file_of_a_schema_that_a_model_change_left_stale(tmp_path, capsys):
    for name in FILES:
        target = tmp_path / schema_path(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / schema_path(name), target)
    stale = tmp_path / schema_path("reconcile")
    stale.write_text(stale.read_text().replace('"stuck"', '"mislaid"', 1))
    assert gen.main(["--check", "--root", str(tmp_path)]) == 1
    assert capsys.readouterr().err == "drift: contracts/load/reconcile.schema.json\n"
    assert gen.main(["--root", str(tmp_path)]) == 0
    assert gen.main(["--check", "--root", str(tmp_path)]) == 0


def test_gen_check_reports_a_missing_schema(tmp_path, capsys):
    assert gen.main(["--check", "--root", str(tmp_path)]) == 1
    assert "drift: contracts/load/scenario.schema.json" in capsys.readouterr().err


def test_loader_refuses_a_file_that_is_not_yaml(tmp_path):
    broken = tmp_path / "scenario.yaml"
    broken.write_text("name: [unclosed\n")
    result = loader("--check", broken)
    assert result.returncode == 1
    assert result.stderr.startswith("reason: schema-violation: .: not readable")


def test_loader_reads_an_unquoted_off_as_a_string(tmp_path):
    scenario = tmp_path / "scenario.yaml"
    scenario.write_text(
        (LOAD / "vectors/scenario/valid/two-tenants-steady.yaml")
        .read_text()
        .replace('grafana: {mode: "off"}', "grafana: {mode: off}")
    )
    assert loader("--check", scenario).returncode == 0
