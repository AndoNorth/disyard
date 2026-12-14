"""Issue #1048 (P.4): the footprint point reads each component's CPU and memory idle and under the
half-capacity load, reports the profiling cost as the difference of two runs of one load with the
agent on and off, and names the components at 80 percent of a limit."""

import json
from types import SimpleNamespace

import pytest
import yaml
from dsy_characterize.points.footprint import (
    ROOT,
    Component,
    Facts,
    allocation,
    candidates,
    component_of,
    half_capacity_from_reports,
    invariants,
    measure_footprint,
    sweep_footprint,
)
from dsy_characterize.points.live import StepFailed
from fakes import Cluster

# CPU cores and memory MiB each phase reads for a component: (idle, load with agent, load without).
USAGE = {
    "simulate-worker": {"cpu": (0.01, 0.20, 0.18), "memory": (300, 520, 500)},
    "appdb": {"cpu": (0.02, 0.10, 0.10), "memory": (200, 300, 300)},
}


def component(name, role, instrumented, cpu_limit, memory_limit):
    return Component(
        name, "dsy-x", "Deployment", role, instrumented,
        {"cpu": cpu_limit / 2, "memory": memory_limit / 2},
        {"cpu": cpu_limit, "memory": memory_limit},
    )  # fmt: skip


COMPONENTS = [
    component("simulate-worker", "simulate", True, 0.25, 640),
    component("appdb", "infra", False, 2.0, 832),
]


class World:
    """A cluster with two components whose usage follows the phase the point is in."""

    def __init__(self, fail_plain=False):
        self.cluster = Cluster()
        self.profiling = True
        self.loaded = False
        self.fail_plain = fail_plain
        self.toggles: list[bool] = []
        self.preset = yaml.safe_load((ROOT / "deploy/presets/soak.yaml").read_text())

    def run_step(self, scenario, run_id):
        if self.fail_plain and not self.profiling:
            raise StepFailed("the plain run failed")
        self.loaded = True
        return self.cluster.run_step(scenario, run_id)

    def set_profiling(self, components, on):
        self.toggles.append(on)
        self.profiling = on

    def fetch(self, expr, start, end, step):
        phase = 0 if not self.loaded else 1 if self.profiling else 2
        resource = "cpu" if "cpu_usage" in expr else "memory"
        total = (
            sum(
                USAGE[c.name][resource][phase]
                for c in COMPONENTS
                if f'"{c.pods}"' in expr or "total" in expr
            )
            if "|" not in expr
            else sum(USAGE[c.name][resource][phase] for c in COMPONENTS)
        )
        for c in COMPONENTS:
            if f'pod=~"{c.pods}"' in expr:
                total = USAGE[c.name][resource][phase]
        return [{"metric": {}, "values": [[start, str(total)], [end, str(total)]]}]

    def facts(self):
        return Facts(
            components=lambda: COMPONENTS,
            disk_mib=lambda: {"dsy-infra/data-appdb-0": 290.0 if not self.loaded else 310.0},
            set_profiling=self.set_profiling,
            preset_file=lambda preset: self.preset,
            half_capacity=lambda: 0.1,
        )

    def run(self, tmp_path):
        folder = tmp_path / "footprint-s-1"
        folder.mkdir()
        live = self.cluster.live()
        live.run_step = self.run_step
        ctx = SimpleNamespace(data_dir=folder, preset="soak", repeats=1)
        return sweep_footprint(ctx, live, self.fetch, self.facts())


def test_profiling_is_turned_off_for_the_second_load_and_back_on_at_the_end(tmp_path):
    world = World()
    raw = world.run(tmp_path)
    assert world.toggles == [False, True]
    assert list(raw["phases"]) == ["idle", "load", "load_plain"]
    assert raw["half_rate_per_s"] == 0.1 and raw["jobs"] == 60


def test_profiling_is_restored_when_the_plain_run_fails(tmp_path):
    world = World(fail_plain=True)
    with pytest.raises(StepFailed):
        world.run(tmp_path)
    assert world.toggles == [False, True] and world.profiling


