"""The `Cluster` contract run against FakeCluster and, on demand, against the real wrappers."""

import subprocess
import sys

import pytest
from dsy_faults import Alert, Cluster, FakeCluster, Observation, State
from dsy_faults.kube import KubeCluster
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


NAMESPACE = "dsy-faults-contract"
SELECTOR = "app=faults-contract"
SCRATCH_DEPLOYMENT = f"{NAMESPACE}/simulate"
SIMULATE_NODE = "dsy-worker4"
MANIFEST = f"""
apiVersion: v1
kind: Namespace
metadata: {{name: {NAMESPACE}}}
---
apiVersion: apps/v1
kind: Deployment
metadata: {{name: simulate, namespace: {NAMESPACE}}}
spec:
  replicas: 1
  selector: {{matchLabels: {{app: faults-contract}}}}
  template:
    metadata: {{labels: {{app: faults-contract}}}}
    spec:
      nodeSelector: {{dsy.dev/pool: simulate}}
      tolerations: [{{key: dsy.dev/pool, operator: Exists}}]
      terminationGracePeriodSeconds: 1
      containers:
        - {{name: pause, image: "registry.k8s.io/pause:3.10", imagePullPolicy: IfNotPresent}}
"""


def kubectl(*args: str, stdin: str | None = None) -> None:
    subprocess.run(
        ["kubectl", "--context=kind-dsy", *args], input=stdin, text=True, check=True, timeout=300
    )


@pytest.fixture(scope="module")
def real():
    cluster = KubeCluster("dsy")
    kubectl("apply", "-f", "-", stdin=MANIFEST)
    try:
        yield cluster
    finally:
        kubectl("delete", "namespace", NAMESPACE, "--wait=false", "--ignore-not-found")


@pytest.mark.failure
class TestKubeCluster(ClusterContract):
    """The same contract against a throwaway deployment on the `dsy` kind cluster that `just up`
    started. Run under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1`."""

    @pytest.fixture
    def cluster(self, real) -> KubeCluster:
        return real

    @pytest.fixture
    def target(self, real) -> Target:
        return Target(SELECTOR, SCRATCH_DEPLOYMENT, SIMULATE_NODE, lambda: real.pods(SELECTOR))

    def test_alerts_are_a_list_of_alerts_and_annotating_returns_nothing(self, cluster):
        pytest.skip("the alert reader and the annotations are not part of the injectors")
