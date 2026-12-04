"""The claim on a cache key against a real database: who builds a bundle once, and when a claim is
free again."""

import json
import threading
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from dsy_artifactindex import (
    Claimed,
    Failed,
    Held,
    Hit,
    Indexed,
    Won,
    claim_cache_key,
    index_reference,
    record_cache_entry,
    release_cache_key,
)

pytestmark = pytest.mark.integration

KEY = "c" * 64
JOB_A = "3a9617fa-df7c-5760-a644-42d559e0f433"
JOB_B = "7c1d2f10-0000-5000-8000-000000000001"
SOON = timedelta(hours=1)


def lease() -> datetime:
    return datetime.now(UTC) + SOON


def wasm(n: int = 1) -> dict:
    sha = f"{n:064x}"
    return {
        "uri": f"s3://dsy-components/sha256/{sha[:2]}/{sha}",
        "sha256": sha,
        "size": 10,
        "name": "job.wasm",
        "kind": "component",
    }


def entry(ref: dict, key: str = KEY) -> dict:
    return {
        "cache_key": key,
        "wasm_uri": ref["uri"],
        "componentize_py_version": "1.0",
        "wit_version": "2.0",
    }


def add_job(conn, job_id: str, status: str = "running") -> None:
    sha = "a" * 64
    manifest = {
        "uri": f"s3://dsy-sources/sha256/aa/{sha}",
        "sha256": sha,
        "size": 1,
        "name": "m",
        "kind": "manifest",
    }
    conn.execute(
        "INSERT INTO accepted_job (job_id, tenant, submission_key, batch_id, priority_class,"
        " status, manifest_ref, schema_version, traceparent, seed, parameters, fingerprint)"
        " VALUES (%s, 'acme', %s, %s, 'normal', %s, %s, 'v1', 'tp', 1, '{}', %s)",
        (job_id, job_id, job_id, status, json.dumps(manifest), "f" * 64),
    )


@pytest.fixture
def jobs(conn):
    add_job(conn, JOB_A)
    add_job(conn, JOB_B)
    conn.commit()


def claim(conn, job: str = JOB_A, task: str = "build", until: datetime | None = None, key=KEY):
    answer = claim_cache_key(conn, key, job, task, until or lease())
    conn.commit()
    return answer


def test_the_first_compile_claims_and_the_next_of_any_job_is_held(conn, jobs):
    assert claim(conn, JOB_A) == Claimed()
    held = claim(conn, JOB_B)
    assert isinstance(held, Held)
    assert (held.holder_job, held.holder_task) == (JOB_A, "build")
    # Another compile of the holder's own job is held as well.
    assert isinstance(claim(conn, JOB_A, task="other"), Held)


def test_the_holder_claiming_again_renews_its_lease(conn, jobs):
    claim(conn, JOB_A, until=datetime.now(UTC) + timedelta(seconds=30))
    later = datetime.now(UTC) + timedelta(hours=2)
    assert claim(conn, JOB_A, until=later) == Claimed()
    assert claim(conn, JOB_B).held_until == later


def test_a_live_entry_answers_a_hit_whatever_the_claim_says(conn, jobs):
    claim(conn, JOB_A)
    ref = wasm()
    assert isinstance(index_reference(conn, ref), Indexed)
    assert isinstance(record_cache_entry(conn, entry(ref)), Won)
    conn.commit()
    answer = claim(conn, JOB_B)
    assert isinstance(answer, Hit) and answer.entry.wasm_uri == ref["uri"]


def test_recording_the_entry_ends_the_claim(conn, jobs):
    claim(conn, JOB_A)
    ref = wasm()
    index_reference(conn, ref)
    record_cache_entry(conn, entry(ref))
    conn.commit()
    assert conn.execute(
        "SELECT holder_job, holder_task, held_until FROM compile_claim WHERE cache_key = %s", (KEY,)
    ).fetchone() == (None, None, None)


def test_a_release_frees_the_claim_for_its_holder_only(conn, jobs):
    claim(conn, JOB_A)
    assert release_cache_key(conn, KEY, JOB_B, "build") is False
    assert release_cache_key(conn, KEY, JOB_A, "other") is False
    assert isinstance(claim(conn, JOB_B), Held)
    assert release_cache_key(conn, KEY, JOB_A, "build") is True
    assert claim(conn, JOB_B) == Claimed()


