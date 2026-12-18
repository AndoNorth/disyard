"""N.3: the nine crash windows of the controllers, each hit by a real SIGKILL.

At T1 (`-m integration`) a child runs the real service and blocks once the step of the window has
run, the test waits for the effect of that step to be visible from outside, `kill_at` sends SIGKILL
and the child's exit status is read as signal 9. A second child then recovers, and no job may be
lost or started twice.

On the cluster (`just failures -k crash_window_`) each id is one run that force deletes the pod once
the state of its window is observed, and writes the record of its catalogue entry.
"""

import http.client
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from dsy_acceptance.clients import api
from dsy_acceptance.failures.intake import crash, wiring
from dsy_acceptance.failures.intake.harness import Run
from dsy_acceptance.fixtures import bundles
from dsy_broker.client import Credentials, connect
from dsy_broker.contract import topology
from dsy_broker.testing.container import broker_container
from dsy_clusterkit import CONTROL
from dsy_events import build_event, from_bytes, to_bytes
from dsy_eventstore import insert_events
from dsy_faults import Observation, State
from dsy_faults.bounds import bound_s
from dsy_faults.kill import Process, kill_at
from dsy_jobstate import JobRow, insert_accepted, mark_published, transition
from dsy_keys import batch_id, job_id
from dsy_servicekit.testing import free_port
from dsy_temporal import new_traceparent
from dsy_workflow.contract import naming
from dsy_workflow.harness import echo_params

CHILDREN = Path(__file__).parent / "children"
TENANT = "acme"
INTAKE_QUEUE = "intake.acme.standard"

# A scenario that takes longer than its bound is flagged `over` in the record, so the waits hold
# four bounds before they give up.
PATIENCE = 4
ENDED_S = 2700.0
# Above the 300 s of the repository, because the jobs of a scenario end inside it.
TIMEOUT_S = 3600
# Two chunks of the submit call, so the call is still running when the state of a window of its
# first chunk is seen. The ci pool ends about one job every 5 s, so these jobs would take over an
# hour to succeed: the call is cancelled once every job has its workflow, and each job then ends
# succeeded or cancelled.
CALL_JOBS = 1050
OBSERVE_S = 120.0


def once(call):
    """The call that runs `call` the first time only, for a rule removed both on the way and in
    the cleanup."""
    pending = [call]
    return lambda: pending and pending.pop()()


def finish(run: Run, verdict: crash.Verdict) -> None:
    run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s)
    assert verdict.outcome != "fail", run.observed


# ---------------------------------------------------------------------------------------------
# The cluster: one run per catalogue id.


def kill_dispatch(cluster, gone: set[str]):
    return lambda: gone.update(wiring.delete(cluster, wiring.DISPATCH_SELECTOR))


def dispatch_window(client, cluster, scenario_id: str, state, hold=None):
    run = Run.begin(scenario_id)
    window = crash.WINDOWS[scenario_id]
    limit = bound_s(run.entry)[0] * PATIENCE
    gone: set[str] = set()
    ready = wiring.replacement_ready(CONTROL, wiring.DISPATCH_SELECTOR, gone)
    with wiring.crashes(client, scenario_id) as seen:

        def begin() -> list[str]:
            ids = seen.send(CALL_JOBS)
            if hold:
                seen.hold = wiring.ReceiptHold(ids)
                crash.poll(lambda: seen.rows() > 0, 60.0, "rows of the call", 0.02)
                seen.hold.start()
            return ids

        def recover() -> None:
            if hold:
                seen.hold.release()
            seen.resend()

        try:
            verdict = crash.crash_window(
                run,
                window,
                begin=begin,
                observed=lambda: state(seen),
                kill=kill_dispatch(cluster, gone),
                ready=lambda: ready(),
                recover=recover,
                restored=lambda: seen.published() == CALL_JOBS,
                status=seen.world.status,
                workflows=seen.world.workflows,
                live=seen.live,
                cap=seen.cap,
                expect=("succeeded", "cancelled"),
                wait_s=OBSERVE_S,
                bound_s=limit,
                ended_s=ENDED_S,
                stop=lambda: seen.world.client.cancel_batch(seen.key, "crash window"),
                drained=lambda: wiring.queue_held() == 0,
            )
            finish(run, verdict)
        finally:
            # A run that ends before the verdict's own cancel, as one whose state is never seen,
            # would leave its jobs holding the live-job cap for the next scenario. The call is
            # let finish first, so no row of it is written after the cancel.
            if seen.hold:
                seen.hold.release()
            if seen.call:
                seen.call.join(OBSERVE_S)
                seen.world.client.cancel_batch(seen.key, "crash window ended")


