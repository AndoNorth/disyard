"""Intent: the evidence of a soak run becomes a result that `contracts/baseline/check.sh --as soak`
accepts, with a verdict for each of the 15 criteria and an abort for one whose evidence is missing
or unreadable (spec 24, Q.1), and it can be recomputed from the saved evidence alone.

The live export (spec 24, Q.2) runs every 6 h and at the end of a run, so no gap between two exports
reaches the 24 h retention of Temporal. Each export reads every criterion's evidence from the
cluster into a folder outside the repository, with a manifest naming each item, its size and the
time range it covers, and the export alone recomputes the same verdicts. A read that fails is the
named gap of the criteria it feeds. The live reads run against a fake cluster: Prometheus answers,
event rows, Temporal, and the loadgen fake API with real ledgers and a real `dsy-load reconcile`."""

import hashlib
import json
import re
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from dsy_broker.tenancy import load as load_tenancy
from dsy_characterize.harness import preflight
from dsy_characterize.model import Host
from dsy_characterize.report.layout import RunFolder
from dsy_characterize.soak import abort, export, runner
from dsy_characterize.soak import timetable as tt
from dsy_loadgen.control import ledger_jobs
from dsy_loadgen.http import stream
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.models import CallLine, EntryLine, RequestLine, RunLine, Scenario
from dsy_loadgen.reconcile import Reads
from dsy_loadgen.shapes import expected_job_summary
from dsy_loadgen.testing import FakeApi
from dsy_loadgen.verify import seed_of, shape_of

ROOT = Path(__file__).resolve().parents[4]
HEADER = export.Header(
    run_id="2026-12-11-soak-aaaaaaaa-shakedown",
    day=date(2026, 12, 11),
    git_sha="a" * 40,
    preset="soak",
    host_class="wsl-8c-20g",
    rehearsal=True,
    duration_s=1800,
)


def document(evidence, abort=(), explained=False):
    outcomes, gaps = export.compute(evidence)
    return export.result_document(HEADER, outcomes, [*abort, *gaps], explained), gaps


def accepted(tmp_path, check_baseline, doc):
    path = tmp_path / "soak-result.json"
    path.write_text(json.dumps(doc))
    done = check_baseline(path, "soak")
    assert done.returncode == 0, done.stderr


def test_the_fifteen_passing_fixtures_give_a_result_that_passes_the_contract(
    tmp_path, check_baseline, recorded
):
    doc, gaps = document(recorded.passing())
    assert gaps == []
    assert set(export.verdicts(doc).values()) == {"pass"}
    assert list(doc["criteria"]) == [f"C{n}" for n in range(1, 16)]
    accepted(tmp_path, check_baseline, doc)


def test_a_criterion_with_no_evidence_is_an_abort_named_in_the_abort_evidence(
    tmp_path, check_baseline, recorded
):
    evidence = recorded.passing()
    del evidence["C5"]
    doc, gaps = document(evidence)
    assert export.verdicts(doc)["C5"] == "abort"
    assert doc["abort"] == {
        "cause": "infrastructure",
        "evidence": ["C5: no evidence was collected"],
    }
    accepted(tmp_path, check_baseline, doc)


def test_evidence_a_criterion_cannot_read_is_an_abort_and_not_a_crash(
    tmp_path, check_baseline, recorded
):
    evidence = recorded.passing()
    evidence["C1"] = {"reconcile": {}}
    doc, gaps = document(evidence)
    assert export.verdicts(doc)["C1"] == "abort"
    assert gaps[0].startswith("C1: evidence unreadable (KeyError")
    accepted(tmp_path, check_baseline, doc)


@pytest.mark.parametrize(("explained", "triage"), [(False, "defect"), (True, "explained")])
def test_a_failed_criterion_is_a_defect_unless_the_run_has_an_explanation(
    tmp_path, check_baseline, explained, triage, recorded
):
    evidence = recorded.passing() | {"C1": recorded("c01_fail")}
    doc, _ = document(evidence, explained=explained)
    assert doc["criteria"]["C1"]["verdict"] == "fail"
    assert doc["criteria"]["C1"]["triage"] == triage
    assert doc["criteria"]["C2"]["triage"] == "none"
    accepted(tmp_path, check_baseline, doc)


def test_the_bound_and_direction_of_each_criterion_are_the_contracts(tmp_path, recorded):
    doc, _ = document(recorded.passing())
    assert (doc["criteria"]["C5"]["direction"], doc["criteria"]["C5"]["bound"]) == ("max", 1.2)
    assert (doc["criteria"]["C12"]["direction"], doc["criteria"]["C12"]["bound"]) == ("min", 0.9)


