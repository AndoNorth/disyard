"""The disruption timetable of the soak: the properties the epic's rules and the lane's
acceptance lines name, and the runner's loop against `FakeCluster`."""

import json
import os
import time

import pytest
from dsy_characterize.soak import timetable as tt
from dsy_faults.annotate import Annotator
from dsy_faults.bounds import bound_s
from dsy_faults.docker import require_lock
from dsy_faults.fake import FakeCluster
from dsy_faults.kube import KubeCluster
from dsy_faults.runner import catalogue

HOUR = 3600
SIMULATE_LABELS = {"app.kubernetes.io/name": "simulate-worker"}
BOUNDS = {e.id: round(bound_s(e)[0]) for e in catalogue()}
CATALOGUE_IDS = set(BOUNDS)
SEEDS = range(40)


def full(seed: int) -> tt.Timetable:
    return tt.generate(seed)


def test_the_same_seed_gives_the_same_timetable_and_another_seed_a_different_one():
    assert full(7) == full(7)
    assert full(7) != full(8)


@pytest.mark.parametrize("seed", SEEDS)
def test_every_entry_is_a_catalogue_id_with_its_catalogue_bound_as_its_interval(seed):
    for item in full(seed).entries:
        assert item.scenario in CATALOGUE_IDS
        assert item.ends_at_s - item.at_s == BOUNDS[item.scenario]


@pytest.mark.parametrize("seed", SEEDS)
def test_no_entry_is_in_the_first_or_last_hour_or_the_max_load_window_or_overlaps(seed):
    table = full(seed)
    assert table.max_load_window == (40 * HOUR, 46 * HOUR)
    start, end = table.max_load_window
    for item in table.entries:
        assert item.at_s >= HOUR
        assert item.ends_at_s <= table.length_s - HOUR
        assert item.ends_at_s <= start or item.at_s >= end
    for before, after in zip(table.entries, table.entries[1:], strict=False):
        assert before.ends_at_s <= after.at_s


@pytest.mark.parametrize("seed", SEEDS)
def test_a_72_hour_run_holds_nine_to_twelve_disruptions_about_six_hours_apart(seed):
    disruptions = full(seed).disruptions()
    assert 9 <= len(disruptions) <= 12
    gaps = [b.at_s - a.at_s for a, b in zip(disruptions, disruptions[1:], strict=False)]
    assert max(gaps) <= 10 * HOUR


@pytest.mark.parametrize("seed", SEEDS)
def test_at_least_two_disruptions_fall_inside_the_window_of_the_60_hour_job(seed):
    start, end = tt.long_job_window(tt.FULL_RUN_S)
    inside = [e for e in full(seed).disruptions() if e.at_s >= start and e.ends_at_s <= end]
    assert len(inside) >= 2


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize(
    ("length_s", "count"), [(6 * HOUR, 3), (1800, 1)], ids=["six-hours", "thirty-minutes"]
)
def test_a_rehearsal_holds_three_disruptions_in_six_hours_and_one_in_thirty_minutes(
    seed, length_s, count
):
    table = tt.generate(seed, length_s=length_s, rehearsal=True)
    assert len(table.disruptions()) == count
    edge = round(length_s * 0.1)
    start, end = table.max_load_window
    for item in table.entries:
        assert item.at_s >= edge
        assert item.ends_at_s <= length_s - edge
        assert item.ends_at_s <= start or item.at_s >= end


def test_a_six_hour_rehearsal_spaces_its_disruptions_a_quarter_of_its_length_apart():
    slots = [e.at_s for e in tt.generate(3, length_s=6 * HOUR, rehearsal=True).disruptions()]
    assert slots == [int(1.5 * HOUR), 3 * HOUR, int(4.5 * HOUR)]


def test_the_package_index_outage_is_drawn_only_where_the_mirror_runs():
    without = {e.scenario for s in SEEDS for e in full(s).entries}
    with_mirror = {e.scenario for s in SEEDS for e in tt.generate(s, mirror=True).entries}
    assert tt.MIRROR_DISRUPTION not in without
    assert tt.MIRROR_DISRUPTION in with_mirror


def test_a_72_hour_run_holds_poison_entries_that_the_broker_dead_letters():
    poison = full(1).poison()
    assert len(poison) == 3
    assert {e.scenario for e in poison} <= {
        e.id
        for e in catalogue()
        if e.id.startswith("poison_") and "dead-letter" in " ".join(e.expected)
    }


def test_the_written_timetable_passes_the_baseline_loader(tmp_path, check_baseline):
    path = tmp_path / "timetable.json"
    full(5).write(path)
    done = check_baseline(path, "timetable")
    assert done.returncode == 0, done.stderr
    assert json.loads(path.read_text())["run"]["length_s"] == 72 * HOUR


def test_the_loader_refuses_an_entry_moved_into_the_first_hour(tmp_path, check_baseline):
    document = full(5).as_document()
    document["entries"][0]["at_s"] = 60
    path = tmp_path / "timetable.json"
    path.write_text(json.dumps(document))
    done = check_baseline(path, "timetable")
    assert done.returncode == 1
    assert "entry-in-excluded-window" in done.stderr


class Clock:
    """A clock that a sleep moves, so the loop runs without waiting."""

    def __init__(self):
        self.t = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


def fake_cluster() -> FakeCluster:
    return FakeCluster({"simulate-worker": ("dsy-workers", 1, SIMULATE_LABELS)})