def test_a_deterministic_failure_answers_failed_until_its_window_ends(conn, jobs):
    claim(conn, JOB_A)
    until = datetime.now(UTC) + timedelta(minutes=10)
    release_cache_key(conn, KEY, JOB_A, "build", until)
    conn.commit()
    assert claim(conn, JOB_B) == Failed(until)
    # A window that ended is no longer an answer, and the next compile takes the claim.
    conn.execute(
        "UPDATE compile_claim SET failed_until = now() - interval '1 second' WHERE cache_key = %s",
        (KEY,),
    )
    assert claim(conn, JOB_B) == Claimed()


def test_a_release_without_a_failure_leaves_the_failure_window_where_it_was(conn, jobs):
    claim(conn, JOB_A)
    release_cache_key(conn, KEY, JOB_A, "build")
    conn.commit()
    assert conn.execute(
        "SELECT failed_until FROM compile_claim WHERE cache_key = %s", (KEY,)
    ).fetchone() == (None,)
    # A later, shorter failure never shortens the window.
    far = datetime.now(UTC) + timedelta(hours=2)
    claim(conn, JOB_A)
    release_cache_key(conn, KEY, JOB_A, "build", far)
    claim_cache_key(conn, KEY, JOB_B, "build", lease())
    conn.commit()
    release_cache_key(conn, KEY, JOB_B, "build", datetime.now(UTC) + timedelta(minutes=1))
    conn.commit()
    assert conn.execute(
        "SELECT failed_until FROM compile_claim WHERE cache_key = %s", (KEY,)
    ).fetchone() == (far,)


def test_a_claim_whose_lease_ended_is_free(conn, jobs):
    claim(conn, JOB_A, until=datetime.now(UTC) - timedelta(seconds=1))
    assert claim(conn, JOB_B) == Claimed()


@pytest.mark.parametrize("status", ["cancelled", "terminated", "failed", "succeeded"])
def test_a_claim_whose_holder_job_is_terminal_is_free(conn, jobs, status):
    claim(conn, JOB_A)
    conn.execute("UPDATE accepted_job SET status = %s WHERE job_id = %s", (status, JOB_A))
    conn.commit()
    assert claim(conn, JOB_B) == Claimed()


def test_a_job_with_no_row_holds_nothing(conn):
    ghost = "00000000-0000-5000-8000-000000000009"
    assert claim(conn, ghost) == Claimed()
    assert claim(conn, JOB_B) == Claimed()


def test_a_claim_racing_a_record_never_builds_again(appdb, conn, jobs):
    """The record locks the claim row before the artifact rows, so a claim that arrives while the
    record is open waits for it and then answers a hit, which a second build would contradict."""
    ref = wasm(2)
    index_reference(conn, ref)
    conn.commit()
    claim(conn, JOB_A)
    with psycopg.connect(appdb) as recorder, psycopg.connect(appdb, autocommit=True) as admin:
        assert isinstance(record_cache_entry(recorder, entry(ref)), Won)
        box = {}

        def waiting():
            with psycopg.connect(appdb) as other:
                box["answer"] = claim_cache_key(other, KEY, JOB_B, "build", lease())
                other.commit()

        thread = threading.Thread(target=waiting)
        thread.start()
        # The claim has to be waiting for the record's lock, not merely not yet started.
        for _ in range(200):
            if admin.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'"
                " AND datname = current_database()"
            ).fetchone()[0]:
                break
            thread.join(0.05)
        else:
            raise AssertionError("the claim is not waiting for the record")
        recorder.commit()
        thread.join(10)
    assert isinstance(box["answer"], Hit)


def test_a_record_with_no_claim_row_still_orders_before_a_claim(appdb, conn, jobs):
    """A record of a key nobody claimed inserts the row it locks, so a claim that starts before the
    record commits waits for it on the row's unique index."""
    ref = wasm(3)
    index_reference(conn, ref)
    conn.commit()
    with psycopg.connect(appdb) as recorder, psycopg.connect(appdb, autocommit=True) as admin:
        record_cache_entry(recorder, entry(ref))
        box = {}

        def waiting():
            with psycopg.connect(appdb) as other:
                box["answer"] = claim_cache_key(other, KEY, JOB_B, "build", lease())
                other.commit()

        thread = threading.Thread(target=waiting)
        thread.start()
        for _ in range(200):
            if admin.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'"
                " AND datname = current_database()"
            ).fetchone()[0]:
                break
            thread.join(0.05)
        else:
            raise AssertionError("the claim is not waiting for the record")
        recorder.commit()
        thread.join(10)
    assert isinstance(box["answer"], Hit)
