"""The shape library: what a shape builds, and what it must produce."""

import json

import pytest
from dsy_kernel.expected import expected_digest
from dsy_kernel.summary import expected_summary
from dsy_loadgen import shapes
from dsy_loadgen.models import Shape
from dsy_loadgen.validate import check, limits_profile
from dsy_runtime.calibrate import load

from .conftest import codes, scenario

CI = limits_profile("ci")
LEVEL1 = {"level": 1, "workload": "cpu_burn", "nominal_duration_s": 5}


def shape(**fields) -> Shape:
    return Shape.model_validate({"name": "s", **fields})


GRID = [
    pytest.param(
        {**level, "chains": chains, "aggregate": aggregate}, id=f"{name}-{chains}-{aggregate}"
    )
    for name, level in (("level0", {}), ("level1", LEVEL1))
    for chains in (1, 4)
    for aggregate in ("none", "digest_list")
]


@pytest.mark.parametrize("fields", GRID)
def test_every_combination_passes_the_ci_profile(fields):
    report = shapes.check(shape(**fields), CI)
    assert report.ok, report.issues


def test_nominal_duration_converts_through_the_catalogue_at_the_simulate_slot():
    built = shapes.template(shape(**{**LEVEL1, "nominal_duration_s": 60}))
    units = built["tasks"]["c0-sim"]["params"]["args"]["units"]
    wanted = 60 * load()["units_per_second"] * built["tasks"]["c0-sim"]["cpu"]
    assert units == pytest.approx(wanted, rel=0.01)


@pytest.mark.parametrize("count", [1, 3])
def test_variants_give_distinct_sources_and_cache_keys(count):
    chosen = shape(bundle={"variants": count})
    sources = shapes.variants(chosen)
    assert len({s["sha256"] for s in sources}) == count
    assert len({shapes.cache_key(s) for s in sources}) == count


def test_a_variant_reaches_the_template():
    chosen = shape(bundle={"variants": 2})
    built = [shapes.template(chosen, v)["tasks"]["c0-build"]["params"]["source"] for v in (0, 1)]
    assert built == shapes.variants(chosen)


def test_seeds_are_a_pure_function_of_the_scenario_seed_and_the_job_number():
    assert shapes.seed_of(7, 3) == shapes.seed_of(7, 3)
    assert len({shapes.seed_of(7, n) for n in range(100)}) == 100
    assert shapes.seed_of(7, 3) != shapes.seed_of(8, 3)
    assert all(0 <= shapes.seed_of(1, n) < 2**53 for n in range(100))


@pytest.mark.parametrize(
    "fields",
    [
        {"parameters": {"n": 3}},
        LEVEL1,
        {"level": 1, "workload": "io_churn", "nominal_duration_s": 1},
        {"level": 1, "workload": "mem_hold", "nominal_duration_s": 1},
    ],
)
def test_the_expected_digest_is_that_of_the_workload_at_the_seed_of_the_entry(fields):
    chosen = shape(**fields)
    seed = shapes.seed_of(1, 9)
    sim = shapes.chain_inputs(chosen, seed)["c0-sim"]
    assert shapes.expected_job_digest(chosen, seed) == expected_digest(
        sim["workload"], seed, sim["args"]
    )


def test_the_template_workload_and_arguments_are_those_the_digest_is_over():
    chosen = shape(**LEVEL1)
    params = shapes.template(chosen)["tasks"]["c0-sim"]["params"]
    sim = shapes.chain_inputs(chosen, 5)["c0-sim"]
    assert (params["workload"], params["args"]) == (sim["workload"], sim["args"])


def test_a_placeholder_is_declared_and_bound_and_the_entry_value_wins():
    chosen = shape(parameters={"n": 3})
    built = shapes.template(chosen)
    assert built["parameters"]["n"] == "integer"
    assert built["tasks"]["c0-sim"]["params"]["args"] == {"n": {"param": "n"}}
    assert shapes.chain_inputs(chosen, 1, {"n": 8})["c0-sim"]["args"] == {"n": 8}


def test_a_failing_chain_leaves_the_summary_over_the_chains_that_succeed():
    chosen = shape(chains=4, aggregate="digest_list", failing_chains=1)
    assert shapes.check(chosen, CI).ok
    built = shapes.template(chosen)
    assert built["tasks"]["c3-build"]["params"]["entry"] == shapes.NO_RUN_ENTRY
    assert built["tasks"]["agg"]["allow_partial"] is True
    summary = shapes.expected_job_summary(chosen, 4)
    ok = shapes.chain_inputs(chosen, 4)["c0-sim"]
    assert summary == expected_summary(
        "digest_list", {}, {"c0-sim": ok, "c1-sim": ok, "c2-sim": ok, "c3-sim": None}
    )
    assert summary["missing"] == ["c3-sim"] and len(summary["digests"]) == 3


def test_without_failing_chains_the_aggregate_allows_no_partial():
    built = shapes.template(shape(chains=2, aggregate="digest_list"))
    assert built["tasks"]["agg"]["allow_partial"] is False


def test_an_aggregate_only_shape_has_no_template():
    assert not shapes.has_template(shape(aggregate="aggregate_only"))


def test_a_template_of_the_library_fits_the_document_limit():
    for fields in (dict(chains=4, aggregate="digest_list", **LEVEL1), {}):
        size = len(json.dumps(shapes.template(shape(**fields))).encode())
        assert size <= CI.max_document_bytes


def test_validate_says_so_when_a_shape_would_exceed_the_document_limit():
    big = {"name": "big", "chains": 4000, "aggregate": "digest_list"}
    found = check(scenario(shapes=[big], tenants=[{"name": "acme", "shape": "big"}]))
    assert "document-too-large" in [f.code for f in found]
    assert "document-too-large" not in codes(scenario())