def test_saved_evidence_recomputes_the_same_result_with_no_cluster(tmp_path, recorded):
    export.write_evidence(tmp_path, recorded.passing())
    assert export.FileSource(tmp_path).collect() == export.Collection(recorded.passing())
    assert export.FileSource(tmp_path / "nowhere").collect() == export.Collection({})


def test_the_write_up_lists_every_criterion_and_the_timetable_entry(tmp_path, recorded):
    doc, _ = document(recorded.passing())
    entries = {"entries": [{"at_s": 900, "ends_at_s": 1000, "scenario": "node_loss", "seed": 3}]}
    text = export.render(doc, entries, ["a note"])
    assert all(f"| C{n} | pass |" in text for n in range(1, 16))
    assert "| 900 | 1000 | node_loss | 3 |" in text
    assert "- a note" in text
    assert "rehearsal: true" in text


def test_recompute_rewrites_a_run_folder_from_its_evidence(tmp_path, recorded):
    evidence = recorded.passing()
    del evidence["C9"]
    export.write_evidence(tmp_path, evidence)
    doc, _ = document(recorded.passing())
    (tmp_path / "soak-result.json").write_text(json.dumps(doc))
    (tmp_path / "timetable.json").write_text(json.dumps({"entries": []}))
    assert runner.recompute(tmp_path) == runner.ABORTED
    again = json.loads((tmp_path / "soak-result.json").read_text())
    assert export.verdicts(again)["C9"] == "abort"
    assert "| C9 | abort |" in (tmp_path / "soak-result.md").read_text()


# The schedule of the exports.

DAY = 24 * 3600
FULL_RUN = 72 * 3600


def test_temporal_keeps_its_data_shortest_of_the_stores_a_criterion_reads():
    assert export.shortest_retention() == ("temporal", preflight.read_retention()["temporal"])
    assert export.shortest_retention()[1] == DAY


def test_an_export_every_6_hours_leaves_no_gap_of_a_72_hour_run_as_long_as_that_retention():
    times = export.schedule(FULL_RUN)
    gaps = [later - earlier for earlier, later in zip([0, *times], times, strict=False)]
    assert times[-1] == FULL_RUN
    assert gaps == [6 * 3600] * 12
    assert max(gaps) < export.shortest_retention()[1]


@pytest.mark.parametrize("hours", [24, 25])
def test_an_interval_not_shorter_than_the_24_hour_temporal_retention_is_refused(hours):
    with pytest.raises(export.ExportError, match="not shorter than the 24 h retention of temporal"):
        export.schedule(FULL_RUN, hours * 3600)


# The live export against a fake cluster.

HOUR = 3600
START = 1_797_000_000.0
LENGTH = HOUR
STEP = export.STEP_S
RUN = "2026-12-11-soak-aaaaaaaa-shakedown"
PRESETS = ROOT / "packages/loadgen/src/dsy_loadgen/presets"
STEADY, LONG, UNSTARTED = "soak-steady", "soak-long-30m", "soak-flood"
TEMPLATE = {"schema": "urn:dsy:schema:job:1.0", "tasks": {}}
TS = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
TABLE = tt.generate(5, LENGTH, True)


def test_the_fake_hour_holds_the_disruptions_its_answers_are_shaped_for():
    assert [(e["at_s"], e["scenario"], e["ends_at_s"]) for e in TABLE.as_document()["entries"]] == [
        (900, "engine_appdb_long", 1065),
        (1800, "rollout_workflow_worker", 1875),
        (2700, "rollout_pool_worker", 2755),
    ]
    assert TABLE.as_document()["run"]["max_load_window"] == {"start_s": 2000, "end_s": 2300}


def every(value):
    return lambda t: value