def when(condition: bool, sentence: str) -> str | None:
    return sentence if condition else None


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_manifest(client, cluster):
    dispatch_window(
        client,
        cluster,
        "crash_window_manifest",
        lambda s: when(
            s.manifests() > 0 and s.links() == 0,
            "the manifest of the call was stored and indexed and no job was linked yet",
        ),
    )


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_links(client, cluster):
    dispatch_window(
        client,
        cluster,
        "crash_window_links",
        lambda s: when(
            s.links() > 0 and s.rows() == 0, "link rows were written and no job row was"
        ),
    )


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_rows(client, cluster):
    dispatch_window(
        client,
        cluster,
        "crash_window_rows",
        lambda s: when(
            s.rows() > 0 and not s.call.answers,
            "job rows were written and the client had read no answer line",
        ),
    )


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_answer(client, cluster):
    dispatch_window(
        client,
        cluster,
        "crash_window_answer",
        lambda s: when(
            bool(s.call.answers) and s.published() == 0,
            "the client had read answer lines and no row held a receipt",
        ),
    )


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_publish(client, cluster):
    """The rows are locked once they exist, so the receipt of a message the broker confirmed waits
    on the lock: the window of a few milliseconds is held until the pod is deleted."""

    def publishing(s) -> str | None:
        return when(s.hold.waiting(), "a receipt waited for its row after the broker confirmed")

    dispatch_window(client, cluster, "crash_window_publish", publishing, hold=True)


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_receipt(client, cluster):
    def receipts(s) -> str | None:
        done = s.published()
        rows = s.rows()
        return when(0 < done < rows, f"{done} of {rows} rows held a receipt")

    dispatch_window(client, cluster, "crash_window_receipt", receipts)


def admission_window(client, cluster, scenario_id: str, *, drop_acks: bool):
    run = Run.begin(scenario_id)
    window = crash.WINDOWS[scenario_id]
    limit = bound_s(run.entry)[0] * PATIENCE
    replicas = wiring.admission_replicas()
    gone: set[str] = set()
    ready = wiring.replacement_ready(CONTROL, wiring.ADMISSION_SELECTOR, gone)
    lift: list = []
    marked: list[int] = []

    def hold() -> None:
        wiring.scale_admission(0)
        end = time.monotonic() + limit
        while wiring.pods(CONTROL, wiring.ADMISSION_SELECTOR):
            assert time.monotonic() < end, "admission kept a pod after its scale to 0"
            time.sleep(1)

    with wiring.crashes(client, scenario_id) as seen:

        def begin() -> list[str]:
            hold()
            ids = seen.send(200)
            seen.call.join()
            wiring.scale_admission(replicas)
            if drop_acks:
                crash.poll(
                    lambda: seen.world.started(ids) >= 1,
                    limit,
                    "admission starting a workflow",
                    0.2,
                )
                marked.append(seen.world.started(ids))
                lift.append(once(wiring.drop_acks(cluster)))
            return ids

        def observed() -> str | None:
            if drop_acks:
                if seen.world.started(seen.ids) <= marked[0]:
                    return None
                held = wiring.queue_held()
                return when(
                    held > 0,
                    f"{seen.world.started(seen.ids)} jobs had a workflow and the broker held "
                    f"{held} messages",
                )
            return when(
                seen.admitted_unstarted() > 0, "a row was claimed and its workflow did not exist"
            )

        def kill() -> None:
            gone.clear()
            gone.update(wiring.delete(cluster, wiring.ADMISSION_SELECTOR))

        def recover() -> None:
            for restore in lift:
                restore()

        def restored() -> bool:
            done = seen.world.started(seen.ids) == len(seen.ids)
            return done and (wiring.queue_held() == 0 if drop_acks else True)

        try:
            verdict = crash.crash_window(
                run,
                window,
                begin=begin,
                observed=observed,
                kill=kill,
                ready=lambda: ready(),
                recover=recover,
                restored=restored,
                status=seen.world.status,
                workflows=seen.world.workflows,
                live=seen.live,
                cap=seen.cap,
                expect=("succeeded",),
                wait_s=limit,
                bound_s=limit,
                ended_s=ENDED_S,
            )
        finally:
            for restore in lift:
                restore()
            wiring.scale_admission(replicas)
        finish(run, verdict)


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_claim(client, cluster):
    admission_window(client, cluster, "crash_window_claim", drop_acks=False)


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_start_ack(client, cluster):
    admission_window(client, cluster, "crash_window_start_ack", drop_acks=True)


