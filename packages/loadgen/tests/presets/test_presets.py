"""The six presets of the load tool: each validates under profile `ci`, and its schedule or policy
hash is recorded here so that a change to a preset is a visible edit of this file."""

from importlib.resources import files
from pathlib import Path

import pytest
from dsy_broker.tenancy import load as load_tenancy
from dsy_loadgen.arrival import apportion
from dsy_loadgen.cli import main
from dsy_loadgen.control import faulty_call, selected
from dsy_loadgen.models import ENTRIES_MAX, Scenario
from dsy_loadgen.scenario import VERIFY_MAX_JOBS, parse, read
from dsy_loadgen.shapes import check, template
from dsy_loadgen.validate import limits_profile

PRESETS = files("dsy_loadgen") / "presets"

# name: (the sha256 `plan` prints, verify)
EXPECTED = {
    "smoke": ("6bea1560b473739ac8f34ad63126a54fbcc763003596da15d8f2dcffdf70cc0b", 1.0),
    "short": ("bd2d7658511039f27a8cd93ffc0b20db9371e35cd3272711c33064123df9ade2", 0),
    "long": ("aa42fc74848e45deb11dfc9711c680a992a3d185a85087b629ac8a94354b1586", 0),
    "mixed": ("4e6aa58c846b9af616a48e8cdef045bd51b29b59ac06b789b52b4ec06e370eb3", 0),
    "max-load": ("d0080a6cb540e0f985339122abd22f8f3bd1becbd6c2762e46b66048efc723e9", 0),
    "burst-2k": ("3cf166f67f1a48046fbcde6d7c2be737d0c5e0e028bf885b4e579c581ed5056e", 0.01),
}


def path(name: str) -> str:
    return str(PRESETS / f"{name}.yaml")


def load(name: str) -> Scenario:
    scenario, _ = parse(read(PRESETS / f"{name}.yaml"))
    assert scenario is not None
    return scenario