# Each needle answers the first query that holds it, each series a function of the seconds since
# the start that is None where the series has no sample. The disruptions of the hour restart appdb
# and replace the pods of the workflow and pool workers, a critical alert fires inside the appdb
# disruption, which its catalogue entry allows, and the watchdog fires throughout.
SERIES = [
    ('alertname="DsyWatchdog"', [({}, every(1))]),
    (
        "ALERTS{",
        [
            ({"alertname": "DsyWatchdog", "severity": "none"}, every(1)),
            (
                {"alertname": "DsyHeartbeatTimeoutStorm", "severity": "critical"},
                lambda t: 1 if 960 <= t <= 1080 else None,
            ),
        ],
    ),
    (
        "container_memory_working_set_bytes",
        [
            ({"pod": "temporal-frontend-7d9f8b6c5d-x2k4m"}, lambda t: 3.1e8 + 1000 * (t % 600)),
            ({"pod": "workflow-worker-6f8d9c7b5d-h4j5k"}, lambda t: 2e8 if t < 1820 else None),
            ({"pod": "workflow-worker-7b9c6d5f8d-m4n6p"}, lambda t: 2e8 if t >= 1820 else None),
            ({"pod": "node-reader-x7k2p"}, every(5e7)),
        ],
    ),
    ("last_terminated_reason", []),
    (
        "restarts_total",
        [
            ({"pod": "appdb-0"}, lambda t: 1 if t == 960 else 0),
            ({"pod": "placement-6c9d7b8f4b-q7w2z"}, every(0)),
        ],
    ),
    (
        "dsy_admission_live_jobs",
        [({"job_class": "short"}, every(40)), ({"job_class": "long"}, every(3))],
    ),
    ("dsy_admission_paused_jobs", [({"job_class": "long"}, every(0))]),
    ("dsy_admission_cap_jobs", [({}, every(1000))]),
    ("approximate_backlog_age_seconds", [({}, every(12))]),
    ("dsy_worker_tasks_total", [({}, every(25))]),
    ("(up)", [({"job": "dispatch-api"}, every(1)), ({"job": "kube-state-metrics"}, every(1))]),
    ("kubelet_volume_stats", [({"persistentvolumeclaim": "data-appdb-0"}, every(0.31))]),
    ("dsy_workflow_jobs_total", [({}, every(27))]),
    ("dsy_state_database_size_bytes", [({}, lambda t: 5e8 + 1000 * t)]),
]
DEAD = {"reason": "schema_invalid", "queue": "dsy.tasks"}
INSTANT = [
    # Two dead letters from before the run, and none during it.
    ("dead_letter_total", [(DEAD, lambda at: 2)]),
    ("last_terminated_reason", []),
    (
        "kube_pod_created",
        [
            ({"pod": "appdb-0", "uid": "u1"}, lambda at: START - 86400),
            ({"pod": "workflow-worker-7b9c6d5f8d-m4n6p", "uid": "u2"}, lambda at: START + 1820),
            ({"pod": "simulate-worker-5f7d8c9b6d-k2x8p", "uid": "u3"}, lambda at: START + 2720),
            ({"pod": "compile-worker-6d8f7c9b5d-p4q7r", "uid": "u4"}, lambda at: START + 2730),
        ],
    ),
    ("approximate_backlog_age_seconds", [({}, lambda at: 30)]),
    ("dsy_admission_wait_seconds", [({}, lambda at: 1.5)]),
    ("dsy_placement_place_seconds", [({}, lambda at: 0.4)]),
    ("dsy_state_artifact_failures", [({}, lambda at: 0)]),
]


class Prometheus:
    def __init__(self, started=START):
        self.started = started
        self.series_answers = list(SERIES)
        self.instant_answers = list(INSTANT)

    def series(self, expr, start, end, step):
        lines = next(lines for needle, lines in self.series_answers if needle in expr)
        answer = []
        for labels, value in lines:
            values = [
                [float(t), str(v)]
                for t in range(round(start), round(end) + 1, step)
                if (v := value(t - self.started)) is not None
            ]
            if values:
                answer.append({"metric": labels, "values": values})
        return answer

    def instant(self, expr):
        lines = next(lines for needle, lines in self.instant_answers if needle in expr)
        at = float(re.findall(r"@ (\d+)", expr)[-1]) if "@" in expr else self.started + LENGTH
        return [{"metric": labels, "value": [at, str(value(at))]} for labels, value in lines]


ADMISSIONS = [
    {
        "job_id": "6f1c2d5e-8a41-4c0b-9a57-2b0d8e3f4a11",
        "tenant": "steady",
        "priority_class": "standard",
        "accepted_s": 1500.25,
        "admitted_s": 2290.5,
    },
    {
        "job_id": "a93b7c10-52de-4f68-b1a4-7e6d0c9f2b35",
        "tenant": "acme",
        "priority_class": "bulk",
        "accepted_s": 700.0,
        "admitted_s": None,
    },
]


class AppDb:
    """The event rows: no job completed twice, the times of each long job, and one build of each
    compile key."""

    def __init__(self, times):
        self.times = times

    def __call__(self, query):
        if "distinct on (event_id)" in query:
            return []
        if "window_admissions" in query or "accepted_job" in query:
            return ADMISSIONS
        if "json_build_object" in query:
            return self.times[re.search(r"job_id = '([0-9a-f-]{36})'", query)[1]]
        if "md5(" in query:
            return {"5d41402abc4b2a76b9719d911017c592": 1, "7d793037a0760186574b0282f2f435e7": 1}
        raise AssertionError(f"no answer for {query}")


