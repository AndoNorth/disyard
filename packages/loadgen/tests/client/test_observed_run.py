"""`run` and `control` build the observers of the scenario: annotations, warnings and notes."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import dsy_clusterkit
import pytest
from dsy_loadgen import observe
from dsy_loadgen.cli import main
from dsy_loadgen.client import execute
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.testing import FakeApi

from .conftest import scenario

RUN = "o1"
BODY = (
    "schema: urn:dsy:schema:load:1.0\nname: t\nseed: 1\n"
    "tenants: [{name: acme, shape: echo}]\nshapes: [{name: echo}]\n"
    "arrival: {kind: burst}\njobs: 4\n"
)


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("DSY_STATE_DIR", str(tmp_path / "cluster"))
    (tmp_path / "cluster").mkdir()
    return tmp_path


@pytest.fixture
def grafana(state, monkeypatch):
    (state / "cluster" / "grafana.credential").write_text("secret\n")
    posted = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(observe.Annotator.__init__, "__defaults__", (base,))
    yield posted
    server.shutdown()
    server.server_close()


@pytest.fixture
def no_prometheus(monkeypatch):
    class NoForward:
        def __init__(self, *args, **kwargs):
            pass

        def open(self, timeout_s):
            raise OSError("no cluster")

    monkeypatch.setattr(dsy_clusterkit, "Forward", NoForward)


def scenario_file(state, observers: str) -> str:
    path = state / "s.yaml"
    path.write_text(BODY + f"observers: {observers}\n")
    return str(path)


def notes(run_id=RUN):
    return [x.text for x in read(RunDir(run_id).ledger)[0] if x.kind == "note"]


def test_run_annotates_its_start_and_end_and_control_annotates_each_action(state, grafana):
    path = scenario_file(state, "{prometheus: {mode: off}}")
    with FakeApi() as api:
        assert main(["run", path, "--run-id", RUN, "--endpoint", api.dispatch_endpoint]) == 0
        assert [a["tags"] for a in grafana] == [["load", "start"], ["load", "end"]]
        group = next(x.group for x in read(RunDir(RUN).ledger)[0] if x.kind == "request")
        argv = ["control", RUN, "cancel", "--group", group, "--control-endpoint"]
        assert main([*argv, api.control_endpoint, "--endpoint", api.dispatch_endpoint]) == 0
    assert [a["tags"] for a in grafana][2:] == [["load", "control"]]
    assert all(RUN in a["text"] for a in grafana)


def test_run_without_the_stack_warns_once_per_observer_and_notes_each(state, no_prometheus, capsys):
    path = scenario_file(state, "{prometheus: {wait_published: true}}")
    with FakeApi() as api:
        assert main(["run", path, "--run-id", RUN, "--endpoint", api.dispatch_endpoint]) == 0
    warnings = [x for x in capsys.readouterr().err.splitlines() if x.startswith("warning:")]
    assert len(warnings) == len(notes()) == 2
    assert "prometheus" in warnings[0] and "wait_published skipped" in warnings[0]
    assert "grafana" in warnings[1]


def test_the_wait_starts_at_the_last_entry_of_the_run(state):
    seen = []

    class Hooks:
        def before_run(self, run):
            pass

        def after_run(self, run):
            seen.append(run.get("last_entry_at"))

        def on_control(self, control):
            pass

        def close(self):
            pass

    with FakeApi() as api:
        execute(
            scenario(jobs=3), RUN, api.dispatch_endpoint, RunDir(RUN), observe=lambda _: Hooks()
        )
    entries = [x for x in read(RunDir(RUN).ledger)[0] if x.kind == "entry"]
    assert seen == [max(x.ts.timestamp() for x in entries)]


def test_after_run_can_still_write_to_the_ledger(state):
    class Hooks:
        def __init__(self, writer):
            self.writer = writer

        def before_run(self, run):
            pass

        def after_run(self, run):
            from datetime import UTC, datetime

            from dsy_loadgen.models import NoteLine

            self.writer.append(
                NoteLine(kind="note", ts=datetime.now(UTC), run_id=RUN, text="after")
            )

        def on_control(self, control):
            pass

        def close(self):
            pass

    with FakeApi() as api:
        execute(scenario(jobs=2), RUN, api.dispatch_endpoint, RunDir(RUN), observe=Hooks)
    assert notes() == ["after"]


# The forward to Prometheus, which a run opens through kubectl.

STAND_IN_KUBECTL = """
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

