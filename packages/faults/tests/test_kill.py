"""kill_at kills a real child by SIGKILL only after the named effect appeared (the epic 15 I.3
issue), and the wrappers forward to the handles they are given."""

import signal
import socket
import subprocess
import sys

import pytest
from dsy_faults import NotFound, Observation, ObservedStateNeverReached, State
from dsy_faults.kill import ClusterkitCluster, ContainerCluster, Process, kill_at

SERVICE = """
import socket, sys, pathlib
effect = pathlib.Path(sys.argv[2])
if sys.argv[3] == "write":
    effect.write_text("row")
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", int(sys.argv[1]))); s.listen()
while True:
    c, _ = s.accept(); c.close()
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def service(tmp_path, writes: bool):
    port = free_port()
    effect = tmp_path / "effect"

    def serving() -> Observation:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return Observation(True, "accepting")
        except OSError as error:
            return Observation(False, str(error))

    process = Process(
        [sys.executable, "-c", SERVICE, str(port), str(effect), "write" if writes else "skip"],
        State("serving", serving),
    )
    seen = State(
        "row exists", lambda: Observation(effect.exists(), "row" if effect.exists() else "none")
    )
    return process, seen


@pytest.mark.integration
def test_the_child_dies_of_sigkill_after_the_effect_and_serves_again(tmp_path):
    process, seen = service(tmp_path, writes=True)
    result = kill_at(process, seen, deadline_s=20)
    assert result.exit_status == -signal.SIGKILL
    assert result.effect.satisfied and result.served_again.satisfied


@pytest.mark.integration
def test_no_kill_when_the_effect_never_appears(tmp_path):
    process, seen = service(tmp_path, writes=False)
    with pytest.raises(ObservedStateNeverReached) as raised:
        kill_at(process, seen, deadline_s=1, serve_deadline_s=20)
    assert raised.value.last == "none"
    leftovers = subprocess.run(["pgrep", "-f", str(tmp_path)], capture_output=True)
    assert leftovers.returncode == 1


class Handle:
    def __init__(self):
        self.calls = []

    def stop(self):
        self.calls.append("stop")

    def start(self):
        self.calls.append("start")

    def pause(self):
        self.calls.append("pause")

    def resume(self):
        self.calls.append("resume")


def test_container_cluster_forwards_to_the_named_container():
    handle = Handle()
    cluster = ContainerCluster({"n1": handle})
    cluster.node_stop("n1")
    cluster.node_start("n1")
    cluster.node_pause("n1")
    cluster.node_resume("n1")
    assert handle.calls == ["stop", "start", "pause", "resume"]
    with pytest.raises(NotFound):
        cluster.node_stop("missing")


def test_clusterkit_cluster_restarts_a_namespaced_deployment_and_returns_its_generation():
    calls = []

    def kubectl(context, *args):
        calls.append((context, args))
        return "7" if args[1] == "get" else ""

    generation = ClusterkitCluster("kind-dsy", kubectl).rollout_restart("dsy-control/admission")
    assert generation == 7
    assert calls[0] == (
        "kind-dsy",
        ("--namespace=dsy-control", "rollout", "restart", "deployment/admission"),
    )
