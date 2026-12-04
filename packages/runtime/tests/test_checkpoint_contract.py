"""The checkpoint loader accepts each valid vector, and each invalid one fails with its reason."""

import subprocess
from pathlib import Path

import pytest
import yaml
from dsy_runtime import checkpoint_contract
from dsy_runtime.checkpoint_contract import parse_line

ROOT = Path(__file__).resolve().parents[3]
CHECKPOINT = ROOT / "contracts/checkpoint"
VECTORS = CHECKPOINT / "vectors"
VALID = sorted(VECTORS.glob("*/valid/*"))
INVALID = sorted(VECTORS.glob("*/invalid/*/*"))
REASONS = {
    "schema-violation",
    "bad-line",
    "path-not-relative",
    "sequence-order",
    "cap-mismatch",
}


def check(path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(CHECKPOINT / "check.sh"), str(path), *args], capture_output=True, text=True
    )


def vector_id(path: Path) -> str:
    return str(path.relative_to(CHECKPOINT))


@pytest.mark.parametrize("path", VALID, ids=vector_id)
def test_a_valid_vector_passes(path):
    result = check(path)
    assert result.returncode == 0, result.stderr


def test_the_committed_layout_passes():
    result = check(CHECKPOINT / "layout.yaml")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("path", INVALID, ids=vector_id)
def test_an_invalid_vector_fails_with_the_reason_of_its_directory(path):
    result = check(path)
    assert result.returncode == 1
    assert result.stderr.startswith(f"reason: {path.parent.name}:"), result.stderr


def test_each_reason_has_a_vector():
    assert {p.parent.name for p in INVALID} == REASONS


def test_a_layout_whose_stopped_class_is_missing_from_the_workload_table_is_refused(monkeypatch):
    # The model pins the class name, so only a change to the workload table reaches this reason.
    layout = yaml.safe_load((CHECKPOINT / "layout.yaml").read_text())
    monkeypatch.setattr(checkpoint_contract, "exit_classes", lambda: {"ok", "timeout"})
    with pytest.raises(checkpoint_contract.Refused) as refused:
        checkpoint_contract.check_layout(layout)
    assert str(refused.value).startswith("unknown-exit-class: stopped")


@pytest.mark.parametrize(
    "stem,reason",
    [
        ("absolute-path", "path-not-relative"),
        ("sequence-zero", "schema-violation"),
        ("progress-above-one", "schema-violation"),
        ("sha256-wrong-length", "schema-violation"),
        ("missing-format-version", "schema-violation"),
    ],
)
def test_the_five_named_invalid_lines_are_each_a_vector(stem, reason):
    """Each of these invalid lines fails for its own reason."""
    assert (VECTORS / "line/invalid" / reason / f"{stem}.json").is_file()


def test_a_usage_error_exits_2():
    assert check(CHECKPOINT / "missing.json").returncode == 2


def test_a_line_that_is_not_a_checkpoint_line_is_none():
    assert parse_line("HEARTBEAT {}") is None
    assert parse_line("starting") is None


def test_the_forced_kind_reads_a_json_file_as_a_layout():
    result = check(VECTORS / "line/valid/first.json", "--as", "meta")
    assert result.returncode == 1
    assert result.stderr.startswith("reason: schema-violation:")