def test_the_loop_annotates_each_entry_with_its_id_and_verdict_and_counts_the_poison():
    table = full(2)
    cluster = fake_cluster()
    clock = Clock()
    fired = []

    def passes(cluster, entry, seed):
        fired.append((entry.id, seed))

    def fails(cluster, entry, seed):
        raise tt.FaultsError("boom")

    scenarios = {e.scenario for e in table.entries}
    injectors = {s: passes for s in scenarios if not s.startswith("engine_")}
    injectors |= {s: fails for s in scenarios if s.startswith("engine_")}
    verdicts = tt.run_timetable(table, cluster, injectors, now=clock.now, sleep=clock.sleep)

    expected = {
        v.scenario: ("fail" if v.scenario.startswith("engine_") else "pass") for v in verdicts
    }
    assert [v.verdict for v in verdicts] == [expected[v.scenario] for v in verdicts]
    assert fired == [
        (e.scenario, e.seed)
        for e in table.entries
        if e.scenario in injectors and not e.scenario.startswith("engine_")
    ]
    for v in verdicts:
        assert f"{v.scenario}: {v.verdict}" in cluster.annotations
    assert len(cluster.annotations) == 2 * len(table.entries)
    assert clock.t == table.entries[-1].at_s
    assert tt.poison_injected(verdicts) == len(table.poison())


def test_an_entry_with_no_injector_is_not_reachable_and_is_not_counted_as_injected_poison():
    table = tt.generate(1, length_s=6 * HOUR, rehearsal=True)
    clock = Clock()
    verdicts = tt.run_timetable(table, fake_cluster(), {}, now=clock.now, sleep=clock.sleep)
    assert {v.verdict for v in verdicts} == {"not_reachable"}
    assert tt.poison_injected(verdicts) == 0


def test_the_hard_kill_replaces_the_simulate_pod_and_annotates_the_scenario_id():
    cluster = fake_cluster()
    before = {p.uid for p in cluster.pods()}
    table = tt.Timetable(
        1800,
        True,
        (1000, 1150),
        (tt.Item(900, "worker_crash_hard", 11, 900 + BOUNDS["worker_crash_hard"]),),
    )
    clock = Clock()
    injectors = tt.cluster_injectors(lambda selector: cluster.pods())
    (verdict,) = tt.run_timetable(table, cluster, injectors, now=clock.now, sleep=clock.sleep)
    assert verdict.verdict == "pass"
    assert ("delete_pod", ("app.kubernetes.io/name=simulate-worker", 0)) in [
        (c.method, c.args) for c in cluster.calls
    ]
    assert before.isdisjoint({p.uid for p in cluster.pods()})
    assert cluster.annotations[-1] == "worker_crash_hard: pass"


@pytest.mark.characterize
@pytest.mark.skipif(
    not os.environ.get("DSY_CLUSTER_LOCK_HELD"), reason="needs the running cluster and its lock"
)
@pytest.mark.timeout(1800)
def test_a_hard_kill_of_the_simulate_worker_is_read_back_from_grafana():
    """T2: the timetable's `worker_crash_hard` entry against the ci cluster with DSY_OBS=on."""
    require_lock()
    cluster = KubeCluster()
    table = tt.Timetable(
        1800,
        True,
        (1000, 1150),
        (tt.Item(0, "worker_crash_hard", 11, BOUNDS["worker_crash_hard"]),),
    )
    began = time.time()
    (verdict,) = tt.run_timetable(table, cluster, tt.cluster_injectors(cluster.pods))
    assert verdict.verdict == "pass"
    marks = [a for a in Annotator().read([]) if a.time_ms >= began * 1000 - 1000]
    texts = [a.text for a in marks]
    print("grafana annotations read back:", texts)
    assert "worker_crash_hard: pass" in texts
    assert any(t.startswith("worker_crash_hard: start seed 11") for t in texts)


@pytest.mark.parametrize("seed", SEEDS)
def test_every_scenario_a_timetable_plans_has_an_injector_so_none_is_recorded_not_reachable(seed):
    """Issue #1276: the live runner passed only the hard kill, and 12 of the 72 h run's 14
    disruptions were recorded `not_reachable`."""
    injectors = {
        **tt.catalogue_injectors(tt.REPO_ROOT / "unused"),
        **tt.cluster_injectors(lambda selector: []),
    }
    planned = {i.scenario for i in tt.generate(seed, mirror=True).entries}
    assert planned <= set(injectors)


def test_a_catalogue_scenario_that_found_nothing_to_disturb_is_not_reachable_and_a_failed_one_fails(
    monkeypatch, tmp_path
):
    outcomes = iter([("pass", True), ("not_reachable", True), ("fail", True), ("pass", False)])
    monkeypatch.setattr(tt, "run_one", lambda *args: next(outcomes))
    table = tt.Timetable(
        4000,
        True,
        (1000, 1150),
        tuple(tt.Item(100 * n, "engine_tempdb_long", n, 100 * n + 50) for n in range(1, 5)),
    )
    clock = Clock()
    injectors = tt.catalogue_injectors(tmp_path)
    verdicts = tt.run_timetable(table, fake_cluster(), injectors, now=clock.now, sleep=clock.sleep)
    assert [v.verdict for v in verdicts] == ["pass", "not_reachable", "fail", "fail"]
