"""Intent, from the soak's abort rules (spec 24, Q.1 and Q.2): a run whose slot count changed since
its start stops as an infrastructure abort; the monitor loop aborts as `infrastructure`, with its
evidence and never as a system failure, when host available memory falls below its floor, a volume
is over 90 percent, the clock jumps by an hour or the Docker daemon restarts or stops answering,
and a healthy series does not abort; a failed criterion in a run with an abort is `explained` and
the same failure with no abort and no preflight finding is a `defect`; the abort stops the load
and keeps the cluster up. The monitor also feeds the limit detector and C5 with each long-lived
component's OOM kills and `memory.events` `max` counter."""

import json
import socket
import threading
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from dsy_characterize.harness import preflight
from dsy_characterize.model import Host
from dsy_characterize.report.layout import RunFolder
from dsy_characterize.soak import abort, export, runner
from dsy_characterize.soak import timetable as tt
from dsy_characterize.soak.abort import HostReading, SoakAbort, check_slots, slot_drift
from dsy_characterize.soak.criteria.c01_c08 import c5
from dsy_faults.fake import FakeCluster


def test_no_change_is_no_drift():
    assert slot_drift({"simulate": 1, "compile": 2}, {"simulate": 1, "compile": 2}) == []


def test_a_changed_count_names_the_pool_and_both_counts():
    assert slot_drift({"simulate": 1, "compile": 2}, {"simulate": 2, "compile": 2}) == [
        "slots drifted: simulate had 1 at the start and 2 now"
    ]


def test_a_pool_that_vanished_or_appeared_is_drift():
    drift = slot_drift({"simulate": 1}, {"aggregate": 1})
    assert drift == [
        "slots drifted: aggregate had 0 at the start and 1 now",
        "slots drifted: simulate had 1 at the start and 0 now",
    ]


def test_check_slots_raises_with_the_drift_as_the_abort_evidence():
    with pytest.raises(SoakAbort) as stop:
        check_slots({"simulate": 1}, {"simulate": 0})
    assert stop.value.evidence == ["slots drifted: simulate had 1 at the start and 0 now"]
    check_slots({"simulate": 1}, {"simulate": 1})


# Four readings of `abort.HostReader` on the soak host, a WSL VM with 24 GiB and the rootless
# Docker daemon, 15 s apart with no cluster running.
RECORDED = [
    HostReading(50147.127473842, 1797029980.6918914, 17535.7109375, {}, "105353@1229367", True),
    HostReading(50162.132089974, 1797029995.696508, 16884.4140625, {}, "105353@1229367", True),
    HostReading(50177.133197397, 1797030010.697616, 16014.5078125, {}, "105353@1229367", True),
    HostReading(50192.134169012, 1797030025.6985872, 15967.80078125, {}, "105353@1229367", True),
]
RECORDED = [replace(r, volumes_pct={"nodes": 6, "stores": 6, "evidence": 6}) for r in RECORDED]


def monitored(folder, series, pods=(), counters=None):
    readings = iter(series)
    return abort.Monitor(
        folder,
        lambda: next(readings),
        read_pods=lambda: list(pods),
        read_events=lambda: (dict(counters or {}), []),
    )


def run_series(folder, series):
    """Every reasoned abort of the series, or [] when the monitor read it all."""
    monitor = monitored(folder, series)
    try:
        for _ in series:
            monitor()
    except SoakAbort as stop:
        return stop.evidence
    return []


def last_becomes(**change):
    return [*RECORDED[:-1], replace(RECORDED[-1], **change)]


@pytest.fixture
def folder(tmp_path):
    return RunFolder(tmp_path, "run-1").create()


def test_the_recorded_healthy_series_does_not_abort_and_every_reading_is_kept(folder):
    assert run_series(folder, RECORDED) == []
    kept = (folder.path / abort.HOST_LOG).read_text().splitlines()
    assert [json.loads(line)["available_mib"] for line in kept] == [
        17535.7109375,
        16884.4140625,
        16014.5078125,
        15967.80078125,
    ]


def test_host_memory_below_its_floor_aborts_with_the_reading_as_evidence(folder):
    assert run_series(folder, last_becomes(available_mib=300.0)) == [
        "host out of memory: 300 MiB available, under the floor of 512 MiB"
    ]


def test_memory_just_above_the_floor_does_not_abort(folder):
    assert run_series(folder, last_becomes(available_mib=513.0)) == []


