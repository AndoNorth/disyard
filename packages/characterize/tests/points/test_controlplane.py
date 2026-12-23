"""Issue #1047 (P.3): `controlplane` submits a batch through the dispatch API, reports the accept
time beside the load CLI evidence's 145 to 149 s, the control delay at depth, the event rows per
job and the largest call, drains the batch and leaves the cluster quiet; a batch with a lost,
duplicated or unknown job is a failure report."""

from types import SimpleNamespace

import pytest
from dsy_characterize.points import controlplane
from dsy_characterize.points.controlplane import (
    LOAD_CLI_ACCEPT_S,
    Plane,
    detail,
    invariants,
    measure_controlplane,
    quiet,
    real_plane,
    sweep_controlplane,
)
from dsy_characterize.points.live import StepFailed
from dsy_loadgen.models import Scenario
from dsy_loadgen.testing import FakeApi
from fakes import Cluster, fetch

CLEAN = {"completed": 0, "stopped_expected": 100, "lost": 0, "duplicated": 0, "unknown": 0}


def ctx(tmp_path):
    folder = tmp_path / "controlplane-s-1"
    folder.mkdir()
    return SimpleNamespace(data_dir=folder, preset="soak", repeats=1)


class FakePlane:
    """A plane whose submit is answered in 147 s and whose run inserts 4 event rows per job."""

    def __init__(self, counts=None, fail=None):
        self.counts, self.fail, self.reads, self.calls, self.jobs = counts or CLEAN, fail, 0, [], 0

    def plane(self) -> Plane:
        return Plane(self.submit, self.cancel, lambda run: self.counts, self.ledger, self.sql)

    def submit(self, scenario: Scenario, run_id: str):
        self.calls.append(("submit", scenario.jobs))
        self.jobs = scenario.jobs
        if self.fail:
            raise StepFailed(self.fail)

    def ledger(self, run_id):
        return {
            "first_request_at": 1_000.0, "last_answer_at": 1_147.0, "calls": 1,
            "largest_call": self.jobs, "accepted": self.jobs, "rejected": 0, "duplicate": 0,
            "first_job_id": "9cf8765e-c7f3-5c08-a826-4ba570a4827b", "group": "g",
        }  # fmt: skip

    def cancel(self, run_id, target):
        self.calls.append(("cancel", target[0]))
        return 0.4 if target[0] == "--job" else 31.0

    def sql(self, query):
        # Read before the submit, after it and at the end: 2 more rows per job at each read.
        events = 2 * self.jobs * self.reads
        self.reads += 1
        return f"{self.jobs * min(self.reads, 1)}|{events}"


def live(zero_gauges=True):
    cluster = Cluster()

    def instant(expr):
        if "dsy_workflow_history_events" in expr:
            return [{"metric": {}, "value": [0, "5000" if "events_sum" in expr else "1000"]}]
        if "approximate_backlog_age" in expr:
            return [{"metric": {}, "value": [0, "140"]}]
        return [{"metric": {}, "value": [0, "0" if zero_gauges else "3"]}]

    out = cluster.live()
    out.instant = instant
    return out


def sweep(tmp_path, plane, env=None):
    return sweep_controlplane(
        ctx(tmp_path),
        live(),
        fetch,
        plane=plane.plane(),
        env=env or {"DSY_CONTROLPLANE_SIZES": "n1000"},
    )


def test_the_batch_is_accepted_then_one_job_and_the_whole_batch_are_cancelled_at_depth(tmp_path):
    plane = FakePlane()
    raw = sweep(tmp_path, plane)
    assert plane.calls == [("submit", 1000), ("cancel", "--job"), ("cancel", "--group")]
    assert raw["steps"][0]["reconcile"] == CLEAN


