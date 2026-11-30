"""A built wheel works from a clean virtual environment, away from the repository, with only its
declared dependencies installed."""

import subprocess
import tomllib
from pathlib import Path

import pytest
from dsy_itest.wheels import clean_venv, workspace_closure

ROOT = Path(__file__).resolve().parents[3]

# Every module is imported, so a module that imports an undeclared dependency fails here and not
# only in the workspace environment, where the dev group installs every package.
PROBE = """
import importlib
import pkgutil

import dsy_loadgen

for module in pkgutil.walk_packages(dsy_loadgen.__path__, "dsy_loadgen."):
    if not module.name.endswith(".__main__"):
        importlib.import_module(module.name)
"""


@pytest.fixture(scope="module")
def clean_python(tmp_path_factory) -> Path:
    return clean_venv(tmp_path_factory, workspace_closure("dsy-loadgen"))


def test_wheel_declares_the_dependency_set():
    project = tomllib.loads((ROOT / "packages/loadgen/pyproject.toml").read_text())["project"]
    assert project["dependencies"] == [
        "pydantic",
        "pyyaml",
        "dsy-artifactclient",
        "dsy-dispatchapi",
        "dsy-events",
        "dsy-keys",
        "dsy-kernel",
        "dsy-runtime",
        "dsy-workloads",
    ]
    assert project["scripts"] == {"dsy-load": "dsy_loadgen.cli:main"}


def test_wheel_in_a_clean_venv_imports_every_module(clean_python, tmp_path):
    """Runs isolated from a directory with no repository above it, so a path into the tree fails."""
    probe = subprocess.run(
        [clean_python, "-I", "-c", PROBE], capture_output=True, text=True, cwd=tmp_path
    )
    assert probe.returncode == 0, probe.stderr


def test_the_console_script_runs_from_the_wheel(clean_python, tmp_path):
    script = Path(clean_python).parent / "dsy-load"
    result = subprocess.run([script, "run", "x"], capture_output=True, text=True, cwd=tmp_path)
    assert (result.returncode, result.stderr) == (3, "not implemented: owned by lane C\n")
