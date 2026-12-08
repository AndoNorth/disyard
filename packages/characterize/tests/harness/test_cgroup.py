"""Reading `memory.events` of a container's cgroup.

Intent: the harness and the runner read the `max` counter because no metric carries it (spec
section 1.2, issue H.2). The T2 line reads it from a real kind node.
"""

import subprocess

import pytest
from dsy_characterize.harness.cgroup import CgroupError, node_event_files, parse_events, read_events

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


def kind_nodes() -> list[str]:
    done = subprocess.run(
        ["docker", "ps", "--filter", "label=io.x-k8s.kind.cluster=dsy", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.split()


@pytest.mark.characterize
def test_reads_the_max_counter_of_a_pod_cgroup_on_a_kind_node():
    nodes = kind_nodes()
    assert nodes, "no kind node of cluster dsy is running; start one with `just up`"
    files = {node: node_event_files(node) for node in nodes}
    node, paths = next((n, p) for n, p in files.items() if p)

    events = read_events(node, paths[0])

    print(f"{node}:{paths[0]} -> {events}")
    assert isinstance(events["max"], int)
    assert events["max"] >= 0
