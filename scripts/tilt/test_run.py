"""scripts/tilt/run.sh applies ci or soak only to a cluster up.sh recorded for that preset.

A `run.sh ci` on a cluster recorded as soak rolled dispatch and admission to the ci tenancy
profile, which refused the soak tenants. flock and tilt are fakes that log their arguments, so
no run reaches the live cluster or waits on its lock.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")


@pytest.fixture
def cluster(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("flock", "tilt"):
        fake = bin_dir / name
        fake.write_text(
            f'#!{BASH}\necho "${{0##*/}} $*" >>"$FAKE_LOG"\neval "${{FAKE_{name.upper()}:-}}"\n'
        )
        fake.chmod(0o755)
    (tmp_path / "state").mkdir()
    return tmp_path


def record(cluster, owner):
    (cluster / "state/cluster.owner").write_text(owner + "\n")


def run_sh(cluster, profile, **env):
    log = cluster / "calls.log"
    log.touch()
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    result = subprocess.run(
        [BASH, "scripts/tilt/run.sh", profile],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={
            **base,
            "PATH": f"{cluster / 'bin'}:{base['PATH']}",
            "FAKE_LOG": str(log),
            "DSY_STATE_DIR": str(cluster / "state"),
            **env,
        },
        timeout=60,
    )
    return result, log.read_text().splitlines()


@pytest.mark.parametrize("profile, owner", [("ci", "soak"), ("soak", "ci"), ("ci", None)])
def test_a_cluster_started_for_another_preset_is_refused_before_the_lock(cluster, profile, owner):
    if owner is not None:
        record(cluster, owner)
    result, calls = run_sh(cluster, profile)
    assert (result.returncode, result.stderr.strip()) == (
        4,
        f"refused: cluster dsy was started for preset {owner or 'unknown'}, not {profile}",
    )
    assert calls == []


@pytest.mark.parametrize("profile", ["ci", "soak"])
def test_a_cluster_started_for_the_preset_gets_its_profile(cluster, profile):
    record(cluster, profile)
    result, calls = run_sh(cluster, profile)
    assert result.returncode == 0, result.stderr
    assert calls == ["flock -w 900 9", f"tilt ci -- --profile {profile}"]


def test_a_cluster_started_again_for_soak_while_ci_waits_for_the_lock_is_refused(cluster):
    record(cluster, "ci")
    switch = f"echo soak >{cluster / 'state/cluster.owner'}"
    result, calls = run_sh(cluster, "ci", FAKE_FLOCK=switch)
    assert (result.returncode, result.stderr.strip()) == (
        4,
        "refused: cluster dsy was started for preset soak, not ci",
    )
    assert calls == ["flock -w 900 9"]
