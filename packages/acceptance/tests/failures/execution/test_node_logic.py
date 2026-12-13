"""The reachability line of the node loss entry: on a preset with one simulate node, the scenario
records `not_reachable`, injects nothing and exits without failing (issue acceptance of X.5 on
`ci`). Runs without a cluster."""

import contextlib

import pytest
from dsy_acceptance.failures.execution import node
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
