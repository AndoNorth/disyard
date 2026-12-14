"""Issue #1046 (P.2): the compile point runs a cold and then a warm batch of 100 jobs over one
shared bundle for each set of its list, counts the builds each batch started and the claim rows it
added, and says in its first line which source counts builds per cache key."""

from types import SimpleNamespace

import pytest
from dsy_characterize.points import compile as compile_point
from dsy_characterize.points.compile import (
    SETS,
    SOURCE_LINE,
    Probes,
    builds,
    invariants,
    measure_compile,
    one_build_per_key,
    sweep_compile,
)
from dsy_characterize.points.live import StepRun
from fakes import Cluster, fetch

COLD_BUILDS = 1
BATCH = 100


class CompileCluster(Cluster):
    """A compile pool with `slots` pods that builds a bundle's key once, when it first sees it."""

    def __init__(self, slots=1, cold_builds=COLD_BUILDS):
        super().__init__()
        self.compile_slots = slots
        self.cold_builds = cold_builds
        self.built: set[str] = set()
        self.tasks = 10.0
        self.claims = 4
        self.entries = 4

    def run_step(self, scenario, run_id):
        self.events.append(f"step {run_id}")
        bundle = scenario.shapes[0].bundle.name
        if bundle not in self.built:
            self.built.add(bundle)
            self.tasks += self.cold_builds
            self.claims += 1
            self.entries += self.cold_builds
        start = self.clock
        ends = [start + 1 + i * 0.5 for i in range(BATCH)]
        self.clock = ends[-1]
        return StepRun(run_id, start, ends, [e - start for e in ends], BATCH, BATCH, 0)

    def instant(self, expr):
        if "dsy_worker_task_seconds_count" in expr and "sum by (pod)" in expr:
            return [{"metric": {"pod": "compile-worker-a"}, "value": [0, str(self.tasks)]}]
        if "container_cpu_usage_seconds_total" in expr:
            return [{"metric": {"pod": "compile-worker-a"}, "value": [0, "30"]}]
        return []

    def live(self):
        live = super().live()
        live.instant = self.instant
        live.deployment_facts = lambda d: {"replicas": self.compile_slots}
        return live


def probes(cluster):
    return SimpleNamespace(
        claim_rows=lambda: cluster.claims,
        cache_entries=lambda: cluster.entries,
        wasm_bytes=lambda: [19_203_383],
    )


def sweep(tmp_path, cluster, shown=None):
    folder = tmp_path / "compile-20261213t000000z-1"
    folder.mkdir()
    ctx = SimpleNamespace(data_dir=folder, preset="soak", repeats=1)
    return sweep_compile(
        ctx,
        cluster.live(),
        fetch,
        probes=probes(cluster),
        announce=(shown if shown is not None else []).append,
    )


def test_the_first_line_names_the_source_that_counts_builds_per_key(tmp_path):
    shown = []
    sweep(tmp_path, CompileCluster(), shown)
    assert shown[0] == SOURCE_LINE
    assert "compile_claim" in shown[0] and "dsy_state_cache_misses" in shown[0]


def test_each_set_runs_a_cold_then_a_warm_batch_over_one_bundle(tmp_path):
    cluster = CompileCluster()
    raw = sweep(tmp_path, cluster)
    assert [s["key"] for s in raw["steps"]] == [
        "level0_cold", "level0_warm", "level1_cold", "level1_warm",
    ]  # fmt: skip
    assert len(SETS) == 2
    # The warm batch builds nothing because it reuses the bundle name of the cold one.
    assert [builds(s) for s in raw["steps"]] == [COLD_BUILDS, 0, COLD_BUILDS, 0]
    assert [s["claim_rows_added"] for s in raw["steps"]] == [1, 0, 1, 0]
    assert one_build_per_key(raw)


def test_a_run_names_its_bundle_so_the_first_batch_is_cold(tmp_path):
    cluster = CompileCluster()
    sweep(tmp_path, cluster)
    assert len(cluster.built) == 2
    assert all(name.endswith("20261213t000000z-1") for name in cluster.built)


def test_measurements_carry_builds_claims_and_the_wasm_size(tmp_path):
    raw = sweep(tmp_path, CompileCluster())
    by_name = {m.name: m for m in measure_compile(raw)}
    assert by_name["level0_cold_builds"].p50 == COLD_BUILDS
    assert by_name["level0_warm_builds"].p50 == 0
    assert by_name["level0_cold_claim_rows_added"].p50 == 1
    assert by_name["level0_cold_cpu_seconds_per_build"].p50 == pytest.approx(30.0 / COLD_BUILDS)
    assert "level0_warm_cpu_seconds_per_build" not in by_name
    assert by_name["wasm_size_1_bytes"].p50 == 19_203_383
    assert by_name["compile_slots"].p50 == 1
    assert by_name["level0_cold_pod1_builds"].p50 == COLD_BUILDS


def test_builds_above_the_compile_slots_break_the_cap_invariant(tmp_path):
    raw = sweep(tmp_path, CompileCluster(slots=1, cold_builds=3))
    assert not invariants(raw).caps_hold
    assert not one_build_per_key(raw)


def test_a_job_that_did_not_succeed_is_a_lost_job(tmp_path):
    cluster = CompileCluster()
    raw = sweep(tmp_path, cluster)
    raw["steps"][0]["ledger"]["succeeded"] = BATCH - 1
    assert not invariants(raw).no_job_lost


def test_the_database_probes_read_what_the_queries_return():
    answers = {"select count(*) from compile_claim": "7\n", "kind = 'compile-cache'": "5\n"}

    def sql(query):
        return next(v for k, v in answers.items() if k in query)

    assert Probes(sql).claim_rows() == 7
    assert Probes(sql).cache_entries() == 5
    assert compile_point.Probes(lambda q: "19203383\n544\n").wasm_bytes() == [19_203_383, 544]


def test_the_detail_table_shows_each_batch_and_whether_one_build_per_key_held(tmp_path):
    raw = sweep(tmp_path, CompileCluster())
    report = SimpleNamespace(measurements=measure_compile(raw))
    text = "\n".join(compile_point.detail(report, raw))
    assert "| level0 | cold | 1 | 1 | 1 |" in text
    assert "| level0 | warm | 0 | 0 | 0 |" in text
    assert "held." in text


def test_a_run_in_which_no_batch_built_says_so_and_claims_no_one_build_rule(tmp_path):
    """Recorded from the first live run: a renamed bundle added no cache entry, so cold and warm
    batches both built nothing and the old line called that rule held."""
    raw = sweep(tmp_path, CompileCluster(cold_builds=0))
    from types import SimpleNamespace

    report = SimpleNamespace(measurements=measure_compile(raw))
    lines = compile_point.detail(report, raw)
    text = "\n".join(lines)
    assert "No batch built anything" in text
    assert "builds none: held" not in text
