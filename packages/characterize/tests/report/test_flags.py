"""The environment flags: each is set by a recorded reading and left unset by another.

Intent (issue R.2): `memory_pressure`, `shared_daemon`, `cpu_throttled`, `cpu_oversubscribed` and
`slots_drifted` are set from the host and the cluster, and `cpu_oversubscribed` is set for `soak`
from `deploy/presets/soak.yaml` read at run time and not typed.
"""

import json
from pathlib import Path

import pytest
from dsy_characterize.report import flags
from dsy_characterize.report.flags import Observer
from dsy_characterize.report.layout import RunFolder

ROOT = Path(__file__).resolve().parents[4]
HOST_CORES = 8

# The meminfo of the 19.5 GiB desktop with a soak cluster up, and with the cluster starving it.
MEMINFO_QUIET = (
    "MemTotal:       20447232 kB\nMemFree:          812344 kB\nMemAvailable:    2411520 kB\n"
)
MEMINFO_STARVED = (
    "MemTotal:       20447232 kB\nMemFree:           61244 kB\nMemAvailable:     524288 kB\n"
)
CPU_STAT_QUIET = "usage_usec 91823746\nnr_periods 5120\nnr_throttled 0\nthrottled_usec 0\n"
CPU_STAT_THROTTLED = (
    "usage_usec 91823746\nnr_periods 5120\nnr_throttled 37\nthrottled_usec 1204113\n"
)


def test_memory_pressure_is_set_when_available_memory_falls_under_the_floor_in_the_run():
    quiet = [flags.parse_available_mib(MEMINFO_QUIET)]  # 2411520 kB / 1024 = 2355 MiB
    starved = [*quiet, flags.parse_available_mib(MEMINFO_STARVED)]  # 524288 kB / 1024 = 512 MiB
    assert not flags.memory_pressure(quiet)
    assert flags.memory_pressure(starved)
    assert not flags.memory_pressure([1024.0]) and flags.memory_pressure([1023.9])


def test_shared_daemon_is_set_by_a_container_the_cluster_did_not_start():
    cluster = ["dsy-control-plane", "dsy-worker", "dsy-worker2", "dsy-registry"]
    assert not flags.shared_daemon(cluster)
    # An orphan broker of an integration run, as the acceptance smoke epic found one.
    assert flags.foreign_containers([*cluster, "dsy-20261124T185046Z-0-833639-16"]) == [
        "dsy-20261124T185046Z-0-833639-16"
    ]
    assert flags.shared_daemon([*cluster, "postgres-scratch"])


def test_cpu_throttled_is_set_when_the_counter_rose_in_a_container_read_at_both_ends():
    before = {"dsy-worker": flags.parse_nr_throttled(CPU_STAT_QUIET)}
    after = {"dsy-worker": flags.parse_nr_throttled(CPU_STAT_THROTTLED)}
    assert flags.throttled_containers(before, after) == ["dsy-worker"]
    assert flags.cpu_throttled(before, after)
    assert not flags.cpu_throttled(before, before)
    # A container missing at one end is a missing reading and not a risen counter.
    assert not flags.cpu_throttled(before, {"dsy-worker2": 99})


def test_cpu_oversubscribed_follows_the_preset_file_read_at_run_time():
    # soak's nodes are 1 x 2, 1 x 6, 1 x 2, 2 x 2, 2 x 2 and 1 x 2 CPUs: 2 + 6 + 2 + 4 + 4 + 2 = 20.
    assert flags.preset_cpu_limits("soak") == 20
    assert flags.cpu_oversubscribed("soak", HOST_CORES)
    assert not flags.cpu_oversubscribed("soak", 20)


def test_cpu_oversubscribed_is_not_typed_for_soak(tmp_path):
    # The same preset name with other nodes gives the other answer, so the code reads the file.
    (tmp_path / "soak.yaml").write_text("nodes:\n  - {role: infra, count: 1, cpus: 4}\n")
    assert not flags.cpu_oversubscribed("soak", HOST_CORES, tmp_path)
    (tmp_path / "soak.yaml").write_text("nodes:\n  - {role: infra, count: 3, cpus: 4}\n")
    assert flags.cpu_oversubscribed("soak", HOST_CORES, tmp_path)


def test_ci_fits_the_host_and_is_not_oversubscribed():
    # ci's nodes add up to 1 + 3 + 0.5 + 1.5 + 0.5 + 1.5 = 8 CPUs on a host of 8.
    assert flags.preset_cpu_limits("ci") == 8
    assert not flags.cpu_oversubscribed("ci", HOST_CORES)


def test_slots_drifted_is_set_when_an_expected_count_differs_or_its_deployment_went():
    expected = {"dsy-workers/simulate": 1, "dsy-workers/compile": 1}
    assert not flags.slots_drifted(expected, {**expected, "dsy-infra/temporal": 1})
    assert flags.drifted_deployments(expected, {**expected, "dsy-workers/simulate": 2}) == [
        "dsy-workers/simulate"
    ]
    assert flags.slots_drifted(expected, {"dsy-workers/compile": 1})