def test_a_volume_at_91_percent_aborts_and_one_at_90_does_not(folder, tmp_path):
    full = last_becomes(volumes_pct={"nodes": 91, "stores": 6, "evidence": 6})
    assert run_series(folder, full) == ["volume nodes at 91 percent, over 90"]
    edge = RunFolder(tmp_path, "run-2").create()
    assert run_series(edge, last_becomes(volumes_pct={"nodes": 90})) == []


def test_a_clock_jump_of_an_hour_aborts(folder):
    jumped = last_becomes(wall_s=RECORDED[-1].wall_s + 3600)
    assert run_series(folder, jumped) == [
        "clock jump: the time of day moved +3600 s against the run's clock between two "
        "readings, so the host slept or its clock was set"
    ]


def test_a_clock_set_back_aborts_too(folder):
    assert run_series(folder, last_becomes(wall_s=RECORDED[-1].wall_s - 600))[0].startswith(
        "clock jump: the time of day moved -600 s"
    )


def test_a_restarted_docker_daemon_aborts(folder):
    assert run_series(folder, last_becomes(daemon="301877@5512040")) == [
        "Docker daemon restarted: process 105353@1229367 at the start, 301877@5512040 now"
    ]


def test_a_docker_daemon_that_does_not_answer_aborts(folder):
    assert run_series(folder, last_becomes(daemon_answers=False)) == [
        "Docker daemon not answering: no reply on its socket within 20 s"
    ]


def test_a_daemon_that_cannot_be_named_at_the_start_is_never_called_restarted(folder):
    unnamed = [replace(r, daemon=None) for r in RECORDED[:-1]]
    assert run_series(folder, [*unnamed, replace(RECORDED[-1], daemon="301877@5512040")]) == []


def test_an_unreadable_figure_is_not_an_abort(folder):
    assert run_series(folder, last_becomes(available_mib=None, volumes_pct={})) == []


# `cat /proc/<pid>/stat` of the rootless Docker daemon on the soak host.
DOCKERD_STAT = (
    "105353 (dockerd) S 105318 105310 105310 0 -1 4194560 234861 4033460 161 768 11367 13484 "
    "12439 22928 20 0 14 0 1229367 3939811328 41555 18446744073709551615 94872164503552 "
    "94872205691533 140720559825312 0 0 0 0 4096 2143416063 0 0 0 17 3 0 0 0 0 0\n"
)


def test_the_daemon_is_named_by_its_pid_and_start_time_read_beside_its_socket(tmp_path):
    run = tmp_path / "run"
    proc = tmp_path / "proc"
    (proc / "105353").mkdir(parents=True)
    (proc / "105353" / "stat").write_text(DOCKERD_STAT)
    run.mkdir()
    (run / "docker.pid").write_text("105353")
    daemon = abort.Daemon(run / "docker.sock")
    assert daemon.identity(proc) == "105353@1229367"
    (run / "docker.pid").write_text("999999")
    assert daemon.identity(proc) is None
    (run / "docker.pid").unlink()
    assert daemon.identity(proc) is None


class SocketServer:
    """A Unix socket that answers each connection with `reply`, or holds it open unanswered as a
    paused daemon does."""

    def __init__(self, path, reply):
        self.path, self.reply = path, reply
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(path))
        self.listener.listen()
        self.held = []
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while True:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            conn.recv(1024)
            if self.reply is None:
                self.held.append(conn)
            else:
                conn.sendall(self.reply)
                conn.close()

    def close(self):
        self.listener.close()
        for conn in self.held:
            conn.close()


@pytest.fixture
def docker_sock(tmp_path, monkeypatch):
    """A socket path inside tmp_path, relative so it stays under the Unix socket path limit of
    about 108 bytes however long the temporary directory is."""
    monkeypatch.chdir(tmp_path)
    return Path("docker.sock")


@pytest.mark.parametrize(
    ("reply", "answers"),
    [
        (b"HTTP/1.1 200 OK\r\nApi-Version: 1.51\r\nContent-Length: 2\r\n\r\nOK", True),
        (b"HTTP/1.1 500 Internal Server Error\r\n\r\n", False),
        (None, False),
    ],
)
def test_the_daemon_answers_only_with_a_200_to_its_ping(docker_sock, reply, answers):
    server = SocketServer(docker_sock, reply)
    try:
        assert abort.Daemon(docker_sock).answers(timeout_s=0.5) is answers
    finally:
        server.close()


