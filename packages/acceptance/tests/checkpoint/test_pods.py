"""The pod operations of the scenarios, against the library's in-memory cluster."""

import pytest
from dsy_acceptance.checkpoint import pods
from dsy_faults import FakeCluster, FaultsError

LABELS = {"app.kubernetes.io/name": "simulate-worker"}


class Library(FakeCluster):
    """The fake with the selector read `KubeCluster.pods` has, which the interface does not."""

    def pods(self, selector: str = ""):
        wanted = dict(pair.split("=", 1) for pair in selector.split(",") if pair)
        return [p for p in super().pods() if all(p.labels.get(k) == v for k, v in wanted.items())]


def cluster(replicas: int = 1) -> Library:
    return Library({"dsy-workers/simulate-worker": ("dsy-workers", replicas, LABELS)})


def test_a_hard_delete_is_forced_at_grace_zero():
    fake = cluster()
    (old,) = fake.pods()
    pods.delete_pod("dsy-workers", old.name, 0, fake)
    assert [c.args for c in fake.calls if c.method == "delete_pod"] == [
        ("app.kubernetes.io/name=simulate-worker", 0)
    ]


def test_a_graceful_delete_keeps_the_grace_period_of_the_pod():
    fake = cluster()
    (old,) = fake.pods()
    pods.delete_pod("dsy-workers", old.name, None, fake)
    assert [c.args[1] for c in fake.calls if c.method == "delete_pod"] == [None]


def test_a_delete_that_would_take_a_second_pod_is_refused():
    fake = cluster(replicas=2)
    first = fake.pods()[0]
    with pytest.raises(FaultsError, match="refusing to delete"):
        pods.delete_pod("dsy-workers", first.name, 0, fake)
    assert not [c for c in fake.calls if c.method == "delete_pod"]


def test_the_replacement_is_the_running_pod_that_is_not_the_old_one():
    fake = cluster()
    (old,) = fake.pods()
    pods.delete_pod("dsy-workers", old.name, 0, fake)
    assert fake.pods()[0].phase == "Pending"
    name = pods.wait_replacement(
        "dsy-workers", "app.kubernetes.io/name=simulate-worker", old.name, 60, fake
    )
    assert name != old.name
    assert fake.pods()[0].name == name