class Temporal:
    def __init__(self):
        self.queries, self.histories = [], []

    def workflows(self, query):
        self.queries.append(query)
        return [
            {"workflow_id": "job-x", "run_id": "r1", "type": "JobWorkflow", "status": "COMPLETED"}
        ]

    def history(self, job_id):
        self.histories.append(job_id)
        return [{"eventId": "1", "eventType": "EVENT_TYPE_WORKFLOW_EXECUTION_STARTED"}]


def write_ledger(api, preset, count):
    """Submits `count` jobs of a soak preset to the fake API, writes the ledger `dsy-load run`
    would have, and has each job succeed with the summary its seed gives."""
    document = yaml.safe_load((PRESETS / f"{preset}.yaml").read_text())
    scenario = Scenario.model_validate(document)
    run_id = export.ledger_id(RUN, preset)
    directory = RunDir(run_id).create()
    sha = directory.write_scenario(document)
    tenant = scenario.tenants[0]
    key = f"{run_id}-0"
    body = [json.dumps({"batch_key": key, "template": TEMPLATE}).encode() + b"\n"]
    body += [
        json.dumps({"index": i, "seed": i, "parameters": {}}).encode() + b"\n" for i in range(count)
    ]
    answers = stream(f"{api.dispatch_url}/v1/tenants/{tenant.name}/batches", body)
    lines = [
        RunLine(
            kind="run", ts=TS, run_id=run_id, scenario=scenario.name, scenario_sha256=sha,
            templates=["a" * 64], seed=scenario.seed, api_contract=3,
            endpoint=api.dispatch_endpoint, started=TS,
        ),
        RequestLine(
            kind="request", ts=TS, run_id=run_id, call_id="c0", group="g", call_index=0,
            batch_key=key, tenant=tenant.name, entries=count, first_index=0,
            last_index=count - 1, job_base=0, template_sha256="a" * 64,
            priority_class="standard", job_class=tenant.job_class, planned_at=0, sent_at=0,
        ),
        *[
            EntryLine(
                kind="entry", ts=TS, run_id=run_id, call_id="c0", batch_key=key,
                index=a["index"], key=f"{key}/{a['index']}", job_id=a["job_id"],
                outcome=a["outcome"],
            )
            for a in answers
            if "index" in a
        ],
        CallLine(kind="call", ts=TS, run_id=run_id, call_id="c0", outcome="answered"),
    ]  # fmt: skip
    with directory.ledger.open("w") as out:
        for line in lines:
            out.write(line.model_dump_json(exclude_none=True) + "\n")
    jobs = ledger_jobs(lines)
    for job in jobs:
        summary = expected_job_summary(
            shape_of(scenario, job.tenant), seed_of(scenario.seed, job.number)
        )
        api.set_status(job.tenant, job.job_id, "succeeded")
        api.set_results(
            job.tenant, job.job_id, {"summary": json.dumps(summary).encode()}, kind="summary"
        )
    return directory, jobs


RESUMED = "s3://dsy-checkpoints/steady/b/j/1/t/r1a1/1/checkpoint.json"
STORED = {RESUMED: START + 2600}


def long_job_times(jobs):
    """The first long job runs across the pool rollout at 2700 s and its next attempt, requested at
    2760 s, resumes from the checkpoint the store took at 2600 s; the others end before it."""
    first, *rest = jobs
    times = {
        first.job_id: {
            "started": START + 2000,
            "ended": START + 3500,
            "requests": [
                {"at": START + 2000, "resume_uri": None},
                {"at": START + 2760, "resume_uri": RESUMED},
            ],
        }
    }
    for job in rest:
        times[job.job_id] = {
            "started": START + 2000,
            "ended": START + 2650,
            "requests": [{"at": START + 2000, "resume_uri": None}],
        }
    return times


PAUSE = {
    "admitted_ahead": [],
    "class": "long",
    "job_id": "long-1",
    "paused_at_s": 1000,
    "resume_requested_at_s": 1500,
    "resumed_at_s": 1590,
    "slot_released_at_s": 1030,
}


def pod(pod_name, namespace, uid, **labels):
    return {
        "metadata": {
            "name": pod_name,
            "namespace": namespace,
            "uid": uid,
            "labels": {f"app.kubernetes.io/{k}": v for k, v in labels.items()},
        },
        "status": {},
    }


