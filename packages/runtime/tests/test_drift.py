"""The committed schemas must equal what the models generate."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from dsy_runtime.gen import FILES

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = [relative for _, relative, _ in FILES.values()]
# Adds one optional field to a model, then runs the drift check against the committed schemas.
EDIT = """
import sys
from pydantic import create_model
from dsy_runtime import gen
model, path, contract = gen.FILES[sys.argv[1]]
edited = create_model(model.__name__, __base__=model, hint=(str | None, None))
gen.FILES[sys.argv[1]] = (edited, path, contract)
sys.exit(gen.main(["--check"]))
"""


def run(*args):
    return subprocess.run(
        [sys.executable, "-m", "dsy_runtime.gen", *args], capture_output=True, text=True
    )


def test_committed_files_match_the_models():
    result = run("--check")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name", ["input", "error", "results", "exit-classes", "build-info", "line", "meta"]
)
def test_a_model_edit_is_reported_with_the_path_of_its_schema(name):
    result = subprocess.run(
        [sys.executable, "-c", EDIT, name], capture_output=True, text=True, cwd=ROOT
    )
    assert result.returncode == 1
    assert result.stderr == f"drift: {FILES[name][1]}\n"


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