def test_a_daemon_with_no_socket_does_not_answer(docker_sock):
    assert abort.Daemon(docker_sock).answers(timeout_s=0.5) is False


def test_the_host_reader_reads_memory_and_a_volume_as_df_does(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       24611036 kB\nMemAvailable:   20821892 kB\n")
    clocks = iter([10.0, 1000.0])
    reading = abort.HostReader(
        {"evidence": tmp_path, "gone": tmp_path / "nowhere"},
        None,
        meminfo=meminfo,
        mono=lambda: next(clocks),
        wall=lambda: next(clocks),
    )()
    assert reading.available_mib == 20821892 / 1024
    assert set(reading.volumes_pct) == {"evidence"}
    assert 0 <= reading.volumes_pct["evidence"] <= 100
    assert (reading.mono_s, reading.wall_s, reading.daemon, reading.daemon_answers) == (
        10.0,
        1000.0,
        None,
        True,
    )


# `grep -H '^max '` over the memory.events files the reader pod's `find` lists on a kind node: the
# node's pod slices, which hold no uid, a Guaranteed pod and its two containers, with the counts
# the S14 spike read for a pod held at its pod-level limit, and a Burstable pod.
LIMITED = "0b0d3c2e-5a8f-4d8e-9b1a-6f0c2d7e8a91"
BURSTABLE = "7d4e1f20-3c6b-4a59-8e72-1b9d0c5f3a64"
KUBEPODS = "/sys/fs/cgroup/kubelet.slice/kubelet-kubepods.slice"
LIMITED_SLICE = f"{KUBEPODS}/kubelet-kubepods-pod{LIMITED.replace('-', '_')}.slice"
BURSTABLE_SLICE = (
    f"{KUBEPODS}/kubelet-kubepods-burstable.slice/"
    f"kubelet-kubepods-burstable-pod{BURSTABLE.replace('-', '_')}.slice"
)
GREP = "\n".join(
    [
        f"{KUBEPODS}/memory.events:max 0",
        f"{KUBEPODS}/kubelet-kubepods-burstable.slice/memory.events:max 0",
        f"{LIMITED_SLICE}/memory.events:max 2347",
        f"{LIMITED_SLICE}/cri-containerd-396516c973d7507732e48af8d8147412b4d0e01d7bba6191200dac4cb6"
        "426fe0.scope/memory.events:max 0",
        f"{LIMITED_SLICE}/cri-containerd-9d0d32c250244c1253ab48827651ce18206aa1da00d2ac1669de529f5"
        "19e0536.scope/memory.events:max 0",
        f"{BURSTABLE_SLICE}/memory.events:max 0",
        f"{BURSTABLE_SLICE}/cri-containerd-5c1e.scope/memory.events:max 3",
    ]
)


def test_a_pods_counter_is_summed_over_its_pod_and_container_files_by_uid():
    assert abort.parse_events_max(GREP) == {LIMITED: 2347, BURSTABLE: 3}


def test_a_line_that_is_not_a_max_counter_is_refused():
    with pytest.raises(ValueError, match="not a grep -H max line"):
        abort.parse_events_max("permission denied")


def pod(name, namespace, uid, labels, last_state=None):
    """A `kubectl get pods -o json` item with the fields the monitor reads; `last_state` takes the
    shape of a recorded `lastState`."""
    status = {"name": name.rsplit("-", 2)[0], "restartCount": 1 if last_state else 0}
    if last_state:
        status["lastState"] = last_state
    return {
        "metadata": {"name": name, "namespace": namespace, "uid": uid, "labels": labels},
        "spec": {"nodeName": "dsy-worker"},
        "status": {"phase": "Running", "containerStatuses": [status]},
    }


def oom(finished_at):
    return {
        "terminated": {
            "exitCode": 137,
            "finishedAt": finished_at,
            "reason": "OOMKilled",
            "startedAt": "2026-12-11T22:00:05Z",
        }
    }


# The recorded series starts at 22:59:40 UTC on 2026-12-11.
DURING_RUN = "2026-12-11T23:00:10Z"
BEFORE_RUN = "2026-12-11T22:10:00Z"
ADMISSION = pod(
    "admission-f8699c76f-vvcmq",
    "dsy-control",
    LIMITED,
    {"app.kubernetes.io/name": "admission"},
    oom(DURING_RUN),
)
HISTORY = pod(
    "temporal-history-6d9c7b8f5-q2x7k",
    "dsy-infra",
    BURSTABLE,
    {"app.kubernetes.io/name": "temporal", "app.kubernetes.io/component": "history"},
    oom(BEFORE_RUN),
)
READER = pod("node-reader-8kq2d", "dsy-node-reader", "3e9a", {"app": "node-reader"})
KUBE = pod("kube-proxy-k2mdr", "kube-system", "5b7c", {"k8s-app": "kube-proxy"})


def test_the_monitor_samples_each_component_and_counts_only_a_kill_during_the_run(folder):
    monitor = monitored(
        folder, RECORDED, [ADMISSION, HISTORY, READER, KUBE], {LIMITED: 2347, BURSTABLE: 3}
    )
    samples = monitor()
    assert sorted(samples) == ["admission", "temporal-history"]
    assert (samples["admission"].memory_max, samples["admission"].oom_killed) == (2347, True)
    assert (samples["temporal-history"].memory_max, samples["temporal-history"].oom_killed) == (
        3,
        False,
    )
    assert samples["admission"].t == 0.0
    assert monitor()["admission"].t == RECORDED[1].mono_s - RECORDED[0].mono_s


def test_a_replaced_pod_keeps_its_count_so_a_rise_is_not_hidden(folder):
    counters = [{LIMITED: 2}, {LIMITED: 5}, {"aa11": 0}]
    replaced = pod(
        "admission-f8699c76f-zz9", "dsy-control", "aa11", ADMISSION["metadata"]["labels"]
    )
    pods = [[ADMISSION], [ADMISSION], [replaced]]
    readings = iter(RECORDED)
    step = iter(range(3))
    current = {}

    def read_pods():
        current["i"] = next(step)
        return pods[current["i"]]

    monitor = abort.Monitor(
        folder,
        lambda: next(readings),
        read_pods=read_pods,
        read_events=lambda: (counters[current["i"]], []),
    )
    assert [monitor()["admission"].memory_max for _ in range(3)] == [2, 5, 5]


def test_the_kept_readings_give_c5_its_memory_events_series_and_fail_it_on_a_rise(folder, recorded):
    counters = iter([{BURSTABLE: 0}, {BURSTABLE: 0}, {BURSTABLE: 4}])
    readings = iter(RECORDED)
    monitor = abort.Monitor(
        folder,
        lambda: next(readings),
        read_pods=lambda: [HISTORY],
        read_events=lambda: (next(counters), ["memory.events: dsy-worker4: no running reader"]),
    )
    for _ in range(3):
        monitor()
    seen = abort.component_evidence(folder.path)
    assert seen == {
        "temporal-history": {
            "memory_events_max": [
                [1797029980.6918914, 0],
                [1797029995.696508, 0],
                [1797030010.697616, 4],
            ],
            "oom_killed": False,
        }
    }
    evidence = recorded("c05_pass")
    flat = evidence["components"]["temporal"]
    evidence["components"]["temporal"] = flat | seen["temporal-history"]
    outcome = c5(evidence)
    assert outcome.verdict == "fail"
    assert "memory.events max rises temporal" in outcome.detail
    errors = [
        json.loads(line)["errors"]
        for line in (folder.path / abort.COMPONENTS_LOG).read_text().splitlines()
    ]
    assert errors[0] == ["memory.events: dsy-worker4: no running reader"]


def test_a_failed_pod_listing_is_kept_as_an_error_and_samples_nothing(folder):
    def fail():
        raise OSError("kubectl get pods: connection refused")

    monitor = abort.Monitor(
        folder, lambda: RECORDED[0], read_pods=fail, read_events=lambda: ({}, [])
    )
    assert monitor() == {}
    line = json.loads((folder.path / abort.COMPONENTS_LOG).read_text())
    assert line["errors"] == ["pods: kubectl get pods: connection refused"]


def test_no_kept_readings_is_no_component_evidence(tmp_path):
    assert abort.component_evidence(tmp_path) == {}


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class Source:
    def __init__(self, evidence):
        self.evidence = evidence

    def collect(self, record=None):
        return export.Collection(self.evidence)


class Load:
    def __init__(self, name, clock, log):
        self.name, self.clock, self.log = name, clock, log
        log.append(("start", name, clock.t))

    def stop(self):
        self.log.append(("stop", self.name, self.clock.t))

    def failed(self):
        return None


HOST = Host(cpu_model="test cpu", cores=8, ram_mib=24034, kernel="6.6", wsl=True)
COMPRESSED = runner.Mode("compressed", 3600, True)
OUT_OF_MEMORY_AT_S = 1200


class Soak:
    """A compressed hour on `FakeCluster` whose host reads as the first recorded reading, until it
    runs out of memory at `OUT_OF_MEMORY_AT_S` when `host_fails`, with C1 failing."""

    def __init__(self, tmp_path, recorded, host_fails, pods=()):
        clock, self.loads, self.fired = Clock(), [], []
        self.cluster = FakeCluster(
            {"simulate-worker": ("dsy-workers", 1, {"app.kubernetes.io/name": "simulate-worker"})}
        )

        def read_host():
            low = host_fails and clock.t >= OUT_OF_MEMORY_AT_S
            return replace(
                RECORDED[0],
                mono_s=clock.t,
                wall_s=RECORDED[0].wall_s + clock.t,
                available_mib=300.0 if low else RECORDED[0].available_mib,
            )

        def inject(cluster, entry, seed):
            self.fired.append((entry.id, clock.t))

        self.folder = RunFolder(tmp_path, "soak-1").create()
        ports = runner.Ports(
            cluster=self.cluster,
            injectors={i: inject for i in tt.DISRUPTIONS},
            preflight=lambda: preflight.Result(HOST, "warm", []),
            read_slots=lambda: {"simulate": 1},
            start_load=lambda name, fault_in_s: Load(name, clock, self.loads),
            monitor=abort.Monitor(
                self.folder, read_host, read_pods=lambda: list(pods), read_events=lambda: ({}, [])
            ),
            source=Source(recorded.passing() | {"C1": recorded("c01_fail")}),
            now=clock.now,
            sleep=clock.sleep,
        )
        self.outcome = runner.run_soak(
            COMPRESSED, ports, self.folder, 5, "a" * 40, date(2026, 12, 11)
        )
        self.result = self.folder.path / "soak-result.json"
        self.document = json.loads(self.result.read_text())


def test_a_host_out_of_memory_aborts_the_run_stops_the_load_and_keeps_the_cluster_up(
    tmp_path, recorded, check_baseline
):
    run = Soak(tmp_path, recorded, host_fails=True)
    assert run.outcome.exit_code == runner.ABORTED
    assert run.document["abort"] == {
        "cause": "infrastructure",
        "evidence": ["host out of memory: 300 MiB available, under the floor of 512 MiB"],
    }
    started = sorted(name for kind, name, _ in run.loads if kind == "start")
    stopped = {(name, t) for kind, name, t in run.loads if kind == "stop"}
    assert sorted(name for name, _ in stopped) == started
    (aborted_at,) = {t for _, t in stopped}
    assert OUT_OF_MEMORY_AT_S <= aborted_at < OUT_OF_MEMORY_AT_S + runner.TICK_S
    assert all(t < aborted_at for _, t in run.fired)
    calls = [(c.method, *c.args) for c in run.cluster.calls]
    abort_mark = next(i for i, c in enumerate(calls) if c[1].startswith("soak compressed: abort"))
    assert calls[abort_mark:] == [
        (
            "annotate",
            "soak compressed: abort, host out of memory: 300 MiB available, under the "
            "floor of 512 MiB",
        ),
        ("annotate", "soak compressed: end"),
    ]
    done = check_baseline(run.result, "soak")
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(("host_fails", "triage"), [(True, "explained"), (False, "defect")])
def test_a_failed_criterion_is_explained_by_an_abort_and_a_defect_without_one(
    tmp_path, recorded, host_fails, triage
):
    run = Soak(tmp_path, recorded, host_fails)
    assert run.document["criteria"]["C1"]["verdict"] == "fail"
    assert run.document["criteria"]["C1"]["triage"] == triage


def test_an_oom_kill_seen_live_is_marked_once_on_the_dashboards(tmp_path, recorded):
    run = Soak(tmp_path, recorded, host_fails=False, pods=[ADMISSION])
    assert run.cluster.annotations.count("limit: admission oom_killed") == 1