# Temporal's chart names a component by its part, the workflow worker's pod is replaced by the
# rollout at 1820 s, the schema job of Temporal's chart completed before the run, and the node
# readers are the monitor's own.
FRONTEND = pod(
    "temporal-frontend-7d9f8b6c5d-x2k4m", "dsy-infra", "u-fe", name="temporal", component="frontend"
)
FLOW = pod("workflow-worker-6f8d9c7b5d-h4j5k", "dsy-control", "u-wf1", name="workflow-worker")
ROLLED = pod("workflow-worker-7b9c6d5f8d-m4n6p", "dsy-control", "u-wf2", name="workflow-worker")
SCHEMA = pod(
    "temporal-schema-1-8-0-1-q8z4t", "dsy-infra", "u-sch", name="temporal", component="database"
)
READER = pod("node-reader-x7k2p", "dsy-node-reader", "u-nr", name="node-reader")


def pods_at(t):
    return [FRONTEND, FLOW if t < 1820 else ROLLED, SCHEMA, READER]


def watch(folder, events=lambda t: {}):
    """Runs the soak's monitor over the fake hour, once a minute, as the runner does: it keeps its
    readings of the host and of each component in the run folder."""
    clock = iter(range(0, LENGTH + 1, STEP))
    t = 0

    def host():
        nonlocal t
        t = next(clock)
        volumes = {"nodes": 40, "stores": 31, "evidence": 40}
        return abort.HostReading(t, START + t, 8000.0, volumes, "1@1", True)

    monitor = abort.Monitor(
        RunFolder(folder.parent, folder.name),
        host,
        read_pods=lambda: pods_at(t),
        read_events=lambda: ({"u-fe": 0, "u-wf1": 0, "u-wf2": 0} | events(t), []),
    )
    for _ in range(0, LENGTH + 1, STEP):
        monitor()


@pytest.fixture
def cluster(tmp_path, monkeypatch):
    """A run folder, the ledgers of the steady and 30-minute loads the run started, and readers of
    a fake cluster in which the run went well."""
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "dsy-load"))
    with FakeApi(tenants=("steady", "long")) as api:
        c = SimpleNamespace(api=api, folder=tmp_path / RUN)
        c.folder.mkdir()
        c.steady, c.steady_jobs = write_ledger(api, STEADY, 6)
        c.long, c.long_jobs = write_ledger(api, LONG, 3)
        c.prometheus, c.temporal = Prometheus(), Temporal()
        c.appdb = AppDb(long_job_times(c.long_jobs))
        reads = Reads(api.dispatch_url, api.control_url)
        c.readers = export.Readers(
            series=lambda *query: c.prometheus.series(*query),
            instant=lambda expr: c.prometheus.instant(expr),
            sql=lambda query: c.appdb(query),
            reconcile=lambda run_id, root: runner.reconcile_copy(
                run_id, root, api.control_endpoint
            ),
            ledgers=tmp_path / "dsy-load",
            job=reads.job,
            read_object=api.store.get,
            stored_at=STORED.__getitem__,
            workflows=lambda query: c.temporal.workflows(query),
            history=lambda job_id: c.temporal.history(job_id),
            pods=lambda: pods_at(LENGTH),
            scratch=lambda: {"bucket": "dsy-scratch-expiry", "objects": ["probe"]},
        )
        c.source = export.LiveSource(c.folder, lambda: export.readers_of(c.readers))
        watch(c.folder)
        yield c


def record(upto=LENGTH, final=True, **changes):
    entries = TABLE.as_document()["entries"]
    fields = dict(
        run_name=RUN,
        started=START,
        upto_s=upto,
        length_s=LENGTH,
        rehearsal=True,
        git_sha="a" * 40,
        timetable=TABLE.as_document(),
        ran=[e for e in entries if e["at_s"] <= upto],
        ledgers=[export.ledger_id(RUN, p) for p in (STEADY, LONG, UNSTARTED)],
        slots={"compile-worker": 2, "simulate-worker": 1},
        pause=PAUSE,
        notes=["scratch bucket at hour 27: present"],
        final=final,
    )
    return export.RunRecord(**(fields | changes))


def outcomes_of(collection):
    outcomes, gaps = export.compute(collection.evidence, collection.gaps)
    return {n: (o.verdict, o.value) for n, o in outcomes.items() if o}, gaps


def test_a_live_export_reads_all_15_criteria_from_a_healthy_run_and_each_passes(
    cluster, tmp_path, check_baseline
):
    collection = cluster.source.collect(record())
    assert collection.gaps == {}
    outcomes, gaps = export.compute(collection.evidence, collection.gaps)
    assert gaps == []
    assert {n: o.verdict for n, o in outcomes.items()} == {f"C{n}": "pass" for n in range(1, 16)}
    doc = export.result_document(HEADER, outcomes, gaps, explained=False)
    accepted(tmp_path, check_baseline, doc)


