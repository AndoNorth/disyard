"""The harness of the exit test: every test of this directory is marked `cluster` and skips unless
DSY_LOAD_API names `<dispatch host:port>,<control host:port>`, the two listeners of a deployed `ci`
cluster. The tests run `dsy-load` as a subprocess, the way an operator does, and read the run
directory it wrote, so the ledger is the witness and nothing here reaches into the tool."""

import json
import os
import secrets
import subprocess
import sys
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

import pytest
from dsy_clusterkit import Forward
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.observe import KUBE_CONTEXT

ENV = "DSY_LOAD_API"
PRESETS = Path(str(files("dsy_loadgen") / "presets"))
SCENARIOS = Path(__file__).parent / "scenarios"


@dataclass(frozen=True)
class Api:
    dispatch: str
    control: str

    @property
    def base(self) -> str:
        return f"http://{self.dispatch}"

    @property
    def control_base(self) -> str:
        return f"http://{self.control}"


TEST_TIMEOUT_S = 7200


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    here = Path(__file__).parent
    for item in items:
        if here in item.path.parents:
            item.add_marker(pytest.mark.cluster)
            # The repo-wide 300 s limit kills the whole session with the thread method, and a step
            # waits on jobs for longer than that.
            item.add_marker(pytest.mark.timeout(TEST_TIMEOUT_S))


@pytest.fixture(scope="session")
def api() -> Api:
    if not (named := os.environ.get(ENV)):
        pytest.skip(f"{ENV} names no dispatch and control endpoint")
    dispatch, control = named.split(",")
    return Api(dispatch, control)


@pytest.fixture(scope="session", autouse=True)
def object_store(api):
    """The object store has no host port, so `--verify` reads results through a loopback forward
    that lives for the session, unless DSY_LOAD_STORE already names a store."""
    if os.environ.get("DSY_LOAD_STORE"):
        yield
        return
    forward = Forward(KUBE_CONTEXT, "dsy-infra", "svc/objectstore", 8333)
    forward.open()
    os.environ["DSY_LOAD_STORE"] = f"http://127.0.0.1:{forward.port}"
    try:
        yield
    finally:
        del os.environ["DSY_LOAD_STORE"]
        forward.close()


@pytest.fixture(scope="session")
def dsy(api):
    """`dsy(*args)` runs a command of the tool and returns the finished process, whatever its exit
    code. The endpoints go where the command takes them, so a test names only what it tests."""

    def run(*args: str | Path, timeout: float = 3600) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "dsy_loadgen", *map(str, args)],
            capture_output=True, text=True, timeout=timeout, check=False,
        )  # fmt: skip

    return run


def new_run_id(name: str) -> str:
    return f"e2e-{name}-{secrets.token_hex(3)}"


def ledger_of(run_id: str) -> list:
    return read(RunDir(run_id).ledger)[0]


def requests_of(run_id: str) -> list:
    """The first `request` line of each call, in call order."""
    first = {}
    for line in ledger_of(run_id):
        if line.kind == "request":
            first.setdefault(line.call_index, line)
    return [first[index] for index in sorted(first)]


def entries_by_outcome(run_id: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for line in ledger_of(run_id):
        if line.kind == "entry":
            counts[line.outcome] = counts.get(line.outcome, 0) + 1
    return counts


def reconcile_counts(run_id: str) -> dict[str, int]:
    """The counts of the `reconcile.json` the last `reconcile` of the run wrote."""
    return json.loads((RunDir(run_id).path / "reconcile.json").read_text())["counts"]


def clean(counts: dict[str, int]) -> bool:
    return not any(
        counts[name] for name in ("stuck", "lost", "duplicated", "unexpected", "unknown")
    )


def shown(done: subprocess.CompletedProcess) -> str:
    return f"exit {done.returncode}\nstdout:\n{done.stdout}\nstderr:\n{done.stderr}"
