"""The publisher and the reconciler against Postgres and the pinned RabbitMQ, publishing as the
broker user `dispatch` with dsy_broker's own client."""

import threading
import time
from datetime import timedelta

import psycopg
import pytest
from dsy_broker.client import Credentials, connect
from dsy_broker.contract import topology
from dsy_broker.testing.container import broker_container
from dsy_dispatchapi.publish import Publisher
from dsy_dispatchapi.reconciler import Reconciler
from dsy_dispatchapi.submit import SCHEMA_VERSION, accepted_event
from dsy_events import to_bytes
from dsy_events.metrics import registry
from dsy_eventstore import insert_events
from dsy_jobstate import JobRow, get_job, insert_accepted
from dsy_jobstate.jobs import READ_COLUMNS
from dsy_keys import batch_id, job_id
from dsy_temporal import new_traceparent
from psycopg.rows import dict_row

pytestmark = [pytest.mark.integration, pytest.mark.pair]

QUEUE = "intake.acme.standard"
SHA = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
MANIFEST = {
    "uri": f"s3://dsy-sources/sha256/9f/{SHA}",
    "sha256": SHA,
    "size": 2048,
    "name": "manifest.json",
    "kind": "manifest",
}


@pytest.fixture(scope="module")
def rabbitmq(t1):
    with broker_container(t1) as broker:
        yield broker


@pytest.fixture
def dispatch(logins):
    with psycopg.connect(logins["dispatch"], autocommit=True) as connection:
        yield connection


def seed(conn, batch_key: str, count: int, priority_class: str = "standard") -> list[str]:
    """Inserts rows and their accepted events as the submit sequence does, with no receipt."""
    rows = [
        JobRow(
            job_id=job_id("acme", f"{batch_key}/{index}"),
            tenant="acme",
            submission_key=f"{batch_key}/{index}",
            batch_id=batch_id("acme", batch_key),
            priority_class=priority_class,
            job_class="short",
            manifest_ref=MANIFEST,
            schema_version=SCHEMA_VERSION,
            traceparent=new_traceparent(),
            seed=index,
            parameters={"n": index},
            fingerprint=SHA,
        )
        for index in range(count)
    ]
    for start in range(0, count, 5000):
        insert_accepted(conn, rows[start : start + 5000])
    stored = [get_job(conn, row.job_id) for row in rows] if count <= 100 else bulk_read(conn, rows)
    insert_events(conn, [accepted_event(row, row.created_at) for row in stored])
    return [row.job_id for row in rows]


def bulk_read(conn, rows: list[JobRow]) -> list[JobRow]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT {READ_COLUMNS} FROM accepted_job WHERE batch_id = %s::uuid",
            (rows[0].batch_id,),
        )
        return [JobRow(**found) for found in cur.fetchall()]


def test_publish_rabbitmq(rabbitmq, dispatch, db):
    """A submit call's publish and a reconciler pass each land their rows' stored events on
    `intake.acme.standard` with a receipt and one `job.published`, while a priority class outside
    the topology is unroutable and keeps no receipt."""
    credentials = Credentials("dispatch", rabbitmq.passwords["dispatch"])
    publisher = Publisher(connect, rabbitmq.address, credentials)
    submitted = seed(dispatch, "submitted", 2)
    events = [
        accepted_event(row, row.created_at) for row in (get_job(dispatch, j) for j in submitted)
    ]
    assert publisher.publish(dispatch, events)
    reconciled = seed(dispatch, "reconciled", 3)
    unroutable = seed(dispatch, "gold", 1, priority_class="gold")
    Reconciler(publisher, grace=timedelta(0)).run_pass(dispatch)

    admission = connect(rabbitmq.address, Credentials("admission", rabbitmq.passwords["admission"]))
    try:
        deliveries = admission.consumer(QUEUE).pull(5, 10)
        bodies = sorted(delivery.body for delivery in deliveries)
        for delivery in deliveries:
            delivery.ack()
    finally:
        admission.close()

    stored = db.execute(
        "SELECT body FROM event WHERE type = 'dev.dsy.job.accepted.v1'"
        " AND job_id = ANY(%s::uuid[])",
        (submitted + reconciled,),
    ).fetchall()
    assert bodies == sorted(body.encode() for (body,) in stored)
    published = dict(
        db.execute("SELECT job_id::text, published_at IS NOT NULL FROM accepted_job").fetchall()
    )
    assert published == {**dict.fromkeys(submitted + reconciled, True), unroutable[0]: False}
    count = db.execute(
        "SELECT count(*) FROM event WHERE type = 'dev.dsy.job.published.v1'"
    ).fetchone()[0]
    assert count == 5
    assert to_bytes(events[0]) in bodies