def test_the_export_reads_what_the_run_did(cluster):
    evidence = cluster.source.collect(record()).evidence
    assert evidence["C1"]["reconcile"]["counts"]["completed"] == 9
    jobs = [*cluster.steady_jobs, *cluster.long_jobs]
    assert sorted(v["job_id"] for v in evidence["C3"]["verify"]) == sorted(j.job_id for j in jobs)
    assert evidence["C4"]["dead_letters"] == {"schema_invalid": 0}
    assert [(c["kind"], c["component"], c["t_s"]) for c in evidence["C6"]["changes"]] == [
        ("restart", "appdb", 960),
        ("pod_uid", "workflow-worker", 1820),
        ("pod_uid", "simulate-worker", 2720),
        ("pod_uid", "compile-worker", 2730),
    ]
    c5 = evidence["C5"]
    assert sorted(c5["components"]) == ["temporal-frontend", "workflow-worker"]
    assert c5["unmeasured"] == ["temporal-database"]
    flow = c5["components"]["workflow-worker"]
    assert [t for t, _ in flow["memory_bytes"]] == list(range(0, LENGTH + 1, STEP))
    assert flow["memory_events_max"][0] == [0, 0] and flow["memory_events_max"][-1] == [LENGTH, 0]
    assert [(a["name"], a["start_s"], a["end_s"]) for a in evidence["C10"]["alerts"]] == [
        ("DsyWatchdog", 0, LENGTH),
        ("DsyHeartbeatTimeoutStorm", 960, 1080),
    ]
    long = cluster.long_jobs[0]
    assert [
        (j["job_id"], j["disrupted_at_s"], j["resumed_from"]) for j in evidence["C13"]["jobs"]
    ] == [(long.job_id, 2700, {"requested_at_s": 2760, "stored_at_s": 2600})]
    assert evidence["C13"]["interval_s"] == 600
    assert evidence["C13"]["heartbeat_s"] == 10
    assert evidence["C15"] == {
        "slots": 2,
        "builds": {"5d41402abc4b2a76b9719d911017c592": 1, "7d793037a0760186574b0282f2f435e7": 1},
        "hash_failures": 0,
    }


def test_the_export_keeps_the_window_admission_times_beside_the_c2_events(cluster):
    """Intent: C8 reads the longest wait of each class from the event store, so the export holds
    the accept and admit times of each job of the max-load window in its sql folder."""
    collection = cluster.source.collect(record())
    assert collection.evidence["C8"]["window_admissions"] == {
        "start_s": 2000,
        "end_s": 2300,
        "jobs": ADMISSIONS,
    }
    export_folder = cluster.folder / "exports" / "003600s" / "sql"
    saved = json.loads((export_folder / "c08-window-admissions.json").read_text())
    assert saved["result"] == ADMISSIONS
    assert (export_folder / "c02-events.json").exists()
    assert f"to_timestamp({START + 2300:.3f})" in saved["query"]
    assert f"to_timestamp({START + 2000:.3f})" in saved["query"]


def test_c5_names_the_components_as_the_monitor_does(cluster):
    shutil.rmtree(cluster.folder / "monitor")
    watch(cluster.folder, events=lambda t: {"u-fe": 3} if t >= 2400 else {})
    components = cluster.source.collect(record()).evidence["C5"]["components"]
    rises = {
        name: [t for t, n in parts["memory_events_max"] if n == 3][:1]
        for name, parts in components.items()
    }
    assert rises == {"temporal-frontend": [2400], "workflow-worker": []}


def test_an_oom_kill_of_a_pod_replaced_since_fails_c5_naming_its_component(cluster):
    cluster.prometheus.series_answers.insert(
        0,
        (
            "last_terminated_reason",
            [
                (
                    {"pod": "workflow-worker-6f8d9c7b5d-h4j5k"},
                    lambda t: 1 if 1500 <= t < 1820 else None,
                )
            ],
        ),
    )
    outcomes, _ = export.compute(cluster.source.collect(record()).evidence)
    assert outcomes["C5"].verdict == "fail"
    assert "OOMKilled workflow-worker" in outcomes["C5"].detail


def test_with_no_kubelet_volume_gauge_c11_reads_the_stores_volume_the_monitor_read(cluster):
    cluster.prometheus.series_answers.insert(0, ("kubelet_volume_stats", []))
    evidence = cluster.source.collect(record()).evidence
    assert evidence["C11"]["volumes"] == {"stores": [[t, 0.31] for t in range(0, LENGTH + 1, STEP)]}


