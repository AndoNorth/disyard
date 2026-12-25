"""Records the evidence fixtures of C1 to C8: `python tests/soak/fixtures/record.py`.

C1, C2 and C3 are recorded from the real components, with no cluster: `dsy-load reconcile` against
the fake API of the load tool, the event builder and row encoder of `dsy_events`, and the digest
function of the kernel that the `verify=1` recompute calls. C4 to C8 read series of a running
cluster (the broker, cAdvisor, kube-state-metrics, the cgroup, the admission and placement
histograms); until the exporter of the runner records a cluster run, those are written here in the
shape of the Prometheus HTTP API and marked `shaped` in their `provenance`.
`c05_pass_store_reclaim` is the C5 slice of a shakedown's final export, and
`c08_pass_max_load_window` and `c08_fail_end` the C8 slices of two rehearsals' final exports, each
copied from its run folder, so they are not written here.
"""

import json
import os
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import dsy_keys
from dsy_events import build_event, to_event_row
from dsy_kernel.summary import expected_summary
from dsy_loadgen.cli import main
from dsy_loadgen.http import stream
from dsy_loadgen.ledger import RunDir
from dsy_loadgen.models import CallLine, EntryLine, RequestLine, RunLine
from dsy_loadgen.testing import FakeApi

HERE = Path(__file__).parent
TS = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
SHA = "a" * 64
TEMPLATE = {"schema": "urn:dsy:schema:job:1.0", "tasks": {}}
TENANT = "steady"


def write(name: str, provenance: str, evidence: dict) -> None:
    document = {"provenance": provenance, "evidence": evidence}
    (HERE / f"{name}.json").write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")


def record_c1() -> None:
    """Two batches of three jobs through the fake API. The failing run loses one job of the first
    and gains one that no call sent in the second."""
    for name, damage in (("c01_pass", False), ("c01_fail", True)):
        with FakeApi(tenants=(TENANT,)) as api, tempfile.TemporaryDirectory() as state:
            os.environ["DSY_LOAD_STATE"] = state
            directory = RunDir(name).create()
            lines = [
                RunLine(
                    kind="run",
                    ts=TS,
                    run_id=name,
                    scenario="s",
                    scenario_sha256=SHA,
                    templates=[SHA],
                    seed=7,
                    api_contract=3,
                    endpoint=api.dispatch_endpoint,
                    started=TS,
                )
            ]
            keys = [f"s-{name}-{n}" for n in range(2)]
            for n, key in enumerate(keys):
                body = [json.dumps({"batch_key": key, "template": TEMPLATE}).encode() + b"\n"]
                body += [
                    json.dumps({"index": i, "seed": i, "parameters": {}}).encode() + b"\n"
                    for i in range(3)
                ]
                answers = stream(f"{api.dispatch_url}/v1/tenants/{TENANT}/batches", body)
                lines.append(
                    RequestLine(
                        kind="request",
                        ts=TS,
                        run_id=name,
                        call_id=f"c{n}",
                        group="g",
                        call_index=n,
                        batch_key=key,
                        tenant=TENANT,
                        entries=3,
                        first_index=0,
                        last_index=2,
                        job_base=3 * n,
                        template_sha256=SHA,
                        priority_class="standard",
                        job_class="short",
                        planned_at=0,
                        sent_at=0,
                    )
                )
                lines += [
                    EntryLine(
                        kind="entry",
                        ts=TS,
                        run_id=name,
                        call_id=f"c{n}",
                        batch_key=key,
                        index=a["index"],
                        key=f"{key}/{a['index']}",
                        job_id=a["job_id"],
                        outcome=a["outcome"],
                    )
                    for a in answers
                    if "index" in a
                ]
                lines.append(
                    CallLine(kind="call", ts=TS, run_id=name, call_id=f"c{n}", outcome="answered")
                )
                for job in api.jobs_of(TENANT, key):
                    api.set_status(TENANT, job.job_id, "succeeded")
            with directory.ledger.open("w") as out:
                for line in lines:
                    out.write(line.model_dump_json(exclude_none=True) + "\n")
            if damage:
                api.forget(TENANT, api.jobs_of(TENANT, keys[0])[1].job_id)
                api.inject(TENANT, keys[1], "written-by-another-client")
            main(["reconcile", name, "--grace", "0", "--control-endpoint", api.control_endpoint])
            result = json.loads((directory.path / "reconcile.json").read_text())
        write(
            name,
            "recorded: dsy-load reconcile against the fake API of the load tool",
            {"reconcile": result},
        )


