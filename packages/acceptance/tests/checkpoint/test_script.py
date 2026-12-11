"""`scripts/checkpoint-e2e.sh`: its exit codes before any scenario runs (spec 22, section 2)."""

import os
import socket
import subprocess
from pathlib import Path

import pytest
from dsy_acceptance.checkpoint.select import SCENARIOS, select

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = "scripts/checkpoint-e2e.sh"


def run(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    return subprocess.run(
        ["bash", SCRIPT, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, **(env or {})},
        timeout=120,
    )


def test_an_unknown_scenario_is_a_usage_error_that_lists_the_ids():
    result = run("-k", "no_such_scenario")
    assert result.returncode == 2
    assert f"unknown scenario 'no_such_scenario', one of: {', '.join(SCENARIOS)}" in result.stderr


def test_a_k_without_an_id_is_a_usage_error():
    assert run("-k").returncode == 2


def test_k_picks_exactly_one_scenario_and_no_k_picks_all():
    assert select(["worker_kill"]) == [SCENARIOS["worker_kill"]]
    assert select([]) == list(SCENARIOS.values())


def test_no_cluster_is_exit_4_that_names_the_endpoint_with_no_traceback():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        endpoint = f"127.0.0.1:{probe.getsockname()[1]}"
    result = run(env={"DSY_CLUSTER_LOCK_HELD": "1", "DSY_DISPATCH_ENDPOINT": endpoint})
    assert (result.returncode, result.stderr.strip()) == (
        4,
        f"refused: {endpoint} unreachable, is the cluster up",
    )
    assert "Traceback" not in result.stderr


@pytest.fixture
def stub_flock(tmp_path):
    fake = tmp_path / "flock"
    fake.write_text("#!/usr/bin/env bash\nexit 1\n")
    fake.chmod(0o755)
    return {"PATH": f"{tmp_path}:{os.environ['PATH']}"}


def test_a_lock_wait_that_runs_out_is_exit_4(stub_flock):
    result = run(env=stub_flock)
    assert result.returncode == 4
    assert (
        result.stderr.strip().splitlines()[-1]
        == "refused: could not take /tmp/dsy-cluster.lock in 900 s"
    )