def test_the_manifest_names_every_file_of_the_export_with_its_size_and_time_range(cluster):
    cluster.source.collect(record())
    folder = cluster.folder / "exports" / "003600s"
    manifest = json.loads((folder / "manifest.json").read_text())
    items = {i["path"]: i for i in manifest["items"]}
    assert len(items) == len(manifest["items"])
    files = {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()} - {
        "manifest.json"
    }
    assert set(items) == files
    for path, item in items.items():
        assert item["bytes"] == (folder / path).stat().st_size, path
    series = {p: i for p, i in items.items() if i["kind"] == "series"}
    assert "series/c09-backlog-age.json" in series
    for path, item in series.items():
        kept = json.loads((folder / path).read_text())
        assert (kept["start"], kept["end"]) == (START + item["from_s"], START + item["to_s"])
        assert kept["query"] == item["query"]
    memory = series["series/c05-memory.json"]
    assert (memory["from_s"], memory["to_s"]) == (0, LENGTH)
    for path in ("monitor/components.jsonl", "monitor/host.jsonl"):
        assert (items[path]["kind"], items[path]["from_s"], items[path]["to_s"]) == (
            "monitor",
            0,
            LENGTH,
        )
    assert items["kube/pods.json"]["kind"] == "pods"
    assert manifest["run"] == RUN and manifest["final"] is True
    assert manifest["gaps"] == {} and manifest["missing"] == {}


def test_the_export_alone_recomputes_the_same_verdicts_c1_included(cluster):
    live = cluster.source.collect(record())
    saved = export.FileSource(cluster.folder).collect()
    assert saved == live
    assert outcomes_of(saved) == outcomes_of(live)
    folder = cluster.folder / "exports" / "003600s"
    assert outcomes_of(export.FileSource(folder).collect()) == outcomes_of(live)
    reconciled = [
        json.loads((folder / "ledgers" / export.ledger_id(RUN, p) / "reconcile.json").read_text())
        for p in (STEADY, LONG)
    ]
    assert (
        sum(r["counts"]["completed"] for r in reconciled)
        == live.evidence["C1"]["reconcile"]["counts"]["completed"]
    )


def test_reconcile_reads_a_copy_and_leaves_the_ledger_of_the_load_as_it_was(cluster):
    before = cluster.steady.ledger.read_bytes()
    cluster.source.collect(record())
    assert cluster.steady.ledger.read_bytes() == before
    assert not (cluster.steady.path / "reconcile.json").exists()
    copy = cluster.folder / "exports" / "003600s" / "ledgers" / export.ledger_id(RUN, STEADY)
    assert len(read(copy / "ledger.jsonl")[0]) > len(read(cluster.steady.ledger)[0])


def test_a_summary_that_differs_from_what_its_seed_gives_fails_c3_naming_the_job(cluster):
    job = cluster.steady_jobs[2]
    wrong = {"digests": [{"task": "c0-sim", "digest": "0" * 64}]}
    cluster.api.set_results(
        job.tenant, job.job_id, {"summary": json.dumps(wrong).encode()}, kind="summary"
    )
    outcomes, _ = export.compute(cluster.source.collect(record()).evidence)
    assert outcomes["C3"].verdict == "fail"
    assert outcomes["C3"].detail == (f"{job.job_id} c0-sim",)


def test_a_restart_that_no_disruption_covers_fails_c6_naming_its_workload(cluster):
    cluster.prometheus.series_answers.insert(
        0,
        (
            "restarts_total",
            [({"pod": "placement-6c9d7b8f4b-q7w2z"}, lambda t: 1 if t == 300 else 0)],
        ),
    )
    outcomes, _ = export.compute(cluster.source.collect(record()).evidence)
    assert outcomes["C6"].verdict == "fail"
    assert outcomes["C6"].detail == ("restart placement at 300",)


@pytest.mark.parametrize(
    ("pod", "name"),
    [
        ("simulate-worker-5f7d8c9b6d-k2x8p", "simulate-worker"),
        ("temporal-frontend-58c9f7d6b-x2x9q", "temporal-frontend"),
        ("appdb-0", "appdb"),
        ("rabbitmq-1", "rabbitmq"),
        ("node-reader-x7k2p", "node-reader"),
    ],
)
def test_a_pod_name_maps_to_the_workload_the_timetable_names(pod, name):
    assert export.workload(pod) == name


