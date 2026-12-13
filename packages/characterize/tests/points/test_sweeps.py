"""Issue #1045 (P.1): the throughput point scales simulate to 2 first and shows the pods Ready
before any load, records the slot counts, and puts the pool back at one slot; the latency point
runs half of the capacity its saturation step measured."""

import json
from types import SimpleNamespace

import pytest
from dsy_characterize.points import live as live_module
from dsy_characterize.points.live import SIMULATE, PodState
from dsy_characterize.points.sweeps import (
    fit_line,
    measure_latency,
    measure_throughput,
    range_series,
    sweep_latency,
    sweep_throughput,
)
from fakes import Cluster, fetch


def ctx(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    return SimpleNamespace(data_dir=folder, preset="soak", repeats=1)


def test_throughput_shows_two_ready_pods_first_and_leaves_one_slot(tmp_path):
    cluster, shown = Cluster(), []
    raw = sweep_throughput(
        ctx(tmp_path, "throughput-s-1"), cluster.live(), fetch, announce=shown.append
    )
    assert cluster.events[0] == "scale 2"
    assert shown[0].startswith("simulate scaled to 2: 2 Ready on dsy-worker3, dsy-worker4, fits")
    assert cluster.events[-1] == "scale 1" and cluster.slots == 1
    assert {s["slots"] for s in raw["steps"]} == {1, 2}
    saved = json.loads((tmp_path / "throughput-s-1/slot_fit.json").read_text())
    assert [f["requested"] for f in saved] == [2, 1]


def test_each_level_is_warmed_after_a_scale_and_the_burst_is_not_a_measured_step(tmp_path):
    # A pod's first task compiles the component and ran out of memory on a freshly scaled pod.
    cluster = Cluster()
    raw = sweep_throughput(ctx(tmp_path, "throughput-s-1"), cluster.live(), fetch, announce=print)
    events = cluster.events
    first = events.index("step thr-s-1-s1-l0-warm1") if "step thr-s-1-s1-l0-warm1" in events else -1
    assert first > 0 and events[first + 1].endswith("s1_l0_r0_25")
    assert any(e.endswith("-s1-l1-warm1") for e in events)
    assert any(e.endswith("-s2-l1-warm1") for e in events)
    assert not any("warm" in s["key"] for s in raw["steps"])


def test_throughput_loads_two_slots_before_one_and_measures_each(tmp_path):
    cluster = Cluster()
    raw = sweep_throughput(
        ctx(tmp_path, "throughput-s-1"), cluster.live(), fetch, announce=lambda s: None
    )
    order = [s["slots"] for s in raw["steps"]]
    assert order == sorted(order, reverse=True)
    assert raw["not_run"] == []
    by_name = {m.name: m for m in measure_throughput(raw)}
    assert by_name["s2_l0_saturation_jobs_per_s"].p50 == pytest.approx(1.8, rel=0.1)
    assert by_name["s1_l0_saturation_jobs_per_s"].p50 == pytest.approx(0.9, rel=0.1)


def test_every_step_samples_the_aggregate_pod_and_the_whole_cluster():
    names = {s.name for s in range_series("k")}
    assert {
        "k_aggregate_cpu_cores",
        "k_aggregate_memory_mib",
        "k_cluster_pods_cpu_cores",
        "k_cluster_pods_memory_mib",
        "k_cluster_nodes_cpu_cores",
        "k_cluster_nodes_memory_mib",
    } <= names


def test_throughput_measures_the_saturation_of_the_measured_slot_count(tmp_path):
    cluster = Cluster()
    raw = sweep_throughput(
        ctx(tmp_path, "throughput-s-1"), cluster.live(), fetch, announce=lambda s: None
    )
    by_name = {m.name: m for m in measure_throughput(raw)}
    assert by_name["s1_l0_saturation_jobs_per_s"].p50 == pytest.approx(0.9, rel=0.1)
    assert by_name["s1_l0_saturation_seconds_per_job"].p50 == pytest.approx(1 / 0.9, rel=0.1)


def test_a_second_pod_that_does_not_fit_is_recorded_and_not_measured(tmp_path):
    cluster, shown = Cluster(fit=1), []
    raw = sweep_throughput(
        ctx(tmp_path, "throughput-s-1"), cluster.live(), fetch, announce=shown.append
    )
    assert "does not fit" in shown[0] and "Insufficient memory" in shown[0]
    assert [n["slots"] for n in raw["not_run"]] == [2]
    assert {s["slots"] for s in raw["steps"]} == {1}


def test_fit_line_names_the_pending_reason():
    pods = [
        PodState("a", "n1", "Running", True),
        PodState("b", None, "Pending", False, "Insufficient memory"),
    ]
    fit = {
        "requested": 2,
        "ready": 1,
        "pods": [p.__dict__ for p in pods],
        "deployment": {"requests": {"memory": "384Mi"}, "affinity": None, "node_selector": {}},
    }
    assert fit_line(fit).endswith("pending: Insufficient memory")


def test_latency_runs_half_of_the_measured_capacity(tmp_path):
    cluster = Cluster()
    raw = sweep_latency(ctx(tmp_path, "latency-s-1"), cluster.live(), fetch)
    assert [s["load"] for s in raw["steps"]] == ["idle", "saturation", "half"]
    half = raw["steps"][2]
    assert half["rate_per_s"] == pytest.approx(raw["capacity_jobs_per_s"] / 2)
    assert raw["capacity_jobs_per_s"] == pytest.approx(0.9, rel=0.1)


def test_latency_measures_the_end_to_end_time_per_load(tmp_path):
    cluster = Cluster()
    raw = sweep_latency(ctx(tmp_path, "latency-s-1"), cluster.live(), fetch)
    names = [m.name for m in measure_latency(raw)]
    assert {"idle_job_end_to_end_s", "saturation_job_end_to_end_s", "half_job_end_to_end_s"} <= set(
        names
    )
    assert names[0] == "idle_job_end_to_end_s"


def test_the_real_cluster_reader_parses_a_pod_list(monkeypatch):
    item = {
        "metadata": {"name": "simulate-worker-abc"},
        "spec": {"nodeName": "dsy-worker3"},
        "status": {"phase": "Running", "conditions": [{"type": "Ready", "status": "True"}]},
    }
    pending = {
        "metadata": {"name": "simulate-worker-def"},
        "spec": {},
        "status": {
            "phase": "Pending",
            "conditions": [
                {"type": "PodScheduled", "status": "False", "message": "Insufficient memory"}
            ],
        },
    }
    monkeypatch.setattr(live_module, "_kubectl", lambda *a: {"items": [item, pending]})
    assert live_module.read_pods(SIMULATE) == [
        PodState("simulate-worker-abc", "dsy-worker3", "Running", True),
        PodState("simulate-worker-def", None, "Pending", False, "Insufficient memory"),
    ]


def test_a_warm_up_that_fails_is_repeated_until_a_burst_is_clean(tmp_path):
    # Observed on soak: a cold pod's compile ran out of memory, so the first bursts had failed jobs.
    from dsy_characterize.points.live import StepFailed

    cluster = Cluster()
    live = cluster.live()
    plain, failures = live.run_step, [2]

    def flaky(scenario, run_id):
        if run_id.endswith("-s1-l0-warm1") or run_id.endswith("-s1-l0-warm2"):
            failures[0] -= 1
            raise StepFailed("dsy-load reconcile exited 1")
        return plain(scenario, run_id)

    live.run_step = flaky
    sweep_throughput(ctx(tmp_path, "throughput-s-1"), live, fetch, announce=print)
    assert failures == [0]
    assert len(live.notes) == 2 and live.notes[0].startswith("warm-up")
    assert any(e.endswith("-s1-l0-warm3") for e in cluster.events)
