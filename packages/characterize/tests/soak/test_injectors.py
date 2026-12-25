"""The soak's injectors. Intent: issue #1276, the live runner passed only the hard kill, so 12 of
the 72 h run's 14 planned disruptions were recorded `not_reachable` and never injected."""

import json

import pytest
from dsy_characterize.soak import injectors
from dsy_characterize.soak import timetable as tt
from dsy_faults.bounds import resolve
from dsy_faults.fake import FakeCluster
from dsy_faults.runner import catalogue

ENTRIES = {e.id: e for e in catalogue()}


@pytest.mark.parametrize("seed", range(40))
def test_every_disruption_a_timetable_plans_has_an_injector(seed):
    runnable = {*injectors.injectors(), *tt.cluster_injectors(lambda selector: [])}
    planned = {i.scenario for i in tt.generate(seed, mirror=True).entries}
    assert planned <= runnable


def test_an_engine_outage_scales_the_engine_to_zero_for_its_length_and_back_to_one(monkeypatch):
    calls: list[tuple[str, ...]] = []
    slept: list[float] = []

    def kubectl(context, *args):
        calls.append(args)
        if args[1] == "get":
            return json.dumps({"status": {"readyReplicas": 1}})
        return ""

    monkeypatch.setattr(injectors, "kubectl", kubectl)
    monkeypatch.setattr(injectors.time, "sleep", slept.append)
    entry = ENTRIES["engine_tempdb_long"]
    injectors.engine_outage(FakeCluster(), entry, 1)
    scaled = [c for c in calls if c[1] == "scale"]
    assert [c[2:] for c in scaled] == [
        ("statefulset/temporaldb", "--replicas=0"),
        ("statefulset/temporaldb", "--replicas=1"),
    ]
    assert slept == [2 * resolve(entry)["heartbeat_s"].value]