def event(name: str, job: str, n: int, *, task=None, attempt=None) -> dict:
    built = build_event(
        name,
        source="/dsy/test",
        tenant=TENANT,
        jobid=job,
        priorityclass="standard",
        jobclass="short",
        traceparent=f"00-{'1' * 32}-{'2' * 16}-01",
        time=TS + timedelta(seconds=n),
        data={},
        taskid=task,
        attempt=attempt,
        sequence=n,
    )
    key, moment, body = to_event_row(built)
    return {
        "event_id": key,
        "event_time": moment.isoformat(),
        "type": built.type,
        "tenant": TENANT,
        "job_id": job,
        "task_id": task,
        "attempt": attempt,
        "body": body.decode(),
    }


def record_c2() -> None:
    jobs = [dsy_keys.job_id(TENANT, f"j{i}") for i in range(3)]

    def run(job: str, offset: int) -> list[dict]:
        return [
            event("job.published", job, offset),
            event("task.succeeded", job, offset + 1, task="c0-sim", attempt=1),
            event("job.succeeded", job, offset + 2),
        ]

    clean = [row for i, job in enumerate(jobs) for row in run(job, i * 10)]
    # The doubled job is completed again, and a task of another job commits on a second attempt.
    doubled = [*clean, event("job.succeeded", jobs[0], 50)]
    doubled.append(event("task.succeeded", jobs[1], 51, task="c0-sim", attempt=2))
    # A patched resume runs a compile task again, so its second commit follows the resume. The
    # failing run commits the same task a third time with no resume before it.
    job = jobs[2]
    resumed = [
        event("job.published", job, 60),
        event("task.succeeded", job, 61, task="c0-build", attempt=1),
        event("job.paused", job, 62),
        event("job.resumed", job, 63),
        event("task.succeeded", job, 64, task="c0-build", attempt=2),
        event("job.succeeded", job, 65),
    ]
    recommitted = [*resumed[:5], event("task.succeeded", job, 65, task="c0-build", attempt=3)]
    write("c02_pass", "recorded: events built and encoded by dsy_events", {"events": clean})
    write(
        "c02_pass_resumed",
        "recorded: events built and encoded by dsy_events",
        {"events": resumed},
    )
    write(
        "c02_fail_recommitted",
        "recorded: events built and encoded by dsy_events",
        {"events": recommitted},
    )
    write("c02_fail", "recorded: events built and encoded by dsy_events", {"events": doubled})


def record_c3() -> None:
    params = {"workload": "echo", "seed": 41, "args": {}}
    inputs = {"c0-sim": params, "c1-sim": {**params, "seed": 42}}
    recomputed = expected_summary("digest_list", {}, inputs)["digests"]
    job = dsy_keys.job_id(TENANT, "verified")

    def digests(rows):
        return [{"task": r["task"], "seed": r["seed"], "digest": r["digest"]} for r in rows]

    flipped = [dict(r) for r in digests(recomputed)]
    flipped[1]["digest"] = recomputed[0]["digest"]
    provenance = "recorded: dsy_kernel digests of the echo workload"
    write(
        "c03_pass",
        provenance,
        {
            "verify": [
                {"job_id": job, "recomputed": digests(recomputed), "reported": digests(recomputed)}
            ]
        },
    )
    write(
        "c03_fail",
        provenance,
        {"verify": [{"job_id": job, "recomputed": digests(recomputed), "reported": flipped}]},
    )