def test_replicas_are_read_from_kubectl_json_with_the_default_of_one():
    answer = json.dumps(
        {
            "items": [
                {
                    "metadata": {"namespace": "dsy-workers", "name": "simulate"},
                    "spec": {"replicas": 2},
                },
                {"metadata": {"namespace": "dsy-workers", "name": "compile"}, "spec": {}},
            ]
        }
    )
    assert flags.parse_replicas(answer) == {"dsy-workers/simulate": 2, "dsy-workers/compile": 1}


@pytest.mark.parametrize("parse", [flags.parse_available_mib, flags.parse_nr_throttled])
def test_a_reading_without_its_counter_is_refused(parse):
    with pytest.raises(ValueError):
        parse("usage_usec 5\n")


class Host:
    """A host and cluster as readings, in the order the observer asks for them."""

    def __init__(self, memory, names, throttled, replicas):
        self.memory = iter(memory)
        self.names = names
        self.throttled = iter(throttled)
        self.replicas = iter(replicas)

    def available(self):
        return next(self.memory)

    def containers(self):
        return self.names

    def read_throttled(self):
        return next(self.throttled), []

    def read_replicas(self):
        return next(self.replicas)


def observe(tmp_path, host, preset="ci"):
    folder = RunFolder(tmp_path, "run-1").create()
    watch = Observer(
        folder, preset, HOST_CORES, interval_s=3600, available=host.available,
        containers=host.containers, throttled=host.read_throttled, replicas=host.read_replicas,
    )  # fmt: skip
    with watch:
        pass
    return watch, json.loads((folder.path / "environment.json").read_text())


CLUSTER = ["dsy-control-plane", "dsy-worker"]


def test_a_quiet_run_sets_no_flag_and_keeps_its_readings(tmp_path):
    host = Host(
        memory=[2355.0, 2300.0], names=CLUSTER,
        throttled=[{"dsy-worker": 0}, {"dsy-worker": 0}],
        replicas=[{"w/simulate": 1}, {"w/simulate": 1}],
    )  # fmt: skip
    watch, written = observe(tmp_path, host)
    assert watch.flags == [] and written["flags"] == []
    assert written["available_mib_min"] == 2300.0
    assert written["foreign_containers"] == [] and written["errors"] == []


def test_a_disturbed_run_sets_every_flag_it_earned_and_soak_sets_oversubscribed(tmp_path):
    host = Host(
        memory=[2355.0, 512.0], names=[*CLUSTER, "postgres-scratch"],
        throttled=[{"dsy-worker": 0}, {"dsy-worker": 37}],
        replicas=[{"w/simulate": 1}, {"w/simulate": 2}],
    )  # fmt: skip
    watch, written = observe(tmp_path, host, preset="soak")
    assert watch.flags == [
        "memory_pressure", "shared_daemon", "cpu_throttled", "cpu_oversubscribed", "slots_drifted",
    ]  # fmt: skip
    assert written["foreign_containers"] == ["postgres-scratch"]


def test_a_reading_that_fails_sets_no_flag_and_is_recorded_as_an_error(tmp_path):
    def broken():
        raise OSError("kubectl exec: pod not found")

    host = Host(memory=[2355.0, 2300.0], names=CLUSTER, throttled=[], replicas=[{}, {}])
    host.read_throttled = broken
    watch, written = observe(tmp_path, host)
    assert watch.flags == []
    assert any(e.startswith("throttled:") for e in written["errors"])


POD = "/sys/fs/cgroup/kubelet.slice/kubelet-kubepods.slice/kubepods-pod0a1b.slice"


def grep_lines(root, pod):
    """What `grep -H '^nr_throttled'` prints for a node's root file and one pod's file."""
    return f"{flags.CPU_STAT}:nr_throttled {root}\n{POD}/cpu.stat:nr_throttled {pod}\n"


def fake_node(monkeypatch, outputs, calls=None):
    """A cluster with a node-reader pod on each node, answering `sh -c ...` with text, or an
    error to raise. A node in `outputs` with no pod is one whose reader is not running."""
    pods = {node: f"reader-{node}" for node, out in outputs.items() if out is not None}

    def run(pod, *command):
        if calls is not None:
            calls.append((pod, command[:2]))
        out = outputs[pod.removeprefix("reader-")]
        if isinstance(out, Exception):
            raise out
        return out

    monkeypatch.setattr(flags.nodereader, "node_names", lambda: sorted(outputs))
    monkeypatch.setattr(flags.nodereader, "reader_pods", lambda: pods)
    monkeypatch.setattr(flags.nodereader, "exec_in_pod", run)