def test_reconciler_against_a_full_queue(rabbitmq, dispatch):
    """A quorum queue that went over its length limit rejects every publish until its ready
    messages fall to 80 % of the limit, whatever room it has above that. A pass then makes one
    rejected publish there and keeps the rest of its rows, and the first pass after the queue
    falls that far publishes them."""
    rabbitmq.ctl("purge_queue", QUEUE)
    limit = topology().intake_policy.definition.max_length.value
    reconciler = Reconciler(
        Publisher(
            connect, rabbitmq.address, Credentials("dispatch", rabbitmq.passwords["dispatch"])
        ),
        grace=timedelta(0),
    )
    seed(dispatch, "backlog", limit + 100)

    def unpublished() -> int:
        return dispatch.execute(
            "SELECT count(*) FROM accepted_job WHERE published_at IS NULL"
        ).fetchone()[0]

    def rejected_by_pass() -> int:
        before = registry.count("dsy_broker_publish_total", outcome="rejected")
        reconciler.run_pass(dispatch)
        return registry.count("dsy_broker_publish_total", outcome="rejected") - before

    assert rejected_by_pass() == 1
    queued = limit + 100 - unpublished()
    assert queued == limit + 1
    admission = connect(rabbitmq.address, Credentials("admission", rabbitmq.passwords["admission"]))
    try:
        consumer = admission.consumer(QUEUE)

        def take(n: int) -> None:
            deliveries = consumer.pull(n, 10)
            assert len(deliveries) == n
            for delivery in deliveries:
                delivery.ack()

        take(queued - int(limit * 0.8) - 1)
        assert rejected_by_pass() == 1
        assert unpublished() == limit + 100 - queued
        take(1)
        deadline = time.monotonic() + 5
        while unpublished() and time.monotonic() < deadline:
            reconciler.run_pass(dispatch)
        assert unpublished() == 0
    finally:
        admission.close()


def test_reconciler_refills_a_drained_queue_behind_a_backlog(rabbitmq, dispatch, logins):
    """A queue over its length limit with 10,000 rows behind it is refilled by the reconciler loop
    at its defaults soon enough that admission, pulling 50 messages a second for 60 s, receives at
    least 95 % of them. A pass that walked every row behind the full queue once it rejected left
    the queue empty for most of the window."""
    dispatch.execute("UPDATE accepted_job SET published_at = now() WHERE published_at IS NULL")
    rabbitmq.ctl("purge_queue", QUEUE)
    limit = topology().intake_policy.definition.max_length.value
    publisher = Publisher(
        connect, rabbitmq.address, Credentials("dispatch", rabbitmq.passwords["dispatch"])
    )
    seed(dispatch, "fill", limit + 1)
    Reconciler(publisher, grace=timedelta(0)).run_pass(dispatch)
    seed(dispatch, "backlog", 10_000)
    reconciler = Reconciler(publisher, grace=timedelta(0))
    loop = threading.Thread(target=reconciler.run, args=(logins["dispatch"],), daemon=True)
    admission = connect(rabbitmq.address, Credentials("admission", rabbitmq.passwords["admission"]))
    consumer = admission.consumer(QUEUE)
    received, polls, started = 0, 0, time.monotonic()
    loop.start()
    try:
        while time.monotonic() - started < 60:
            deliveries = consumer.pull(25, 0.5)
            for delivery in deliveries:
                delivery.ack()
            received += len(deliveries)
            polls += 1
            time.sleep(max(0.0, polls * 0.5 - (time.monotonic() - started)))
    finally:
        reconciler.stop()
        loop.join(timeout=30)
        admission.close()

    assert received >= 0.95 * 50 * 60
