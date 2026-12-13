"""Issue #1047 (P.3): `caps` runs the flooding and the quiet tenant together, reports each class's
admission wait and throughput, reads `caps_hold` from admission's gauges, judges the 1 in 5 reserve
from the grants, and writes a failure report for a job the load tool could not end clean."""

from types import SimpleNamespace

import pytest
from dsy_characterize.points.caps import (
    POINT_NAMES,
    bulk_share,
    caps_hold,
    invariants,
    measure_caps,
    reserve_verdict,
    selection,
    suggestions,
    sweep_caps,
)
from dsy_characterize.points.live import Live, StepFailed, StepRun
from fakes import Cluster


def ctx(tmp_path):
    folder = tmp_path / "caps-s-1"
    folder.mkdir()
    return SimpleNamespace(data_dir=folder, preset="soak", repeats=1)


def gauges(live, cap=1000, open_jobs=900, cap_open=2000):
    """The fetch of Prometheus: a series per admission gauge, a flat one for everything else."""

    def fetch(expr, start, end, step):
        value = {
            "sum(dsy_admission_live_jobs)": live,
            'max(dsy_admission_cap_jobs{scope="global"})': cap,
            "max(dsy_admission_open_jobs)": open_jobs,
            'max(dsy_admission_cap_jobs{scope="open"})': cap_open,
        }.get(expr, 1)
        return [{"metric": {}, "values": [[start + 1, str(value)], [end - 1, str(value)]]}]

    return fetch


def instant(expr):
    if "dsy_admission_admitted_total" in expr:
        return [
            {"metric": {"priority_class": "bulk"}, "value": [0, "30"]},
            {"metric": {"priority_class": "standard"}, "value": [0, "120"]},
        ]
    if "wait_seconds_bucket" in expr:
        return [
            {"metric": {"le": le, "priority_class": cls}, "value": [0, str(n)]}
            for cls, counts in (("standard", (60, 100, 100)), ("bulk", (0, 10, 20)))
            for le, n in zip(("10", "60", "+Inf"), counts, strict=True)
        ]
    if "wait_seconds_sum" in expr:
        return [
            {"metric": {"priority_class": "standard"}, "value": [0, "2500"]},
            {"metric": {"priority_class": "bulk"}, "value": [0, "700"]},
        ]
    return []


class Fake(Cluster):
    """Serves 0.27 jobs per second, the measured rate of one simulate slot."""

    def run_step(self, scenario, run_id):
        self.events.append(run_id)
        if self.broken and run_id.endswith("flood-cap"):
            raise StepFailed("dsy-load reconcile exited 1")
        start = self.clock
        ends = [start + (i + 1) / 0.27 for i in range(scenario.jobs)]
        return StepRun(
            run_id, start, ends, [e - start for e in ends], scenario.jobs, scenario.jobs, 0
        )

    broken = False


def live_of(cluster):
    live: Live = cluster.live()
    live.instant = instant
    return live


def sweep(tmp_path, env=None, cluster=None):
    cluster = cluster or Fake()
    return sweep_caps(ctx(tmp_path), live_of(cluster), gauges(900), env=env or {}), cluster


def test_the_flood_and_the_quiet_tenant_run_together_and_each_class_has_its_wait(tmp_path):
    raw, cluster = sweep(tmp_path)
    keys = [s["key"] for s in raw["steps"]]
    assert {"flood_together", "steady_contended", "steady_alone"} <= set(keys)
    by_name = {m.name: m for m in measure_caps(raw)}
    # 60 of the 100 standard observations were under 10 s, so the median lies in the first bucket.
    assert by_name["steady_contended_admission_wait_s_standard"].p50 < 10
    assert by_name["steady_contended_admission_wait_s_bulk"].p50 > 10
    assert by_name["flood_together_achieved_jobs_per_s"].p50 == pytest.approx(0.27, rel=0.05)
    assert by_name["together_bulk_grant_share"].p50 == pytest.approx(30 / 150)


def test_a_point_outside_the_selection_is_recorded_as_not_run(tmp_path):
    raw, _ = sweep(tmp_path, {"DSY_CAPS_POINTS": "alone,together"})
    assert [s["key"] for s in raw["steps"] if s["key"].startswith("flood")] == ["flood_together"]
    assert [n["point"] for n in raw["not_run"]] == ["approach", "cap"]
    assert "DSY_CAPS_POINTS" in raw["not_run"][0]["reason"]


def test_a_point_name_that_does_not_exist_is_refused():
    with pytest.raises(StepFailed, match="typo"):
        selection("alone,typo")
    assert selection(None) == frozenset(POINT_NAMES)


@pytest.mark.parametrize(
    ("live", "held"), [(1000, True), (1001, False)], ids=["at the cap", "above the cap"]
)
def test_caps_hold_is_read_from_the_live_job_gauge(tmp_path, live, held):
    raw = sweep_caps(ctx(tmp_path), live_of(Fake()), gauges(live), env={"DSY_CAPS_POINTS": "cap"})
    assert caps_hold(raw) is held
    assert invariants(raw).caps_hold is held


def test_caps_hold_claims_nothing_when_the_gauges_were_not_read(tmp_path):
    def silent(expr, start, end, step):
        return []

    raw = sweep_caps(ctx(tmp_path), live_of(Fake()), silent, env={"DSY_CAPS_POINTS": "cap"})
    assert caps_hold(raw) is False


def test_a_step_the_load_tool_could_not_end_clean_makes_a_failure_report(tmp_path):
    cluster = Fake()
    cluster.broken = True
    raw, _ = sweep(tmp_path, cluster=cluster)
    failed = [s for s in raw["steps"] if "failed" in s]
    assert [s["key"] for s in failed] == ["flood_cap"]
    assert invariants(raw).no_job_lost is False
    assert "flood_cap" not in " ".join(m.name for m in measure_caps(raw))


@pytest.mark.parametrize(
    ("share", "word"),
    [(0.2, "held"), (0.0, "not held"), (0.6, "not held"), (None, "not read")],
)
def test_the_reserve_is_held_when_the_lowest_class_gets_about_one_grant_in_five(share, word):
    assert reserve_verdict(share).startswith(word)


def test_bulk_share_counts_only_the_two_classes():
    assert bulk_share({"bulk": 20, "standard": 80, "urgent": 500}) == 0.2
    assert bulk_share({}) is None


def test_flat_throughput_from_the_approach_to_the_cap_argues_for_a_lower_global_cap(tmp_path):
    raw, _ = sweep(tmp_path, {"DSY_CAPS_POINTS": "approach,cap"})
    assert any("lower `caps.global`" in s for s in suggestions(raw))


def test_the_detail_account_shows_each_step_the_reserve_verdict_and_what_was_not_run(tmp_path):
    from dsy_characterize.points.caps import detail

    raw, _ = sweep(tmp_path, {"DSY_CAPS_POINTS": "alone,approach,cap,together"})
    raw["not_run"] = [{"point": "long_cap", "reason": "a long job holds its slot for hours"}]
    text = "\n".join(detail(SimpleNamespace(measurements=measure_caps(raw)), raw))
    assert "| flood_together | flood | 1100 | 0.270 | 900 | 1000 |" in text
    assert "held: the bulk class got 20% of the grants" in text
    assert "Not run: `long_cap`" in text