with open(os.environ["STAND_IN_KUBECTL_PIDS"], "a") as pids:
    pids.write(f"{os.getpid()}\\n")


class NoSeries(BaseHTTPRequestHandler):
    def do_GET(self):
        body = {"status": "success", "data": {"resultType": "vector", "result": []}}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *args):
        pass


HTTPServer(("127.0.0.1", int(sys.argv[-1].split(":")[0])), NoSeries).serve_forever()
"""
PROMETHEUS_ONLY = "{prometheus: {mode: auto}, grafana: {mode: off}}"


class StandInKubectl:
    """A kubectl first on PATH whose port-forward serves a Prometheus with no series on the local
    port it is given, and records its process id."""

    def __init__(self, folder: Path):
        self.path = folder / "kubectl"
        self.path.write_text(f"#!{sys.executable}\n{STAND_IN_KUBECTL}")
        self.path.chmod(0o755)
        self.pids = folder / "kubectl.pids"

    def started(self) -> list[int]:
        return [int(x) for x in self.pids.read_text().split()] if self.pids.exists() else []

    def running(self, pid: int) -> bool:
        # A reused process id runs another command line, and a zombie's is empty.
        try:
            return str(self.path).encode() in Path(f"/proc/{pid}/cmdline").read_bytes()
        except FileNotFoundError:
            return False


@pytest.fixture
def kubectl(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    stand_in = StandInKubectl(folder)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    monkeypatch.setenv("STAND_IN_KUBECTL_PIDS", str(stand_in.pids))
    yield stand_in
    for pid in stand_in.started():
        if stand_in.running(pid):
            os.kill(pid, signal.SIGKILL)


def test_a_refused_run_ends_its_prometheus_forward_before_it_returns(state, kubectl):
    """A run that ends in an error leaves no port-forward behind, in a process that lives on."""
    path = scenario_file(state, PROMETHEUS_ONLY)
    with FakeApi() as api:
        api.fail("submit", "HEADER_TOO_LARGE")
        assert main(["run", path, "--run-id", RUN, "--endpoint", api.dispatch_endpoint]) == 4
    observations = [x.name for x in read(RunDir(RUN).ledger)[0] if x.kind == "observation"]
    assert observations == ["caps"]
    (pid,) = kubectl.started()
    assert not kubectl.running(pid)


STEADY = (
    "schema: urn:dsy:schema:load:1.0\nname: steady\nseed: 5\n"
    "tenants: [{name: acme, shape: echo}]\nshapes: [{name: echo}]\n"
    "arrival: {kind: steady, rate_per_s: 6, entries_per_call: 3, process: fixed,"
    " calls_in_flight: 2}\n"
    f"jobs: 3000\nobservers: {PROMETHEUS_ONLY}\n"
)


def test_a_killed_run_leaves_no_prometheus_forward(state, kubectl):
    """A run killed while it sends, which no handler can catch, leaves no port-forward behind."""
    path = state / "steady.yaml"
    path.write_text(STEADY)
    with FakeApi(latency_s=0.3) as api:
        child = subprocess.Popen(
            [sys.executable, "-m", "dsy_loadgen", "run", str(path), "--run-id", RUN,
             "--endpoint", api.dispatch_endpoint],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        try:
            ledger = RunDir(RUN).ledger
            deadline = time.monotonic() + 60
            while not (ledger.exists() and b'"kind":"request"' in ledger.read_bytes()):
                assert time.monotonic() < deadline and child.poll() is None, "no call went"
                time.sleep(0.02)
            child.send_signal(signal.SIGKILL)
            assert child.wait(timeout=10) == -signal.SIGKILL
        finally:
            child.kill()
    (pid,) = kubectl.started()
    deadline = time.monotonic() + 10
    while kubectl.running(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not kubectl.running(pid)