@pytest.mark.timeout(TIMEOUT_S)
def test_crash_window_grant(client, cluster):
    scenario_id = "crash_window_grant"
    run = Run.begin(scenario_id)
    limit = bound_s(run.entry)[0] * PATIENCE
    slow = {"workload": "fault", "seed": 0, "args": {"mode": "slow_start", "seconds": 120}}
    gone: set[str] = set()
    ready = wiring.replacement_ready(CONTROL, wiring.DISPATCH_SELECTOR, gone)
    with wiring.crashes(client, scenario_id, slow) as seen:

        def begin() -> list[str]:
            ids = seen.send(1)
            seen.call.join()
            crash.poll(lambda: seen.running() == 1, ENDED_S, "the job running", 0.5)
            cancel = threading.Thread(
                target=lambda: seen.world.client.cancel_batch(seen.key, "crash window"),
                daemon=True,
            )
            cancel.start()
            return ids

        verdict = crash.crash_window(
            run,
            crash.WINDOWS[scenario_id],
            begin=begin,
            observed=lambda: when(
                seen.granted_unapplied() > 0, "a cancel was recorded and not yet delivered"
            ),
            kill=kill_dispatch(cluster, gone),
            ready=lambda: ready(),
            recover=lambda: seen.world.client.cancel_batch(seen.key, "crash window again"),
            restored=lambda: seen.delivered() == 1,
            status=seen.world.status,
            workflows=seen.world.workflows,
            live=seen.live,
            cap=seen.cap,
            expect=("cancelled",),
            wait_s=limit,
            bound_s=limit,
            ended_s=ENDED_S,
        )
        finish(run, verdict)


# ---------------------------------------------------------------------------------------------
# T1: a real child, killed.

t1 = [pytest.mark.integration, pytest.mark.pair, pytest.mark.timeout(600)]
SUBMIT_STEPS = ["manifest", "links", "rows", "answer", "publish", "receipt"]
JOBS = 3
KILL_DEADLINE_S = 90.0
RECONCILE_S = 120.0
ACCEPTED = "dev.dsy.job.accepted.v1"
PUBLISHED = "dev.dsy.job.published.v1"
MANIFEST = {
    "uri": "s3://dsy-sources/sha256/9f/"
    + "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    "sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    "size": 2048,
    "name": "manifest.json",
    "kind": "manifest",
}


@pytest.fixture(scope="module")
def rabbit(t1):
    with broker_container(t1, "ci") as running:
        yield running


@pytest.fixture
def dsns(login) -> dict[str, str]:
    groups = {
        "dispatch": "dsy_dispatch",
        "control": "dsy_control",
        "artifacts": "dsy_artifacts",
        "reader": "dsy_reader",
        "admission": "dsy_admission",
    }
    return {key: login(group) for key, group in groups.items()}


def queue_counts(rabbit) -> tuple[int, int]:
    """The messages of the intake queue that are ready and that are delivered and unacknowledged."""
    out = rabbit.ctl("list_queues", "name", "messages_ready", "messages_unacknowledged")
    for line in out.splitlines():
        name, _, rest = line.partition("\t")
        if name == INTAKE_QUEUE:
            ready, unacked = rest.split("\t")
            return int(ready), int(unacked)
    raise AssertionError(f"no queue {INTAKE_QUEUE} in {out}")


def dead_lettered(rabbit) -> int:
    dlq = topology().dead_letter_queue.name
    for line in rabbit.ctl("list_queues", "name", "messages").splitlines():
        name, _, count = line.partition("\t")
        if name == dlq:
            return int(count)
    raise AssertionError(f"no queue {dlq}")


def http_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as answer:
            return answer.status == 200
    except (OSError, http.client.HTTPException):
        return False


def serving(url: str) -> State:
    def probe() -> Observation:
        up = http_ok(url)
        return Observation(up, "answering" if up else "no answer")

    return State("serving", probe)


