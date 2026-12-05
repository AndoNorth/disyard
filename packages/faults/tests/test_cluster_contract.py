"""The `Cluster` contract run against FakeCluster, and the wrappers that are not written yet."""

import subprocess
import sys

import pytest
from dsy_faults import Alert, Cluster, FakeCluster, Observation, State
from dsy_faults.testing import ClusterContract, Target

DEPLOYMENT = "dsy-workers/simulate"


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

    def test_a_replacement_is_running_after_start_steps_unsatisfied_reads(self, fake, target):
        fake.delete_pod(target.selector, 0)
        reads = []

        def probe() -> Observation:
            running = [p for p in target.pods() if p.phase == "Running"]
            reads.append(bool(running))
            return Observation(bool(running), "")

        fake.wait_for(State("running", probe), 120)
        assert reads == [False] * fake.start_steps + [True]

    def test_a_deployment_whose_name_prefixes_another_keeps_its_own_pods(self):
        fake = FakeCluster(
            deployments={
                "ns/temporal": ("ns", 1, {"app": "temporal"}),
                "ns/temporal-bootstrap": ("ns", 1, {"app": "bootstrap"}),
            },
        )
        bootstrap = [p for p in fake.pods() if p.labels["app"] == "bootstrap"]
        fake.scale("ns/temporal", 0)
        assert fake.pods() == bootstrap
        assert bootstrap[0].phase == "Running"


def test_the_package_imports_with_no_kubectl_and_no_docker_on_the_path():
    result = subprocess.run(
        [sys.executable, "-c", "import dsy_faults, dsy_faults.kube, dsy_faults.docker"],
        capture_output=True,
        text=True,
        env={"PATH": ""},
    )
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize("module,name", [("kube", "KubeCluster"), ("docker", "DockerCluster")])
def test_the_real_wrappers_name_their_owner_until_they_are_written(module, name):
    wrapper = getattr(__import__(f"dsy_faults.{module}", fromlist=[name]), name)
    with pytest.raises(NotImplementedError, match="owned by #1010"):
        wrapper()
