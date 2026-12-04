"""One contract for every `Cluster`: FakeCluster here, and the real kubectl and docker wrappers in
lane I, so the fake
cannot drift from the real thing. A subclass supplies the `cluster` and `target` fixtures and
nothing else."""

import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

import pytest
from dsy_faults import (
    Alert,
    Cluster,
    DeadlineExceeded,
    FakeCluster,
    NotFound,
    Observation,
    Pod,
    State,
)

DEPLOYMENT = "dsy-workers/simulate"


@dataclass
class Target:
    """What a scenario aims at: a label selector, the deployment and node it belongs to, and a read
    of the pods."""

    selector: str
    deployment: str
    node: str
    pods: Callable[[], list[Pod]]


class ClusterContract:
    @pytest.fixture
    def cluster(self) -> Cluster:
        raise NotImplementedError

    @pytest.fixture
    def target(self) -> Target:
        raise NotImplementedError

    def running(self, target: Target) -> State:
        def probe() -> Observation:
            pods = [p for p in target.pods() if p.phase == "Running"]
            return Observation(bool(pods), f"{len(pods)} running pods")

        return State("a simulate pod is running", probe)

    def test_a_forced_delete_returns_the_pod_and_a_replacement_has_a_new_uid(self, cluster, target):
        before = target.pods()
        deleted = cluster.delete_pod(target.selector, 0)
        assert {p.uid for p in deleted} == {p.uid for p in before}
        cluster.wait_for(self.running(target), 120)
        assert {p.uid for p in target.pods()}.isdisjoint({p.uid for p in before})

    def test_deleting_a_pod_that_does_not_exist_raises_not_found(self, cluster):
        with pytest.raises(NotFound):
            cluster.delete_pod("app=nothing-here", None)

    def test_a_rollout_restart_returns_a_newer_generation_each_time(self, cluster, target):
        first = cluster.rollout_restart(target.deployment)
        assert cluster.rollout_restart(target.deployment) == first + 1

    def test_restarting_a_deployment_that_does_not_exist_raises_not_found(self, cluster):
        with pytest.raises(NotFound):
            cluster.rollout_restart("dsy-workers/nothing-here")

    def test_scaling_to_zero_removes_the_pods_and_scaling_back_restores_them(self, cluster, target):
        cluster.scale(target.deployment, 0)
        cluster.wait_for(
            State("no pods", lambda: Observation(not target.pods(), f"{len(target.pods())} pods")),
            120,
        )
        cluster.scale(target.deployment, 1)
        cluster.wait_for(self.running(target), 120)

    def test_scaling_a_deployment_that_does_not_exist_raises_not_found(self, cluster):
        with pytest.raises(NotFound):
            cluster.scale("dsy-workers/nothing-here", 1)

    def test_a_stopped_node_starts_again(self, cluster, target):
        cluster.node_stop(target.node)
        cluster.node_start(target.node)
        cluster.wait_for(self.running(target), 120)

    @pytest.mark.parametrize("method", ["node_stop", "node_start"])
    def test_a_node_that_does_not_exist_raises_not_found(self, cluster, method):
        with pytest.raises(NotFound):
            getattr(cluster, method)("node-that-is-not-there")

    def test_a_wait_that_is_already_satisfied_returns_without_reading_twice(self, cluster):
        reads = []

        def probe() -> Observation:
            reads.append(1)
            return Observation(True, "there")

        assert cluster.wait_for(State("already there", probe), 30) == Observation(True, "there")
        assert len(reads) == 1

    def test_a_wait_past_its_deadline_raises_with_the_state_and_the_last_thing_read(self, cluster):
        with pytest.raises(DeadlineExceeded) as raised:
            cluster.wait_for(State("never true", lambda: Observation(False, "still 3 of 4")), 10)
        assert (raised.value.state, raised.value.deadline_s, raised.value.last) == (
            "never true",
            10,
            "still 3 of 4",
        )

    def test_alerts_are_a_list_of_alerts_and_annotating_returns_nothing(self, cluster):
        assert all(isinstance(a, Alert) for a in cluster.alerts())
        assert cluster.annotate("scenario worker_crash_hard started") is None


class TestFakeCluster(ClusterContract):
    @pytest.fixture
    def fake(self) -> FakeCluster:
        return FakeCluster(
            deployments={DEPLOYMENT: ("dsy-workers", 1, {"app": "simulate"})},
            nodes=("simulate-1", "simulate-2"),
        )

    @pytest.fixture
    def cluster(self, fake) -> FakeCluster:
        return fake

    @pytest.fixture
    def target(self, fake) -> Target:
        return Target("app=simulate", DEPLOYMENT, "simulate-1", fake.pods)

    def test_the_fake_satisfies_the_interface(self, fake):
        assert isinstance(fake, Cluster)

    def test_a_pod_of_a_stopped_node_moves_to_the_other_node(self, fake, target):
        node = target.pods()[0].node
        fake.node_stop(node)
        fake.wait_for(self.running(target), 120)
        assert target.pods()[0].node != node

    def test_the_fake_records_the_alert_it_is_told_to_fire_and_the_annotation(self, fake):
        fake.firing.append(Alert("DsyWatchdog", "firing", "2026-12-04T22:00:00Z"))
        fake.annotate("run started")
        assert ([a.name for a in fake.alerts()], fake.annotations) == (
            ["DsyWatchdog"],
            ["run started"],
        )


def test_the_package_imports_with_no_kubectl_and_no_docker_on_the_path():
    result = subprocess.run(
        [sys.executable, "-c", "import dsy_faults, dsy_faults.kube, dsy_faults.docker"],
        capture_output=True,
        text=True,
        env={"PATH": ""},
    )
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize("module,name", [("kube", "KubeCluster"), ("docker", "DockerCluster")])
def test_the_real_wrappers_name_their_owner_until_lane_i_writes_them(module, name):
    wrapper = getattr(__import__(f"dsy_faults.{module}", fromlist=[name]), name)
    with pytest.raises(NotImplementedError, match="owned by lane I"):
        wrapper()