def environment(dsns, rabbit, user: str, extra: dict[str, str]) -> dict[str, str]:
    return {
        "DSY_TEMPORAL_ADDRESS": "127.0.0.1:1",
        "DSY_TEMPORAL_NAMESPACE": naming().namespace,
        **{f"DSY_{key.upper()}_DSN": dsn for key, dsn in dsns.items() if key != "admission"},
        "DSY_ADMISSION_DSN": dsns["admission"],
        "DSY_STORE_ENDPOINT": "http://127.0.0.1:1",
        "DSY_SUBMIT_CREDENTIALS": "unused",
        "DSY_BROKER_ADDRESS": rabbit.address,
        "DSY_BROKER_PASSWORD": rabbit.passwords[user],
        "DSY_TENANCY_PROFILE": "ci",
        "DSY_METRICS_ADDRESS": f"127.0.0.1:{free_port()}",
        "DSY_DISPATCH_API_LISTEN": f"127.0.0.1:{free_port()}",
        "DSY_CONTROL_API_LISTEN": f"127.0.0.1:{free_port()}",
        **extra,
    }


def launch(script: str, env: dict[str, str], log: Path) -> subprocess.Popen:
    with open(log, "ab") as out:
        return subprocess.Popen(
            [sys.executable, str(CHILDREN / script)],
            env={**os.environ, **env},
            stdout=out,
            stderr=out,
        )


@contextmanager
def running(script: str, env: dict[str, str], log: Path, up: str):
    """A child with no gate, as it recovers, once `up` answers, and terminated after."""
    gateless = {key: value for key, value in env.items() if key != "CRASH_STEP"}
    child = launch(script, gateless, log)
    try:
        crash.poll(lambda: http_ok(up), 60, "the recovering child serving", 0.2)
        yield child
    finally:
        child.send_signal(signal.SIGTERM)
        try:
            child.wait(30)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def killed_at(script, env, up: str, observed: State) -> None:
    process = Process([sys.executable, str(CHILDREN / script)], serving(up), env)
    result = kill_at(process, observed, KILL_DEADLINE_S, KILL_DEADLINE_S, poll_s=0.05)
    assert result.exit_status == -signal.SIGKILL
    assert result.effect.satisfied and result.served_again.satisfied


def accepted_job(key: str) -> JobRow:
    return JobRow(
        job_id=job_id(TENANT, key),
        tenant=TENANT,
        submission_key=key,
        batch_id=batch_id(TENANT, "n3"),
        priority_class="standard",
        job_class="short",
        manifest_ref=MANIFEST,
        schema_version="urn:dsy:schema:job.accepted:1.0",
        traceparent=new_traceparent(),
        seed=0,
        parameters={},
        fingerprint=MANIFEST["sha256"],
    )


def accepted_event(row: JobRow):
    return build_event(
        "job.accepted",
        source="/dsy/dispatch",
        tenant=row.tenant,
        jobid=row.job_id,
        priorityclass=row.priority_class,
        jobclass=row.job_class,
        traceparent=row.traceparent,
        tracestate=row.tracestate,
        time=datetime.now(UTC),
        data={
            "manifest": row.manifest_ref,
            "batch_id": row.batch_id,
            "submission_key": row.submission_key,
        },
    )


def seed(db, rabbit, count: int) -> list[str]:
    """Rows, their accepted events and their published messages, as a submit leaves them."""
    rows = [accepted_job(f"n3-{uuid.uuid4().hex[:8]}/{n}") for n in range(count)]
    events = [accepted_event(row) for row in rows]
    with db.transaction():
        insert_accepted(db, rows)
        insert_events(db, events)
    connection = connect(rabbit.address, Credentials("dispatch", rabbit.passwords["dispatch"]))
    try:
        for event in events:
            assert connection.publish(INTAKE_QUEUE, to_bytes(event)).name == "ACCEPTED"
            mark_published(db, event.jobid)
    finally:
        connection.close()
    return [row.job_id for row in rows]


def per_job(db) -> dict[str, tuple[int, int]]:
    rows = db.execute(
        "SELECT job_id::text, count(*) FILTER (WHERE type = %s),"
        " count(*) FILTER (WHERE type = %s) FROM event GROUP BY job_id",
        (ACCEPTED, PUBLISHED),
    ).fetchall()
    return {job: (accepted, published) for job, accepted, published in rows}


