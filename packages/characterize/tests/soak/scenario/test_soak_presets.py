"""Intent: the soak presets of lane S validate, name only tenants and classes of the soak profile of
contracts/tenancy, and keep their calls within the tenant's quota (spec 24, S.1)."""

import json
import re
from pathlib import Path

import pytest
import yaml
from dsy_broker.tenancy import load as load_tenancy
from dsy_characterize.soak import scenario as soak
from dsy_loadgen.arrival import plan
from dsy_loadgen.cli import main

NAMES = soak.preset_names()
# The files of lane S, typed from the issue: the steady, flooding and bundle tenants, the batch the
# aggregate-only job reads, the max-load window, and the long-job tenant's 60 h job and three
# 30-minute paced jobs.
EXPECTED = {
    "soak-aggregate",
    "soak-bundles",
    "soak-flood",
    "soak-long-30m",
    "soak-long-60h",
    "soak-maxload-short",
    "soak-steady",
}
LONG = ("soak-long-60h", "soak-long-30m")


def path(name: str) -> str:
    return str(soak.PRESETS_DIR / f"{name}.yaml")


def test_the_soak_presets_are_the_files_of_the_lane():
    assert set(NAMES) == EXPECTED


@pytest.mark.parametrize("name", NAMES)
def test_a_soak_preset_validates_under_the_soak_profile(name, capsys):
    assert soak.load(name).platform == "soak"
    assert main(["validate", path(name)]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("name", NAMES)
def test_a_soak_preset_is_named_by_its_file(name):
    assert soak.load(name).name == name


@pytest.mark.parametrize("name", NAMES)
def test_every_tenant_and_class_of_a_preset_is_in_the_tenancy_contract(name):
    tenancy = load_tenancy("soak")
    for tenant in soak.load(name).tenants:
        assert tenant.name in tenancy.tenants
        assert tenant.priority_class in tenancy.priority_classes
        assert tenant.job_class in tenancy.caps.job_class


@pytest.mark.parametrize("name", NAMES)
def test_a_call_never_exceeds_the_quota_of_its_tenant(name):
    tenancy = load_tenancy("soak")
    scenario = soak.load(name)
    arrival = scenario.arrival
    size = getattr(arrival, "entries_per_call", None) or getattr(arrival, "max_call", 1)
    if arrival.kind == "burst":
        size = scenario.jobs
    for tenant in scenario.tenants:
        quota = tenancy.tenants[tenant.name].quota.value
        assert size <= quota, f"{name}: a call of {size} against the {quota} of {tenant.name}"


def test_the_flood_call_reaches_the_quota_of_the_flood_tenant():
    tenancy = load_tenancy("soak")
    assert soak.load("soak-flood").arrival.entries_per_call == tenancy.tenants["flood"].quota.value


def saturation_of_the_baseline() -> float:
    """Level 0 saturation of the throughput report that baselines.md accepts for `soak`."""
    root = Path(__file__).resolve().parents[5] / "docs/characterization"
    row = next(
        r for r in (root / "baselines.md").read_text().splitlines() if r.startswith("| soak")
    )
    report = root / re.search(r"\(([^)]*throughput[^)]*)\.md\)", row).group(1)
    measured = json.loads(report.with_suffix(".json").read_text())["measurements"]
    return max(
        m["p50"] for m in measured if re.fullmatch(r"s[12]_l0_saturation_jobs_per_s", m["name"])
    )


def test_the_steady_rate_is_a_third_of_the_measured_saturation_of_the_soak_preset():
    # At half, the 6 hour rehearsal held a backlog of up to 1,000 jobs and failed C8.
    saturation = saturation_of_the_baseline()
    assert soak.load("soak-steady").arrival.rate_per_s == pytest.approx(saturation / 3, abs=0.002)


def test_the_flood_and_the_steady_tenant_together_stay_below_the_measured_saturation():
    # An average above the drain rate would grow the backlog for the whole run.
    flood = soak.load("soak-flood").arrival
    mean = flood.rate_per_s * flood.entries_per_call
    total = mean + soak.load("soak-steady").arrival.rate_per_s
    assert total < saturation_of_the_baseline()


def test_the_max_load_window_holds_the_depth_above_the_global_cap():
    tenancy = load_tenancy("soak")
    assert soak.load("soak-maxload-short").arrival.k > tenancy.caps.global_.value


def _renamed(tmp_path, document):
    out = tmp_path / "vector.yaml"
    out.write_text(yaml.safe_dump(document))
    return str(out)


def test_a_vector_naming_a_tenant_missing_from_the_soak_profile_exits_1(tmp_path, capsys):
    document = yaml.safe_load((soak.PRESETS_DIR / "soak-steady.yaml").read_text())
    document["tenants"][0]["name"] = "ghost"
    assert main(["validate", _renamed(tmp_path, document)]) == 1
    assert "unknown-tenant" in capsys.readouterr().err


def test_a_vector_naming_a_class_missing_from_the_profile_exits_1(tmp_path, capsys):
    document = yaml.safe_load((soak.PRESETS_DIR / "soak-steady.yaml").read_text())
    document["tenants"][0]["priority_class"] = "platinum"
    assert main(["validate", _renamed(tmp_path, document)]) == 1
    assert "unknown-priority-class" in capsys.readouterr().err


def test_a_preset_fails_when_the_contract_moves_a_tenant_name(monkeypatch, capsys):
    """With `steady` renamed in the contract, validate refuses the preset that names it."""
    tenancy = load_tenancy("soak")
    moved = tenancy.model_copy(
        update={
            "tenants": {("steadier" if k == "steady" else k): v for k, v in tenancy.tenants.items()}
        }
    )
    monkeypatch.setattr("dsy_loadgen.validate.load_tenancy", lambda _profile: moved)
    assert main(["validate", path("soak-steady")]) == 1
    assert "unknown-tenant" in capsys.readouterr().err


def test_the_header_lists_a_scenario_hash_and_seed_list_for_every_preset():
    described = {s.name: s for s in soak.header()}
    assert set(described) == EXPECTED
    for entry in described.values():
        assert len(entry.scenario_hash) == 64
        assert len(entry.seeds) == soak.SEED_LIST_LEN
    assert len({s.scenario_hash for s in described.values()}) == len(EXPECTED)


def test_the_scenario_hash_is_the_one_dsy_load_plan_prints(capsys):
    assert main(["plan", path("soak-flood")]) == 0
    assert (
        f"sha256 {soak.describe('soak-flood').scenario_hash}"
        in capsys.readouterr().out.splitlines()
    )


@pytest.mark.parametrize(
    ("name", "jobs", "hours"),
    [("soak-long-60h", 1, 60), ("soak-long-30m", 3, 0.5)],
)
def test_the_long_tenant_runs_checkpointed_paced_jobs(name, jobs, hours):
    """Spec 24 section 0.2: the 60 h job, and three 30-minute paced jobs beside it."""
    scenario = soak.load(name)
    assert [(t.name, t.job_class) for t in scenario.tenants] == [("long", "long")]
    (shape,) = scenario.shapes
    assert (shape.workload, shape.checkpoint) == ("paced_sim", True)
    assert shape.nominal_duration_s == hours * 3600
    assert scenario.jobs == jobs


def test_the_thirty_minute_jobs_start_one_at_a_time_twice_their_length_apart():
    """Spec 24 section 0.2: at most one 30-minute job holds a simulate slot, so the short jobs keep
    the other. Twice a job's length apart, a job that starts or ends up to its own length late
    still ends before the next one starts."""
    scenario = soak.load("soak-long-30m")
    (shape,) = scenario.shapes
    calls = plan(scenario)
    assert [call.entries for call in calls] == [1, 1, 1]
    starts_s = [call.offset_us / 1e6 for call in calls]
    gaps_s = [later - earlier for earlier, later in zip(starts_s, starts_s[1:], strict=False)]
    assert min(gaps_s) >= 2 * shape.nominal_duration_s


@pytest.mark.parametrize("name", LONG)
def test_a_long_job_runs_under_the_heartbeat_interval_and_segment_of_the_contracts(name):
    # The issue's figures: heartbeat 60 s, checkpoint interval 600 s and segment 6 h.
    assert soak.timings(name) == soak.Timings(
        heartbeat_s=60, checkpoint_interval_s=600, segment_s=6 * 3600
    )


def test_the_timings_follow_the_contracts_when_they_move(monkeypatch):
    table = soak.pools()
    simulate = table.pools["simulate"].model_copy(update={"heartbeat_s": 90})
    moved = table.model_copy(update={"pools": {**table.pools, "simulate": simulate}})
    monkeypatch.setattr(soak, "pools", lambda: moved)
    monkeypatch.setattr("dsy_plan.compiler.DEFAULT_CHECKPOINT_INTERVAL_S", 300)
    monkeypatch.setattr("dsy_plan.compiler.DEFAULT_SEGMENT_S", 3600)
    assert soak.timings("soak-long-60h") == soak.Timings(90, 300, 3600)


def test_a_preset_with_no_checkpointed_task_has_no_timings():
    with pytest.raises(ValueError, match="no checkpointed simulate task"):
        soak.timings("soak-steady")