def test_the_profiling_cost_is_the_load_with_the_agent_minus_the_load_without(tmp_path):
    raw = World().run(tmp_path)
    by = {m.name: m for m in measure_footprint(raw)}
    assert by["profiling_simulate_worker_cpu_cores_delta"].p50 == pytest.approx(0.02)
    assert by["profiling_simulate_worker_memory_mib_delta"].p50 == pytest.approx(20)
    assert not any("appdb" in name and name.startswith("profiling") for name in by)


def test_each_component_is_read_idle_and_loaded_and_its_limit_is_reported(tmp_path):
    raw = World().run(tmp_path)
    by = {m.name: m for m in measure_footprint(raw)}
    assert by["idle_simulate_worker_memory_mib"].p50 == 300
    assert by["load_simulate_worker_memory_mib"].max == 520
    assert by["simulate_worker_memory_limit_mib"].p50 == 640
    assert by["disk_data_appdb_0_idle_mib"].p50 == 290
    assert by["disk_data_appdb_0_load_mib"].p50 == 310


def test_a_component_at_eighty_percent_of_a_limit_is_a_candidate(tmp_path):
    raw = World().run(tmp_path)
    found = {(c["component"], c["resource"]) for c in candidates(raw)}
    # 520 MiB of 640 is 81 percent and 0.20 cores of 0.25 is 80 percent; appdb stays far below.
    assert found == {("simulate-worker", "memory"), ("simulate-worker", "cpu")}


def test_the_soak_preset_allocates_six_cpus_and_the_observability_memory():
    soak = yaml.safe_load((ROOT / "deploy/presets/soak.yaml").read_text())
    allotted = allocation(soak, obs=True)
    assert sum(a["cpu"] for a in allotted.values()) == 6.0
    assert sum(a["memory"] for a in allotted.values()) == soak["obs_memory_mib"]


def test_a_deployment_spec_gives_requests_limits_and_whether_the_agent_is_on():
    item = {
        "metadata": {"name": "dispatch", "namespace": "dsy-control"},
        "spec": {
            "template": {
                "spec": {
                    "containers": [
                        {
                            "env": [{"name": "DSY_PYROSCOPE_ADDRESS", "value": "http://p:4040"}],
                            "resources": {
                                "requests": {"cpu": "250m", "memory": "128Mi"},
                                "limits": {"cpu": "2", "memory": "1Gi"},
                            },
                        }
                    ]
                }
            }
        },
    }
    c = component_of(item, "Deployment")
    assert (c.role, c.instrumented) == ("control-plane", True)
    assert c.requests == {"cpu": 0.25, "memory": 128} and c.limits == {"cpu": 2, "memory": 1024}


def test_half_capacity_is_read_from_the_newest_latency_report(tmp_path):
    for day, capacity in (("2026-12-01", 0.5), ("2026-12-12", 0.2)):
        (tmp_path / f"{day}-soak-latency-abc.json").write_text(
            json.dumps(
                {"measurements": [{"name": "saturation_capacity_jobs_per_s", "p50": capacity}]}
            )
        )
    assert half_capacity_from_reports(tmp_path) == pytest.approx(0.1)
    with pytest.raises(StepFailed):
        half_capacity_from_reports(tmp_path / "none")


def test_a_lost_job_makes_the_invariants_fail(tmp_path):
    raw = World().run(tmp_path)
    assert invariants(raw).no_job_lost
    raw["phases"]["load"]["ledger"]["succeeded"] -= 1
    assert not invariants(raw).no_job_lost


def test_a_series_of_a_role_with_a_hyphen_is_measured_under_a_name_the_report_accepts():
    """Recorded from the first live run: the role control-plane made the report refuse the
    measurement name role_control-plane_cpu_cores."""
    from dsy_characterize.points.footprint import phase_measurements

    values = [[1000 + 15 * i, str(0.09 + 0.001 * i)] for i in range(5)]
    phase = {
        "window": [1000, 1060],
        "series": {
            "role_control-plane_cpu_cores": {
                "unit": "cores",
                "query": "sum(rate(container_cpu_usage_seconds_total[1m]))",
                "answer": [{"metric": {}, "values": values}],
            }
        },
    }
    measured = phase_measurements(phase)
    assert list(measured) == ["role_control_plane_cpu_cores"]
    assert measured["role_control_plane_cpu_cores"].max == pytest.approx(0.094)
