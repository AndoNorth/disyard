"""KubeCluster builds the kubectl arguments of each injection against one context and refuses to
run without the cluster lock. The runner is recorded, so no kubectl is needed."""

import json
import subprocess

import pytest
from dsy_faults import LockNotHeld, NotFound
from dsy_faults.docker import ForeignCluster
from dsy_faults.kube import KubeCluster

POD = {
    "metadata": {
        "name": "simulate-abc",
        "namespace": "dsy-workers",
        "uid": "u-1",
        "labels": {"app": "simulate"},
    },
    "spec": {"nodeName": "dsy-simulate"},
    "status": {"phase": "Running"},
}


class Kubectl:
    def __init__(self, stdout: str = "", returncode: int = 0, stderr: str = ""):
        self.commands: list[list[str]] = []
        self.reply = (stdout, returncode, stderr)
        self.by_verb: dict[str, tuple[str, int, str]] = {}

    def __call__(self, argv: list[str]) -> subprocess.CompletedProcess:
        self.commands.append(argv)
        stdout, code, err = self.by_verb.get(argv[2], self.reply)
        return subprocess.CompletedProcess(argv, code, stdout, err)


@pytest.fixture(autouse=True)
def owned(tmp_path, monkeypatch):
    (tmp_path / "cluster.owner").write_text("ci\n")
    monkeypatch.setenv("DSY_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("DSY_CLUSTER_LOCK_HELD", "1")


def listing(*pods) -> str:
    return json.dumps({"items": list(pods)})


def test_a_hard_delete_forces_a_zero_grace_period_on_each_pod_of_the_selector():
    kubectl = Kubectl(listing(POD))
    deleted = KubeCluster("dsy", kubectl).delete_pod("app=simulate", 0)
    assert [p.uid for p in deleted] == ["u-1"]
    assert kubectl.commands == [
        [
            "kubectl",
            "--context=kind-dsy",
            "get",
            "pods",
            "--all-namespaces",
            "-l",
            "app=simulate",
            "-o",
            "json",
        ],
        [
            "kubectl",
            "--context=kind-dsy",
            "delete",
            "pod",
            "simulate-abc",
            "--namespace=dsy-workers",
            "--wait=false",
            "--grace-period=0",
            "--force",
        ],
    ]


def test_a_graceful_delete_passes_the_grace_period_and_no_force():
    kubectl = Kubectl(listing(POD))
    KubeCluster("dsy", kubectl).delete_pod("app=simulate", 30)
    assert kubectl.commands[-1][-2:] == ["--wait=false", "--grace-period=30"]


def test_a_delete_with_no_grace_leaves_the_default():
    kubectl = Kubectl(listing(POD))
    KubeCluster("dsy", kubectl).delete_pod("app=simulate", None)
    assert kubectl.commands[-1][-1] == "--wait=false"


def test_no_matching_pod_raises_not_found_and_deletes_nothing():
    kubectl = Kubectl(listing())
    with pytest.raises(NotFound):
        KubeCluster("dsy", kubectl).delete_pod("app=nothing", None)
    assert len(kubectl.commands) == 1


def test_a_rollout_restart_returns_the_deployment_generation_read_after_it():
    kubectl = Kubectl("4")
    assert KubeCluster("dsy", kubectl).rollout_restart("dsy-workers/simulate") == 4
    patch = kubectl.commands[0]
    annotations = json.loads(patch[-1])["spec"]["template"]["metadata"]["annotations"]
    assert patch[2:-1] == ["patch", "deployment", "simulate", "--namespace=dsy-workers", "-p"]
    assert list(annotations) == ["kubectl.kubernetes.io/restartedAt"]
    assert [c[2:] for c in kubectl.commands[1:]] == [
        [
            "get",
            "deployment",
            "simulate",
            "--namespace=dsy-workers",
            "-o",
            "jsonpath={.metadata.generation}",
        ],
    ]


def test_scale_sets_the_replica_count_of_the_deployment():
    kubectl = Kubectl()
    KubeCluster("dsy", kubectl).scale("dsy-workers/simulate", 0)
    assert kubectl.commands[0][2:] == [
        "scale",
        "deployment/simulate",
        "--namespace=dsy-workers",
        "--replicas=0",
    ]


def test_a_deployment_kubectl_reports_not_found_raises_not_found():
    kubectl = Kubectl(
        returncode=1, stderr='Error from server (NotFound): deployments "x" not found'
    )
    with pytest.raises(NotFound):
        KubeCluster("dsy", kubectl).scale("dsy-workers/x", 1)


def test_without_the_lock_it_raises_lock_not_held_and_runs_no_command(monkeypatch):
    monkeypatch.delenv("DSY_CLUSTER_LOCK_HELD")
    kubectl = Kubectl(listing(POD))
    cluster = KubeCluster("dsy", kubectl)
    for call in (
        lambda: cluster.delete_pod("app=simulate", 0),
        lambda: cluster.rollout_restart("dsy-workers/simulate"),
        lambda: cluster.scale("dsy-workers/simulate", 0),
    ):
        with pytest.raises(LockNotHeld):
            call()
    assert kubectl.commands == []


def test_a_cluster_with_no_owner_record_is_refused_and_runs_no_command(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_STATE_DIR", str(tmp_path / "empty"))
    kubectl = Kubectl(listing(POD))
    with pytest.raises(ForeignCluster):
        KubeCluster("dsy", kubectl).scale("dsy-workers/simulate", 0)
    assert kubectl.commands == []