SHAPED = "shaped: Prometheus HTTP API series, no cluster run recorded yet"
RUN = {"start_s": 0, "end_s": 259200}
DAY = 86400


def sample(values: list[float]) -> list[list[float]]:
    """Nine samples spaced evenly over the run, one per 8 hours."""
    return [[i * DAY / 3, v] for i, v in enumerate(values)]


def record_c4() -> None:
    timetable = [
        {"at_s": 14400, "scenario": "poison_schema_invalid", "seed": 1, "ends_at_s": 15000},
        {"at_s": 28800, "scenario": "worker_crash_hard", "seed": 2, "ends_at_s": 29400},
        {"at_s": 43200, "scenario": "poison_previous_major", "seed": 3, "ends_at_s": 43800},
    ]
    write(
        "c04_pass",
        SHAPED,
        {
            "dead_letters": {"MALFORMED": 1, "UNSUPPORTED_VERSION": 1, "ADMISSION_FAILED": 0},
            "timetable": timetable,
        },
    )
    write(
        "c04_fail",
        SHAPED,
        {
            "dead_letters": {"MALFORMED": 1, "UNSUPPORTED_VERSION": 1, "ADMISSION_FAILED": 1},
            "timetable": timetable,
        },
    )


def record_c5() -> None:
    mib = 1024 * 1024
    flat = {
        "memory_bytes": sample(
            [
                400 * mib,
                410 * mib,
                405 * mib,
                408 * mib,
                403 * mib,
                407 * mib,
                409 * mib,
                404 * mib,
                406 * mib,
            ]
        ),
        "oom_killed": False,
        "memory_events_max": sample([0] * 9),
    }
    components = {"temporal": flat, "admission": flat}
    write("c05_pass", SHAPED, {"run": RUN, "components": components})
    leaking = {
        **flat,
        "memory_bytes": sample(
            [
                400 * mib,
                410 * mib,
                405 * mib,
                408 * mib,
                403 * mib,
                407 * mib,
                470 * mib,
                495 * mib,
                490 * mib,
            ]
        ),
    }
    write(
        "c05_fail_ratio", SHAPED, {"run": RUN, "components": {**components, "admission": leaking}}
    )


def record_c6() -> None:
    disruptions = [
        {
            "scenario": "worker_crash_hard",
            "at_s": 28800,
            "ends_at_s": 29400,
            "components": ["worker-simulate"],
        }
    ]
    expected = {"kind": "restart", "component": "worker-simulate", "t_s": 28900}
    write("c06_pass", SHAPED, {"disruptions": disruptions, "changes": [expected]})
    stray = {"kind": "uid_change", "component": "admission", "t_s": 100000}
    write("c06_fail", SHAPED, {"disruptions": disruptions, "changes": [expected, stray]})


def record_c7() -> None:
    def at(t, short, long, paused=0):
        return {
            "t_s": t,
            "live": {"short": short, "long": long},
            "paused": {"short": 0, "long": paused},
            "cap_global": 1000,
        }

    ok = [at(0, 900, 60), at(60, 940, 60, paused=30), at(120, 1000, 0)]
    write("c07_pass", SHAPED, {"samples": ok})
    write("c07_fail", SHAPED, {"samples": [*ok, at(180, 905, 101)]})


def record_c8() -> None:
    good = {"backlog_age_s": 40.0, "admission_wait_s": 12.0, "placement_s": 0.4}
    window = {"backlog_age_s": 610.0, "admission_wait_s": 300.0, "placement_s": 0.9}
    write("c08_pass", SHAPED, {"end": good, "max_load_window": window})


if __name__ == "__main__":
    for step in (
        record_c1,
        record_c2,
        record_c3,
        record_c4,
        record_c5,
        record_c6,
        record_c7,
        record_c8,
    ):
        step()