def test_the_report_measures_accept_time_control_delay_and_event_rows_per_job(tmp_path):
    raw = sweep(tmp_path, FakePlane(), {"DSY_CONTROLPLANE_SIZES": "n100000"})
    by_name = {m.name: m.p50 for m in measure_controlplane(raw)}
    assert by_name["n100000_accept_s"] == 147.0
    assert by_name["n100000_largest_call_entries"] == 100_000
    assert by_name["n100000_control_single_job_s"] == 0.4
    assert by_name["n100000_control_batch_s"] == 31.0
    assert by_name["n100000_event_rows_per_job"] == 4.0
    assert by_name["n100000_history_events_per_workflow"] == 5.0
    assert by_name["n100000_backlog_age_s"] == 140.0
    assert by_name["n100000_ledger_oldest_accepted_s"] > 0


def test_the_accept_time_is_printed_beside_the_load_cli_evidence(tmp_path):
    raw = sweep(tmp_path, FakePlane(), {"DSY_CONTROLPLANE_SIZES": "n100000"})
    report = SimpleNamespace()
    text = "\n".join(detail(report, raw))
    assert LOAD_CLI_ACCEPT_S == (145.3, 149.2)
    assert "145.3 s and 149.2 s" in text and "| 100,000 | 147.0 |" in text


def test_a_size_outside_the_selection_is_recorded_as_not_run_with_its_jobs(tmp_path):
    raw = sweep(tmp_path, FakePlane())
    assert [(n["point"], n["jobs"]) for n in raw["not_run"]] == [
        ("n10000", 10000),
        ("n100000", 100000),
    ]
    assert "DSY_CONTROLPLANE_SIZES" in raw["not_run"][0]["reason"]


@pytest.mark.parametrize("klass", ["lost", "duplicated", "unknown"])
def test_a_batch_with_a_lost_duplicated_or_unknown_job_is_a_failure_report(tmp_path, klass):
    raw = sweep(tmp_path, FakePlane({**CLEAN, klass: 1}))
    broken = invariants(raw)
    assert (broken.no_job_lost, broken.no_job_doubled) == {
        "lost": (False, True),
        "unknown": (False, True),
        "duplicated": (True, False),
    }[klass]


def test_a_batch_the_load_tool_could_not_submit_is_a_failure_and_is_kept(tmp_path):
    raw = sweep(tmp_path, FakePlane(fail="dsy-load run exited 4"))
    assert raw["steps"][0]["failed"] == "dsy-load run exited 4"
    assert invariants(raw).no_job_lost is False
    assert measure_controlplane(raw) == []


def test_the_cluster_is_quiet_when_admission_and_the_outbox_hold_nothing():
    assert quiet(live()) == {"passed": True, "findings": []}


def test_a_gauge_that_stays_above_zero_is_named_when_the_wait_runs_out(monkeypatch):
    monkeypatch.setattr(controlplane, "QUIET_WAIT_S", 60.0)
    found = quiet(live(zero_gauges=False))
    assert found["passed"] is False and "live jobs: 3" in found["findings"]


def test_the_real_plane_submits_cancels_and_drains_a_batch_through_the_api(tmp_path, monkeypatch):
    """The seams against the load tool's own fake API: the ledger gives the call size, the cancel
    ends every job as stopped and the reconcile shows no lost, duplicated or unknown job."""
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))
    scenario = Scenario.model_validate(
        {
            "schema": "urn:dsy:schema:load:1.0", "name": "cp", "seed": 1,
            "tenants": [{"name": "acme", "shape": "echo"}],
            "shapes": [{"name": "echo", "aggregate": "digest_list"}],
            "arrival": {"kind": "burst"}, "jobs": 6,
            # Off, so the plane reaches for no cluster's Prometheus or Grafana.
            "observers": {"prometheus": {"mode": "off"}, "grafana": {"mode": "off"}},
        }
    )  # fmt: skip
    with FakeApi() as api:
        plane = real_plane(tmp_path, api.dispatch_endpoint, api.control_endpoint)
        plane.submit(scenario, "cp-run")
        shown = plane.ledger("cp-run")
        assert (shown["accepted"], shown["largest_call"], shown["calls"]) == (6, 6, 1)
        assert plane.cancel("cp-run", ["--group", shown["group"]]) >= 0
        counts = plane.drain("cp-run")
    assert counts["lost"] == counts["duplicated"] == counts["unknown"] == 0
