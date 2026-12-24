"""The rules of the node loss entry, checked against stand-ins without a cluster: the reachability
line, where on a preset with one simulate node the scenario records `not_reachable`, injects
nothing and exits without failing (issue acceptance of X.5 on `ci`), and the deadline of the wait
for the moved pod."""

import contextlib

import pytest
from dsy_acceptance.failures.execution import node
from dsy_faults.bounds import bound_s
from dsy_faults.cluster import Observation, Pod
from dsy_faults.record import path_in, read


class Untouched:
    """A surfaces stand-in that fails the test on any cluster call."""

    def __getattr__(self, name):
        raise AssertionError(f"the scenario touched the cluster through {name}")


def test_one_simulate_node_records_not_reachable(monkeypatch, tmp_path):
    @contextlib.contextmanager
    def live():
        yield Untouched()

    monkeypatch.setattr(node, "live", live)
    monkeypatch.setattr(node, "ready_nodes", lambda surfaces: {"dsy-worker3": True})
    monkeypatch.setenv("DSY_FAILURES_RUN_DIR", str(tmp_path))
    monkeypatch.setenv("DSY_PRESET", "ci")
    monkeypatch.setenv("DSY_HOST", "test-host")
    monkeypatch.setenv("DSY_SHA", "0" * 40)

    node.node_loss()

    record = read(path_in(tmp_path, "node_loss"))
    assert record.verdict == "not_reachable"
    assert "1 simulate node" in record.observed[0]


def test_two_simulate_nodes_are_not_short_circuited(monkeypatch):
    @contextlib.contextmanager
    def live():
        yield Untouched()

    monkeypatch.setattr(node, "live", live)
    monkeypatch.setattr(node, "ready_nodes", lambda surfaces: {"a": True, "b": True})
    # The next cluster call is the replica read, which the stand-in refuses: the scenario got past
    # the reachability check.
    monkeypatch.setattr(
        node, "deployment", lambda surfaces: (_ for _ in ()).throw(RuntimeError("past the check"))
    )
    with pytest.raises(RuntimeError, match="past the check"):
        node.node_loss()


class Stop(Exception):
    pass


class Recorded:
    """A surfaces and cluster stand-in for preset `soak`: it answers every wait at once and records
    its deadline, and stops the scenario at the wait for the pod on the other node."""

    def __init__(self):
        self.cluster = self
        self.deadlines: dict[str, float] = {}

    def wait_for(self, state, deadline_s):
        self.deadlines[state.name] = deadline_s
        if state.name.startswith("the simulate pod is Ready on node"):
            raise Stop
        return Observation(True, "answered by the stand-in")

    def scale(self, name, replicas):
        pass

    def node_stop(self, name):
        pass

    def node_start(self, name):
        pass

    def submit(self, seconds):
        return object()

    def running_pod(self, job):
        return 1, "simulate-worker-7d9f8b6c4-x2kqp"

    def pods(self):
        return [
            Pod(
                "simulate-worker-7d9f8b6c4-x2kqp",
                "dsy-workers",
                "0b6c1e9a-3f2d-4c8e-9a71-5d4e2f8b1c03",
                "dsy-worker4",
                "Running",
            )
        ]


def test_pod_wait_counts_the_eviction_toleration_once(monkeypatch):
    """The catalogue's node grace already holds the 300 s tolerations the API server adds to every
    pod, so the wait for the pod on the other node is the bound's factor with no eviction term
    added a second time."""
    recorded = Recorded()

    @contextlib.contextmanager
    def live():
        yield recorded

    monkeypatch.setattr(node, "live", live)
    monkeypatch.setattr(node, "ready_nodes", lambda s: {"dsy-worker4": True, "dsy-worker5": True})
    monkeypatch.setattr(node, "deployment", lambda s: {"spec": {"replicas": 2}})

    with pytest.raises(Stop):
        node.node_loss()

    value_s, _ = bound_s(node.entry_of("node_loss"))
    assert recorded.deadlines["the simulate pod is Ready on node dsy-worker5"] == (
        node.WAIT_FACTOR * value_s
    )
