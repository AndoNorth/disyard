"""Intent: the soak presets of lane S validate, name only tenants and classes of the soak profile of
contracts/tenancy, and keep their calls within the tenant's quota (spec 24, S.1)."""

import pytest
import yaml
from dsy_broker.tenancy import load as load_tenancy
from dsy_characterize.soak import scenario as soak
from dsy_loadgen.cli import main

NAMES = soak.preset_names()
# The five files of lane S, typed from the issue: the steady, flooding and bundle tenants, the batch
# the aggregate-only job reads, and the max-load window.
EXPECTED = {
    "soak-aggregate",
    "soak-bundles",
    "soak-flood",
    "soak-maxload-short",
    "soak-steady",
}


def path(name: str) -> str:
    return str(soak.PRESETS_DIR / f"{name}.yaml")


def test_the_soak_presets_are_the_five_files_of_the_lane():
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


def test_the_steady_rate_is_half_of_the_measured_saturation_of_one_slot():
    # 2,000 level 0 jobs drained in 2,235 s on one simulate slot (spec 24, section 1.2).
    saturation = 2000 / 2235
    assert soak.load("soak-steady").arrival.rate_per_s == pytest.approx(saturation / 2, abs=0.005)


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