@pytest.mark.parametrize("name", EXPECTED)
def test_a_preset_validates_under_ci(name, capsys):
    assert load(name).platform == "ci"
    assert main(["validate", path(name)]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("name", EXPECTED)
def test_a_preset_is_named_by_its_file(name):
    assert load(name).name == name


@pytest.mark.parametrize("name", EXPECTED)
def test_the_plan_hash_of_a_preset_is_the_recorded_one(name, capsys):
    assert main(["plan", path(name)]) == 0
    assert f"sha256 {EXPECTED[name][0]}" in capsys.readouterr().out.splitlines()


@pytest.mark.parametrize("name", EXPECTED)
def test_the_verify_of_a_preset_is_the_one_of_its_scale(name):
    scenario = load(name)
    assert scenario.verify == EXPECTED[name][1]
    if scenario.jobs > VERIFY_MAX_JOBS:
        assert scenario.verify == 0


def test_smoke_is_ten_level_0_jobs_in_one_call_with_a_digest_list():
    scenario = load("smoke")
    shape = scenario.shapes[0]
    assert (scenario.jobs, scenario.arrival.kind, shape.level, shape.aggregate) == (
        10,
        "burst",
        0,
        "digest_list",
    )


def test_burst_2k_is_one_call_of_2000_level_0_jobs_with_a_digest_list():
    scenario = load("burst-2k")
    shape = scenario.shapes[0]
    assert (scenario.jobs, scenario.arrival.kind, shape.level, shape.aggregate) == (
        2000,
        "burst",
        0,
        "digest_list",
    )
    assert scenario.jobs <= ENTRIES_MAX and shape.bundle.variants == 1


def test_short_is_level_1_work_of_about_ten_minutes_at_a_steady_rate():
    scenario = load("short")
    shape = scenario.shapes[0]
    assert (scenario.arrival.kind, shape.level, shape.nominal_duration_s) == ("steady", 1, 600)


def test_long_is_a_few_jobs_of_hours_that_checkpoint():
    scenario = load("long")
    shape = scenario.shapes[0]
    assert shape.checkpoint and shape.nominal_duration_s >= 3600
    assert scenario.jobs <= 5


def test_long_runs_paced_sim_with_a_checkpoint_instead_of_a_cpu_burn():
    shape = load("long").shapes[0]
    assert (shape.level, shape.workload, shape.checkpoint) == (1, "paced_sim", True)
    sim = template(shape)["tasks"]["c0-sim"]
    assert sim["checkpoint"] is True and sim["params"]["workload"] == "paced_sim"
    args = sim["params"]["args"]
    # 2 hours at pace 10 is 72,000 simulated seconds in 7,200 slices, a heartbeat in 360.
    assert args == {"sim_seconds": 72_000, "pace": 10, "duty_pct": 2, "heartbeat_every": 360}


def test_every_task_of_the_long_preset_passes_jobcheck_with_the_job_bump():
    report = check(load("long").shapes[0], limits_profile("ci"))
    assert report.document is not None and not report.issues


def test_mixed_runs_a_short_and_a_long_class_each_through_its_own_tenant():
    scenario = load("mixed")
    assert sorted(t.job_class for t in scenario.tenants) == ["long", "short"]
    assert len({t.name for t in scenario.tenants}) == 2
    assert len({t.shape for t in scenario.tenants}) == 2


def test_mixed_has_one_pause_one_resume_and_one_cancel_over_disjoint_job_numbers():
    scenario = load("mixed")
    actions = sorted(c.action for c in scenario.controls)
    assert actions == ["cancel", "pause", "resume"]
    chosen = [
        {n for n in range(scenario.jobs) if selected(c.selector, n)}
        for c in scenario.controls
        if c.selector
    ]
    assert len(chosen) == 2 and chosen[0] and chosen[1] and not chosen[0] & chosen[1]
    assert [c.at_s for c in scenario.controls if c.action == "pause"] < [
        c.at_s for c in scenario.controls if c.action == "resume"
    ]


def test_mixed_controls_only_reach_the_tenant_whose_calls_carry_no_fault():
    scenario = load("mixed")
    (faulty,) = [t.name for t in scenario.tenants if faulty_call(scenario, t.name)]
    weights = {t.name: t.weight for t in scenario.tenants}
    faulty_jobs = round(scenario.jobs * weights[faulty] / sum(weights.values()))
    reached = {
        n
        for c in scenario.controls
        if c.selector
        for n in range(scenario.jobs)
        if selected(c.selector, n)
    }
    assert min(reached) >= faulty_jobs
    assert [t.name for t in scenario.tenants].index(faulty) == 0


def test_mixed_sends_a_fraction_of_its_calls_on_the_faulty_bundle():
    scenario = load("mixed")
    shape = next(s for s in scenario.shapes if s.bundle.fault)
    assert 0 < shape.bundle.fault < 1 and shape.bundle.variants > 1


def test_max_load_holds_the_depth_above_the_global_cap_of_ci():
    scenario = load("max-load")
    assert scenario.arrival.kind == "hold-depth"
    assert scenario.arrival.k > load_tenancy("ci").caps.global_.value


# The `ci` simulate pool is one 250m pod that runs one task at a time: a level 0 task takes 0.87 s
# and a level 1 task takes 1.03 times its nominal duration, so the pool does 1 s of task per second.
LEVEL_0_TASK_S = 0.87
LEVEL_1_STRETCH = 31 / 30

# name: the most seconds of simulate work the preset may hold, which `max-load` leaves out because
# it keeps sending until it is stopped
DRAIN_MAX_S = {"smoke": 60, "burst-2k": 2000, "short": 3600, "long": 8000, "mixed": 1000}


def pool_work_s(scenario: Scenario) -> float:
    """Seconds the simulate pool needs for the jobs of a preset, less the jobs its cancel stops."""
    shapes = {s.name: s for s in scenario.shapes}
    counts = apportion(scenario.jobs, [t.weight for t in scenario.tenants])
    cancel = [c.selector for c in scenario.controls if c.action == "cancel"]
    first = 0
    work = 0.0
    for tenant, count in zip(scenario.tenants, counts, strict=True):
        shape = shapes[tenant.shape]
        task = LEVEL_0_TASK_S if shape.level == 0 else shape.nominal_duration_s * LEVEL_1_STRETCH
        for n in range(first, first + count):
            if not any(selected(sel, n) for sel in cancel):
                work += task
        first += count
    return work


@pytest.mark.parametrize("name", DRAIN_MAX_S)
def test_a_preset_holds_no_more_work_than_the_simulate_pool_drains_in_its_estimate(name):
    assert 0 < pool_work_s(load(name)) <= DRAIN_MAX_S[name]


def test_the_pool_work_of_a_preset_is_the_jobs_times_the_task_time():
    assert pool_work_s(load("burst-2k")) == pytest.approx(2000 * LEVEL_0_TASK_S)
    assert pool_work_s(load("short")) == pytest.approx(5 * 600 * LEVEL_1_STRETCH)


# Wall seconds per job measured on a fresh `ci` cluster, with the simulate pool at 250m: `burst-2k`
# drained 2,000 jobs in 2,235 s and `mixed` ended 20 jobs in 1,045 s. A later run on a faster pool
# may allow larger presets.
MEASURED_S_PER_JOB = {"burst-2k": 2235 / 2000, "mixed": 1045 / 20}
MARGIN = 1.25

# name: the seconds of drain the runbook states for the preset
STATED_DRAIN_S = {"burst-2k": 47 * 60, "mixed": 22 * 60}


@pytest.mark.parametrize("name", STATED_DRAIN_S)
def test_the_stated_drain_of_a_preset_covers_its_jobs_at_the_measured_rate_with_a_margin(name):
    needed = load(name).jobs * MEASURED_S_PER_JOB[name] * MARGIN
    assert needed <= STATED_DRAIN_S[name] <= needed * 1.25


@pytest.mark.parametrize("name", STATED_DRAIN_S)
def test_the_runbook_states_the_drain_of_a_preset(name):
    runbook = (Path(__file__).parents[4] / "docs/runbooks/load-test.md").read_text()
    row = next(r for r in runbook.splitlines() if r.startswith(f"| `{name}` |"))
    assert f"{load(name).jobs:,} " in row and f"about {STATED_DRAIN_S[name] // 60} min" in row