def count(db, sql: str, *params) -> int:
    return db.execute(sql, params).fetchone()[0]


def source_template(base: str, client: api.Api) -> dict:
    source = client.upload_source(bundles.variant(f"n3-{uuid.uuid4().hex[:6]}"))
    return api.template(source, echo_params())


def claim_all(db, rabbit) -> Counter:
    """Claims the job of every queued message by the guarded move, as admission does, and
    acknowledges each message."""
    connection = connect(rabbit.address, Credentials("admission", rabbit.passwords["admission"]))
    seen: Counter = Counter()
    try:
        consumer = connection.consumer(INTAKE_QUEUE)
        while deliveries := consumer.drain(100, 1.0):
            for delivery in deliveries:
                job = from_bytes(delivery.body).jobid
                seen[job] += 1
                transition(db, job, "accepted", "admitted")
                delivery.ack()
    finally:
        connection.close()
    return seen


@pytest.mark.parametrize("step", SUBMIT_STEPS)
@pytest.mark.integration
@pytest.mark.pair
@pytest.mark.timeout(600)
def test_kill_dispatch_at(step, db, dsns, rabbit, tmp_path):
    mark = tmp_path / "gate"
    store = tmp_path / "store"
    env = environment(
        dsns,
        rabbit,
        "dispatch",
        {
            "CRASH_STEP": step,
            "CRASH_MARK": str(mark),
            "CRASH_STORE_DIR": str(store),
            "CRASH_SIGNALS": str(tmp_path / "signals"),
            "CRASH_LOG": str(tmp_path / "dispatch.log"),
        },
    )
    dispatch = f"http://{env['DSY_DISPATCH_API_LISTEN']}"
    client = api.Api(dispatch, f"http://{env['DSY_CONTROL_API_LISTEN']}", TENANT, 60.0)
    started: list[crash.Call] = []
    lines: list[bytes] = []

    def accepted_ids() -> list[str]:
        return [r[0] for r in db.execute("SELECT job_id::text FROM accepted_job").fetchall()]

    def effect() -> Observation:
        if not started:
            document = source_template(dispatch, client)
            lines.extend(api.batch(f"n3-{step}", document, JOBS))
            started.append(crash.Call(f"{dispatch}/v1/tenants/{TENANT}/batches", lines, 120.0))
        call = started[0]
        rows = count(db, "SELECT count(*) FROM accepted_job")
        receipts = count(db, "SELECT count(*) FROM accepted_job WHERE published_at IS NOT NULL")
        links = count(db, "SELECT count(*) FROM artifact_use")
        reached = {
            "manifest": (store / "manifest.written").exists() and mark.exists(),
            "links": links > 0 and rows == 0 and mark.exists(),
            "rows": rows == JOBS and not call.answers and mark.exists(),
            "answer": rows == JOBS
            and len(call.answers) >= JOBS
            and receipts == 0
            and mark.exists(),
            "publish": rows == JOBS
            and receipts == 0
            and mark.exists()
            and sum(queue_counts(rabbit)) >= 1,
            "receipt": 0 < receipts < JOBS and mark.exists(),
        }[step]
        return Observation(reached, f"rows {rows}, receipts {receipts}, links {links}")

    killed_at("dispatch_child.py", env, f"{dispatch}/readyz", State(f"the {step} window", effect))
    first = started[0]
    first.join(30)
    answered = set(first.accepted())

    with running("dispatch_child.py", env, tmp_path / "recover.log", f"{dispatch}/readyz"):
        crash.Call(f"{dispatch}/v1/tenants/{TENANT}/batches", lines, 120.0).join(120)
        crash.poll(
            lambda: (
                count(db, "SELECT count(*) FROM accepted_job WHERE published_at IS NOT NULL")
                == JOBS
            ),
            RECONCILE_S,
            "every row published",
            1.0,
        )
    messages = claim_all(db, rabbit)

    jobs = {job_id(TENANT, f"n3-{step}/{n}") for n in range(JOBS)}
    assert set(accepted_ids()) == jobs
    assert answered <= jobs
    assert per_job(db) == {job: (1, 1) for job in jobs}
    assert set(messages) == jobs and max(messages.values()) <= 2
    assert db.execute("SELECT status, count(*) FROM accepted_job GROUP BY status").fetchall() == [
        ("admitted", JOBS)
    ]
    # The broker's queue statistics lag the acknowledgements by a stats interval.
    crash.poll(lambda: queue_counts(rabbit) == (0, 0), 30, "the intake queue empty", 1.0)
    assert dead_lettered(rabbit) == 0


