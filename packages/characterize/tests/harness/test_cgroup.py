"""Reading `memory.events` of a container's cgroup.

Intent: the harness and the runner read the `max` counter because no metric carries it (spec
section 1.2, issue H.2). The T2 line reads it from a real cluster node through its reader pod.
The harness reads a local container's counters from the host, because a process `docker exec`
starts in a cgroup held at its limit can be killed before it prints (exit 137, no output), which
failed a CI run of the starved Temporal test; a read that still fails names its exit code and
output.
"""

import secrets
import subprocess

import pytest
from dsy_characterize.harness import cgroup, nodereader
from dsy_characterize.harness.cgroup import (
    CgroupError,
    container_dir,
    exec_in,
    node_event_files,
    parse_events,
    read_container,
    read_events,
)
from dsy_itest import image_ref

# The file as `docker exec ... cat /sys/fs/cgroup/memory.events` printed it for the Temporal
# container of a recorded run.
RECORDED = "low 0\nhigh 0\nmax 0\noom 0\noom_kill 0\noom_group_kill 0\n"


def test_parses_a_recorded_file_into_integers():
    assert parse_events(RECORDED) == {
        "low": 0,
        "high": 0,
        "max": 0,
        "oom": 0,
        "oom_kill": 0,
        "oom_group_kill": 0,
    }


@pytest.mark.parametrize("text", ["", "max\n", "max x\n", "low 0\nhigh 0\n"])
def test_refuses_text_with_no_max_counter(text):
    with pytest.raises(CgroupError):
        parse_events(text)


LIMIT_MIB = 64


@pytest.fixture
def container():
    name = f"dsy-cgroup-test-{secrets.token_hex(3)}"
    subprocess.run(
        ["docker", "run", "-d", "--name", name, "--memory", f"{LIMIT_MIB}m",
         image_ref("postgres"), "sleep", "infinity"],
        capture_output=True, check=True,
    )  # fmt: skip
    try:
        yield name
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)


@pytest.mark.integration
def test_reads_the_counters_of_a_paused_container_from_the_host(container):
    # A paused container's cgroup is frozen, so a reader that runs inside it cannot answer.
    subprocess.run(["docker", "pause", container], capture_output=True, check=True)

    events, stat = read_container(container)

    assert (container_dir(container) / "memory.max").read_text() == f"{LIMIT_MIB * 2**20}\n"
    assert events["max"] >= 0
    assert stat["anon"] > 0


@pytest.mark.integration
def test_a_failed_exec_names_its_exit_code_and_output(container):
    # The shell prints 42 and dies by SIGKILL, as a process the OOM killer takes; neither value
    # appears in the command text, so the message can only have them from the result.
    with pytest.raises(CgroupError) as e:
        exec_in(container, "sh", "-c", "echo $((6 * 7)); kill -9 $$")

    assert "exit 137" in str(e.value)
    assert "'42'" in str(e.value)


POD_DIR = "/sys/fs/cgroup/kubelet.slice/kubelet-kubepods.slice/kubelet-kubepods-burstable.slice"
POD_FILE = f"{POD_DIR}/kubelet-kubepods-burstable-podabc.slice/memory.events"


def fake_reader(monkeypatch, answers):
    """A node with a reader pod whose `exec` answers by command, recording what ran where."""
    ran = []

    def exec_on(node, *command):
        ran.append((node, command))
        answer = answers[command[0]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(nodereader, "exec_on", exec_on)
    return ran


def test_event_files_of_a_node_are_listed_through_its_reader_not_docker(monkeypatch):
    ran = fake_reader(monkeypatch, {"find": f"{POD_FILE}\n{POD_DIR}/a/memory.events\n"})
    monkeypatch.setattr(
        cgroup.subprocess, "run", lambda *a, **k: pytest.fail("docker exec was used")
    )
    assert node_event_files("dsy-worker") == sorted([POD_FILE, f"{POD_DIR}/a/memory.events"])
    assert ran[0][0] == "dsy-worker"
    assert ran[0][1][:2] == ("find", cgroup.CGROUP_ROOT)


def test_a_pod_file_is_read_on_the_node_through_its_reader(monkeypatch):
    ran = fake_reader(monkeypatch, {"cat": RECORDED})
    assert read_events("dsy-worker", POD_FILE, on_node=True)["max"] == 0
    assert ran == [("dsy-worker", ("cat", POD_FILE))]


def test_a_node_without_a_reader_is_a_cgroup_error_that_names_the_node(monkeypatch):
    fake_reader(monkeypatch, {"cat": nodereader.NodeReaderError("no running node-reader pod")})
    with pytest.raises(CgroupError, match="dsy-worker.*no running node-reader pod"):
        read_events("dsy-worker", POD_FILE, on_node=True)


@pytest.mark.characterize
def test_reads_the_max_counter_of_a_pod_cgroup_on_a_cluster_node():
    nodes = nodereader.node_names()
    assert nodes, "no node answers in the cluster; start one with `just up`"
    files = {node: node_event_files(node) for node in nodes}
    node, paths = next((n, p) for n, p in files.items() if p)

    events = read_events(node, paths[0], on_node=True)

    print(f"{node}:{paths[0]} -> {events}")
    assert isinstance(events["max"], int)
    assert events["max"] >= 0
