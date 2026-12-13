"""The point registry: a duplicate name raises, an unknown name exits 2 and every stub exits 3
naming its owner.

Intent: a point that is not built yet must fail the way a failure does, so a caller never
mistakes it for a pass.
"""

import subprocess
import sys

import pytest
from dsy_characterize import REGISTRY, Context, register
from dsy_characterize import registry as registry_module

# Each stubbed point name and the issue that builds it.
EXPECTED_OWNERS = {
    "throughput": 1045,
    "latency": 1045,
    "compile": 1046,
    "aggregate": 1046,
    "caps": 1047,
    "controlplane": 1047,
    "footprint": 1048,
    "nodesize-platform": 1050,
}


def run_module(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "dsy_characterize", *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_every_point_of_the_lane_issues_is_registered_with_its_owner():
    assert {name: p.owner for name, p in REGISTRY.items()} == EXPECTED_OWNERS


# The points a lane has built run on a cluster, so they are no longer stubs.
BUILT = {
    "throughput",
    "latency",
    "compile",
    "aggregate",
    "caps",
    "controlplane",
    "footprint",
    "nodesize-platform",
}


@pytest.mark.parametrize(
    "name,owner", sorted((n, o) for n, o in EXPECTED_OWNERS.items() if n not in BUILT)
)
def test_a_stub_exits_3_and_names_its_owner(name, owner):
    result = run_module(name)
    assert (result.returncode, result.stderr, result.stdout) == (
        3,
        f"not implemented: owned by #{owner}\n",
        "",
    )


def test_an_unregistered_name_exits_2():
    result = run_module("nothing_here")
    assert result.returncode == 2
    assert "unknown point 'nothing_here'" in result.stderr
    assert "Traceback" not in result.stderr


def test_no_argument_exits_2_with_usage():
    result = run_module()
    assert (result.returncode, result.stderr.startswith("usage:")) == (2, True)


def test_list_prints_every_registered_point():
    result = run_module("--list")
    assert (result.returncode, result.stdout.split()) == (0, sorted(EXPECTED_OWNERS))


def test_a_duplicate_name_raises():
    with pytest.raises(ValueError, match="'throughput' is already registered, by issue #1045"):
        register("throughput", owner=1, run=lambda ctx: None, measure=lambda raw: [])


def test_a_registered_point_runs_then_measures(monkeypatch, tmp_path):
    calls = []
    scratch = dict(registry_module.REGISTRY)
    monkeypatch.setattr(registry_module, "REGISTRY", scratch)
    register(
        "scratch",
        owner=1,
        run=lambda ctx: calls.append(("run", ctx)) or "raw",
        measure=lambda raw: calls.append(("measure", raw)) or [],
    )
    assert registry_module.main(["scratch"]) == 0
    assert [c[0] for c in calls] == ["run", "measure"]
    assert isinstance(calls[0][1], Context) and calls[1][1] == "raw"


def test_the_package_imports_with_no_cluster_and_no_docker():
    code = "import sys, dsy_characterize; assert not {'docker', 'kubernetes'} & set(sys.modules)"
    assert (
        subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=120,
            env={"PATH": ""},
        ).returncode
        == 0
    )
