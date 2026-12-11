"""Preset budget tests, run by `just ci`: at most 6 CPUs and 19,938 MiB, observability included."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PRESETS = ["ci", "dev", "soak"]
MAX_CPUS = 6
# The WSL VM's 24,034 MiB less the 4 GiB left for the agents and the rest of the VM.
MAX_MEMORY_MIB = 19938


def sized(preset, obs):
    """The preset as DSY_OBS sizes it; dev has no observability stack and stays as it is."""
    env = {**os.environ, "DSY_OBS": obs}
    out = subprocess.run(
        [ROOT / "scripts/cluster/obs.sh", "preset", preset],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    return yaml.safe_load(out.stdout) if out.returncode == 0 else None


@pytest.mark.parametrize("preset", PRESETS)
@pytest.mark.parametrize("obs", ["on", "off"])
def test_node_caps_sum_within_the_host_budget(preset, obs):
    data = sized(preset, obs)
    if data is None:
        assert preset == "dev" and obs == "on"
        return
    cpus = sum(n["count"] * n["cpus"] for n in data["nodes"])
    memory = sum(n["count"] * n["memory_mib"] for n in data["nodes"])
    assert cpus <= MAX_CPUS
    assert memory == data["memory_mib"] <= MAX_MEMORY_MIB
    if obs == "off":
        assert cpus == data["cpus"]


def test_soak_uses_the_whole_budget_with_observability_on():
    data = sized("soak", "on")
    assert sum(n["count"] * n["cpus"] for n in data["nodes"]) == 6
    assert data["memory_mib"] == 18944