@pytest.mark.parametrize("step", ["claim", "start_ack"])
@pytest.mark.integration
@pytest.mark.pair
@pytest.mark.timeout(600)
def test_kill_admission_at(step, db, dsns, rabbit, tmp_path):
    ids = seed(db, rabbit, JOBS)
    mark, starts = tmp_path / "gate", tmp_path / "starts"
    env = environment(
        dsns,
        rabbit,
        "admission",
        {
            "CRASH_STEP": step,
            "CRASH_MARK": str(mark),
            "CRASH_STARTS": str(starts),
            "CRASH_LOG": str(tmp_path / "admission.log"),
        },
    )
    metrics = f"http://{env['DSY_METRICS_ADDRESS']}/metrics"

    def started() -> list[str]:
        return starts.read_text().split() if starts.exists() else []

    def effect() -> Observation:
        admitted = count(db, "SELECT count(*) FROM accepted_job WHERE status = 'admitted'")
        unacked = queue_counts(rabbit)[1] if mark.exists() else 0
        if step == "claim":
            reached = mark.exists() and admitted >= 1 and started() == []
        else:
            reached = mark.exists() and len(started()) == 1 and unacked >= 1
        return Observation(
            reached, f"admitted {admitted}, started {len(started())}, unacked {unacked}"
        )

    killed_at("admission_child.py", env, metrics, State(f"the {step} window", effect))
    with running("admission_child.py", env, tmp_path / "recover.log", metrics):
        crash.poll(
            lambda: sorted(started()) == sorted(ids) and queue_counts(rabbit) == (0, 0),
            RECONCILE_S,
            "every job started and every message acknowledged",
            0.5,
        )
    assert Counter(started()) == dict.fromkeys(ids, 1)
    assert db.execute("SELECT status, count(*) FROM accepted_job GROUP BY status").fetchall() == [
        ("admitted", JOBS)
    ]
    assert dead_lettered(rabbit) == 0


@pytest.mark.integration
@pytest.mark.pair
@pytest.mark.timeout(600)
def test_kill_dispatch_at_grant(db, dsns, rabbit, tmp_path):
    [job] = seed(db, rabbit, 1)
    claim_all(db, rabbit)
    mark, signals = tmp_path / "gate", tmp_path / "signals"
    env = environment(
        dsns,
        rabbit,
        "dispatch",
        {
            "CRASH_STEP": "grant",
            "CRASH_MARK": str(mark),
            "CRASH_STORE_DIR": str(tmp_path / "store"),
            "CRASH_SIGNALS": str(signals),
            "CRASH_LOG": str(tmp_path / "dispatch.log"),
        },
    )
    dispatch = f"http://{env['DSY_DISPATCH_API_LISTEN']}"
    control = f"http://{env['DSY_CONTROL_API_LISTEN']}"
    asked: list[threading.Thread] = []

    def ask() -> None:
        try:
            api.request(
                f"{control}/v1/tenants/{TENANT}/jobs/{job}/cancel",
                "POST",
                json.dumps({"reason": "n3"}).encode(),
                30.0,
            )
        except (OSError, http.client.HTTPException):
            pass

    def effect() -> Observation:
        if not asked:
            asked.append(threading.Thread(target=ask, daemon=True))
            asked[0].start()
        row = db.execute(
            "SELECT requested_action, control_delivered_at FROM accepted_job WHERE job_id = %s",
            (job,),
        ).fetchone()
        granted = row[0] == "cancel" and row[1] is None and mark.exists()
        return Observation(granted, f"requested {row[0]}, delivered {row[1]}")

    killed_at("dispatch_child.py", env, f"{dispatch}/readyz", State("the grant window", effect))
    assert not signals.exists()

    with running("dispatch_child.py", env, tmp_path / "recover.log", f"{dispatch}/readyz"):
        crash.poll(
            lambda: (
                db.execute(
                    "SELECT control_delivered_at FROM accepted_job WHERE job_id = %s", (job,)
                ).fetchone()[0]
                is not None
            ),
            RECONCILE_S,
            "the cancel delivered",
            0.5,
        )
    assert signals.read_text().split("\n")[:-1] == [f"{job} cancel 1"]
