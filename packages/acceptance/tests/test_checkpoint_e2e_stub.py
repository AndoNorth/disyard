"""STUB: until lane E replaces the recipe, it exits 3 and names the lane that owns it."""

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/checkpoint-e2e.sh"
RECIPE = Path(__file__).resolve().parents[3] / "just/acceptance.just"


def test_the_recipe_exits_3_with_its_owner():
    result = subprocess.run([str(SCRIPT), "-k", "worker_kill"], capture_output=True, text=True)
    assert (result.returncode, result.stderr) == (3, "not implemented: owned by lane E\n")


def test_the_just_recipe_forwards_its_arguments_to_the_script():
    assert "checkpoint-e2e *args:\n    scripts/checkpoint-e2e.sh {{args}}" in RECIPE.read_text()
