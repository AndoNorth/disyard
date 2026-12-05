"""DockerCluster stops and starts only labelled containers of a cluster this host started, and only
under the cluster lock. The runner is recorded, so no docker is needed."""

import subprocess

import pytest
from dsy_faults import LockNotHeld, NotFound
from dsy_faults.docker import DockerCluster, ForeignCluster


class Docker:
    def __init__(self, labels: dict[str, str]):
        self.labels = labels
        self.commands: list[list[str]] = []

    def __call__(self, argv: list[str]) -> subprocess.CompletedProcess:
        self.commands.append(argv)
        if argv[1] == "inspect":
            label = self.labels.get(argv[-1])
            if label is None:
                return subprocess.CompletedProcess(argv, 1, "", "No such object")
            return subprocess.CompletedProcess(argv, 0, label + "\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")


@pytest.fixture
def owned(tmp_path, monkeypatch):
    (tmp_path / "cluster.owner").write_text("ci\n")
    monkeypatch.setenv("DSY_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("DSY_CLUSTER_LOCK_HELD", "1")


def test_a_node_of_the_cluster_is_stopped_then_started(owned):
    docker = Docker({"dsy-simulate": "dsy"})
    cluster = DockerCluster("dsy", docker)
    cluster.node_stop("dsy-simulate")
    cluster.node_start("dsy-simulate")
    assert [c[:3] for c in docker.commands if c[1] != "inspect"] == [
        ["docker", "stop", "dsy-simulate"],
        ["docker", "start", "dsy-simulate"],
    ]


def test_a_container_without_the_cluster_label_is_refused_and_not_stopped(owned):
    docker = Docker({"tarot_postgres": ""})
    with pytest.raises(ForeignCluster):
        DockerCluster("dsy", docker).node_stop("tarot_postgres")
    assert all(c[1] == "inspect" for c in docker.commands)


def test_a_container_of_another_cluster_is_refused(owned):
    docker = Docker({"other-worker": "other"})
    with pytest.raises(ForeignCluster):
        DockerCluster("dsy", docker).node_start("other-worker")
    assert all(c[1] == "inspect" for c in docker.commands)


def test_a_container_that_does_not_exist_raises_not_found(owned):
    with pytest.raises(NotFound):
        DockerCluster("dsy", Docker({})).node_stop("nowhere")


def test_without_the_lock_it_raises_lock_not_held_and_runs_no_command(owned, monkeypatch):
    monkeypatch.delenv("DSY_CLUSTER_LOCK_HELD")
    docker = Docker({"dsy-simulate": "dsy"})
    with pytest.raises(LockNotHeld):
        DockerCluster("dsy", docker).node_stop("dsy-simulate")
    assert docker.commands == []


def test_a_cluster_with_no_owner_record_is_refused_and_runs_no_command(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("DSY_CLUSTER_LOCK_HELD", "1")
    docker = Docker({"dsy-simulate": "dsy"})
    with pytest.raises(ForeignCluster):
        DockerCluster("dsy", docker).node_stop("dsy-simulate")
    assert docker.commands == []


def _running(container: str) -> bool:
    done = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.Running}}", container],
        capture_output=True,
        text=True,
    )
    return done.stdout.strip() == "true"


@pytest.mark.failure
def test_a_stopped_node_container_starts_again_and_its_pods_are_ready():
    from dsy_faults import Observation, State
    from dsy_faults.kube import KubeCluster

    node = "dsy-worker4"
    kube = KubeCluster("dsy")

    def daemon_ready() -> Observation:
        pods = [p for p in kube.pods("app=kindnet") if p.node == node]
        ready = [p for p in pods if p.phase == "Running"]
        return Observation(bool(pods) and len(ready) == len(pods), f"{len(ready)} of {len(pods)}")

    kube.node_stop(node)
    assert not _running(node)
    kube.node_start(node)
    assert _running(node)
    kube.wait_for(State("the node's daemon pod is running", daemon_ready), 180)


@pytest.mark.failure
def test_the_real_docker_refuses_a_container_without_the_cluster_label():
    cluster = DockerCluster("dsy")
    with pytest.raises(ForeignCluster):
        cluster.node_stop("dsy-registry")
    assert _running("dsy-registry")


@pytest.mark.failure
def test_the_mirror_container_stops_and_starts_again():
    cluster = DockerCluster("dsy")
    cluster.mirror_stop("dsy-registry")
    assert not _running("dsy-registry")
    cluster.mirror_start("dsy-registry")
    assert _running("dsy-registry")
