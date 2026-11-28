"""The database client against a TimescaleDB container, asserting what FakeConn of test_postgres.py
assumes: the operator connection refuses writes, an unaccepted job is None and events come back in
the order the facts happened."""

import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from dsy_acceptance.clients import postgres
from dsy_events import build_event
from dsy_eventstore import insert_events
from dsy_jobstate import JobRow, insert_accepted
from dsy_keys import batch_id, job_id

pytestmark = pytest.mark.integration

TENANT = "acme"
SHA = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
TIME = datetime(2026, 11, 20, 9, tzinfo=UTC)


@pytest.fixture
def operator(appdb_server, tmp_path, monkeypatch):
    """The client's own connection to the container, as the operator it logs in as."""
    monkeypatch.setenv("DSY_STATE_DIR", str(tmp_path))
    (tmp_path / "appdb.credential").write_text("dsy\n")
    with postgres.connect(f"127.0.0.1:{appdb_server}") as conn:
        yield conn


def accepted() -> JobRow:
    key = str(uuid.uuid4())
    return JobRow(
        job_id=job_id(TENANT, key),
        tenant=TENANT,
        submission_key=key,
        batch_id=batch_id(TENANT, "batch"),
        priority_class="standard",
        manifest_ref={
            "uri": f"s3://dsy-sources/sha256/9f/{SHA}",
            "sha256": SHA,
            "size": 2048,
            "name": "manifest.json",
            "kind": "manifest",
        },
        schema_version="urn:dsy:schema:job.accepted:1.0",
        traceparent="00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        seed=0,
        parameters={},
        fingerprint=SHA,
    )


def event(job: str, kind: str, time: datetime):
    return build_event(
        kind,
        source="/dsy/workflow",
        tenant=TENANT,
        jobid=job,
        priorityclass="standard",
        jobclass="short",
        traceparent="00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        time=time,
        data={},
    )


def test_connect_reads(operator):
    assert operator.execute("SELECT 1").fetchone() == (1,)


@pytest.mark.xfail(
    strict=True,
    reason="read_only is a transaction setting and autocommit opens no transaction, so a write "
    "goes through; the fix is in dsy_acceptance.clients.postgres, outside this lane's paths",
)
def test_connect_refuses_every_write(operator):
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        operator.execute("CREATE TABLE written (x int)")


def test_job_is_none_until_accepted_and_the_row_after(db):
    row = accepted()
    assert postgres.job(db, row.job_id) is None
    insert_accepted(db, [row])
    found = postgres.job(db, row.job_id)
    assert (found.job_id, found.status, found.tenant) == (row.job_id, "accepted", TENANT)


def test_events_come_back_in_the_order_the_facts_happened(db):
    job = job_id(TENANT, str(uuid.uuid4()))
    insert_events(
        db,
        [
            event(job, "job.succeeded", TIME + timedelta(seconds=2)),
            event(job, "job.published", TIME),
            event(job, "job.started", TIME + timedelta(seconds=1)),
        ],
    )
    assert [e.type for e in postgres.events(db, job)] == [
        "dev.dsy.job.published.v1",
        "dev.dsy.job.started.v1",
        "dev.dsy.job.succeeded.v1",
    ]


def test_events_of_a_job_without_any_are_empty(db):
    assert postgres.events(db, job_id(TENANT, str(uuid.uuid4()))) == []