def test_a_read_that_fails_is_the_named_gap_of_the_criteria_it_feeds_and_the_rest_compute(cluster):
    def down(*_):
        raise OSError("appdb is unreachable")

    def gone():
        raise KeyError("dsy-scratch-expiry")

    cluster.readers.sql = down
    cluster.readers.workflows = lambda query: down()
    cluster.readers.scratch = gone
    collection = cluster.source.collect(record())
    assert collection.gaps == {
        name: "OSError: appdb is unreachable" for name in ("C2", "C8", "C13", "C15")
    }
    outcomes, gaps = export.compute(collection.evidence, collection.gaps)
    assert gaps == [
        f"{n}: no evidence was collected: OSError: appdb is unreachable"
        for n in ("C2", "C8", "C13", "C15")
    ]
    assert sum(o is not None for o in outcomes.values()) == 11
    folder = cluster.folder / "exports" / "003600s"
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["missing"] == {"temporal/workflows.json": "OSError: appdb is unreachable"}
    snapshot = json.loads((folder / "snapshot.json").read_text())
    assert snapshot["scratch_bucket"]["objects"] == {"error": "KeyError: 'dsy-scratch-expiry'"}
    assert export.FileSource(cluster.folder).collect().gaps == collection.gaps


def test_a_rehearsal_runs_no_pause_and_says_so_as_the_gap_of_c14(cluster):
    collection = cluster.source.collect(record(pause=None))
    assert collection.gaps == {"C14": "no deliberate pause ran: a rehearsal runs none"}


def test_an_export_before_the_max_load_window_ends_waits_for_c8_and_writes_no_run_evidence(cluster):
    collection = cluster.source.collect(record(upto=1800, final=False))
    assert collection.gaps == {"C8": "the max-load window ends at 2300 s, after this export"}
    folder = cluster.folder / "exports" / "001800s"
    assert (folder / "evidence.json").is_file()
    readings = (folder / "monitor/components.jsonl").read_text().splitlines()
    assert json.loads(readings[-1])["t_s"] == 1800
    assert not (cluster.folder / "evidence.json").exists()


def test_each_export_lists_the_workflows_closed_since_an_hour_before_the_last_listing(cluster):
    def iso(t):
        return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    for upto in (2 * HOUR, 4 * HOUR):
        cluster.source.collect(record(upto=upto, length_s=4 * HOUR, final=upto == 4 * HOUR))
    since = [re.search(r"CloseTime >= '([^']+)'", q)[1] for q in cluster.temporal.queries]
    assert since == [iso(START), iso(START + HOUR)]
    assert cluster.temporal.histories[:3] == [j.job_id for j in cluster.long_jobs]


def test_the_snapshot_holds_the_version_and_config_of_the_run(cluster):
    cluster.source.collect(record())
    snapshot = json.loads((cluster.folder / "exports" / "003600s" / "snapshot.json").read_text())
    tenancy = load_tenancy("soak")
    assert snapshot["git_sha"] == "a" * 40
    assert (
        snapshot["versions_sha256"]
        == hashlib.sha256((ROOT / "deploy/versions.yaml").read_bytes()).hexdigest()
    )
    assert snapshot["slots"] == {"compile-worker": 2, "simulate-worker": 1}
    assert snapshot["caps"] == tenancy.caps.model_dump(mode="json")
    assert set(snapshot["quotas"]) == set(tenancy.tenants)
    assert snapshot["scratch_bucket"] == {
        "observed": ["scratch bucket at hour 27: present"],
        "objects": {"bucket": "dsy-scratch-expiry", "objects": ["probe"]},
    }


def test_soak_export_writes_the_last_hour_and_the_export_alone_gives_c1_the_same_verdict(
    cluster, tmp_path, monkeypatch, capsys
):
    host = Host(cpu_model="test cpu", cores=8, ram_mib=20480, kernel="6.6", wsl=True)
    monkeypatch.setenv("DSY_CHARACTERIZE_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(runner, "time", SimpleNamespace(time=lambda: START + LENGTH))
    monkeypatch.setattr(runner, "live_readers", lambda: export.readers_of(cluster.readers))
    monkeypatch.setattr(runner, "read_replicas", lambda: {"compile-worker": 2})
    monkeypatch.setattr(runner, "git_sha", lambda: "a" * 40)
    monkeypatch.setattr(preflight, "read_host", lambda: host)
    ledgers = [export.ledger_id(RUN, p) for p in (STEADY, LONG)]
    code = runner.main(["export", "--ledger", ledgers[0], "--ledger", ledgers[1]])
    folder = Path(re.search(r"^export: (.+)$", capsys.readouterr().out, re.M)[1])
    assert folder.parent == tmp_path / "data"
    live = json.loads((folder / "soak-result.json").read_text())
    assert live["criteria"]["C1"]["verdict"] == "pass"
    assert (folder / "exports" / "003600s" / "manifest.json").is_file()
    # An hour with no soak running has no monitor readings, max-load window or pause to read.
    assert code == runner.ABORTED
    assert [line.split(":")[0] for line in live["abort"]["evidence"]] == ["C5", "C8", "C14"]
    assert runner.main(["export", str(folder)]) == code
    again = json.loads((folder / "soak-result.json").read_text())
    assert again["criteria"] == live["criteria"]