def test_a_pod_throttled_at_its_limit_sets_the_flag_while_its_node_has_cpu_to_spare(monkeypatch):
    # Temporal held at 1 CPU on a 6 CPU node: the pod's file counts throttling, the node's does not.
    fake_node(monkeypatch, {"dsy-worker": grep_lines(0, 0)})
    before, errors = flags.read_throttled()
    fake_node(monkeypatch, {"dsy-worker": grep_lines(0, 37)})
    after, _ = flags.read_throttled()
    assert errors == []
    assert set(before) == {f"dsy-worker:{flags.CPU_STAT}", f"dsy-worker:{POD}/cpu.stat"}
    assert flags.throttled_containers(before, after) == [f"dsy-worker:{POD}/cpu.stat"]


def test_one_unreadable_node_leaves_a_gap_and_not_an_empty_reading(monkeypatch):
    fake_node(
        monkeypatch,
        {"dsy-worker": grep_lines(37, 0), "dsy-worker2": OSError("pod not found")},
    )
    counts, errors = flags.read_throttled()
    assert counts == {f"dsy-worker:{flags.CPU_STAT}": 37, f"dsy-worker:{POD}/cpu.stat": 0}
    assert len(errors) == 1 and "pod not found" in errors[0]


def test_a_node_is_read_with_one_exec_into_its_own_reader(monkeypatch):
    calls = []
    fake_node(
        monkeypatch,
        {"dsy-control-plane": grep_lines(0, 0), "dsy-worker": grep_lines(0, 0)},
        calls,
    )
    flags.read_throttled()
    assert calls == [
        ("reader-dsy-control-plane", ("sh", "-c")),
        ("reader-dsy-worker", ("sh", "-c")),
    ]


def test_a_node_with_no_running_reader_leaves_a_gap(monkeypatch):
    fake_node(monkeypatch, {"dsy-worker": grep_lines(0, 0), "dsy-worker2": None})
    counts, errors = flags.read_throttled()
    assert set(counts) == {f"dsy-worker:{flags.CPU_STAT}", f"dsy-worker:{POD}/cpu.stat"}
    assert errors == ["throttled: dsy-worker2: no running node-reader pod"]


def test_an_unreachable_cluster_is_one_error_and_no_counts(monkeypatch):
    def refuse():
        raise OSError("kubectl: connection refused")

    monkeypatch.setattr(flags.nodereader, "node_names", refuse)
    assert flags.read_throttled() == ({}, ["throttled: kubectl: connection refused"])


def test_a_line_that_is_not_a_throttle_counter_is_refused():
    with pytest.raises(ValueError):
        flags.parse_throttled_lines("grep: /sys/fs/cgroup/x/cpu.stat: Permission denied\n")


def test_a_point_that_scales_on_purpose_states_the_counts_it_expects(tmp_path):
    # The sweep scales simulate to 2 and leaves it there: not drift, because it said so.
    host = Host(
        memory=[2355.0, 2300.0], names=CLUSTER,
        throttled=[{}, {}], replicas=[{"w/simulate": 1}, {"w/simulate": 2}],
    )  # fmt: skip
    folder = RunFolder(tmp_path, "run-1").create()
    (folder.path / flags.EXPECTED_REPLICAS).write_text('{"w/simulate": 2}')
    watch = Observer(
        folder, "ci", HOST_CORES, interval_s=3600, available=host.available,
        containers=host.containers, throttled=host.read_throttled, replicas=host.read_replicas,
    )  # fmt: skip
    with watch:
        pass
    assert "slots_drifted" not in watch.flags


def test_a_pool_left_at_another_count_than_the_point_stated_is_drift(tmp_path):
    host = Host(
        memory=[2355.0, 2300.0], names=CLUSTER,
        throttled=[{}, {}], replicas=[{"w/simulate": 2}, {"w/simulate": 2}],
    )  # fmt: skip
    folder = RunFolder(tmp_path, "run-1").create()
    (folder.path / flags.EXPECTED_REPLICAS).write_text('{"w/simulate": 1}')
    watch = Observer(
        folder, "ci", HOST_CORES, interval_s=3600, available=host.available,
        containers=host.containers, throttled=host.read_throttled, replicas=host.read_replicas,
    )  # fmt: skip
    with watch:
        pass
    assert watch.flags == ["slots_drifted"]


def test_a_node_whose_cgroup_files_cannot_be_read_is_an_error_and_not_a_quiet_node(monkeypatch):
    # The script ends in `true`, so a node that prints nothing still exits 0.
    fake_node(monkeypatch, {"dsy-worker": "", "dsy-worker2": grep_lines(0, 0)})
    counts, errors = flags.read_throttled()
    assert set(counts) == {f"dsy-worker2:{flags.CPU_STAT}", f"dsy-worker2:{POD}/cpu.stat"}
    assert len(errors) == 1 and errors[0].startswith("throttled: dsy-worker: no ")


def test_a_pod_that_vanishes_between_find_and_grep_is_not_an_error(monkeypatch):
    root_only = f"{flags.CPU_STAT}:nr_throttled 0\n"
    fake_node(monkeypatch, {"dsy-worker": root_only})
    assert flags.read_throttled() == ({f"dsy-worker:{flags.CPU_STAT}": 0}, [])
