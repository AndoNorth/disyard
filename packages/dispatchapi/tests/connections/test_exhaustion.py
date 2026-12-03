"""A read burst over the 25 connection slots the `ci` appdb started with: the pool as it was before
this limit (as many idle connections as requests, kept for good) takes the slots that the next
calls need, and the pool of the limits does not, nor does it open a connection for a read that finds
its connections busy."""

import math
import threading
import time
from contextlib import ExitStack

import psycopg
import pytest
from dsy_dispatchapi.limits import Limits
from dsy_dispatchapi.readerpool import ReaderPool

pytestmark = pytest.mark.integration

MAX_CONNECTIONS = 25
REFUSED = "remaining connection slots are reserved for roles with the SUPERUSER attribute"
# The calls of a process that hold two connections each, as a submit does.
SUBMIT_CALLS = Limits().calls_per_process


def read_burst(pool: ReaderPool, readers: int, together: int) -> None:
    """`readers` reads, `together` of them in flight at a time, each holding a connection."""
    together = threading.Barrier(together)

    def read(conn: psycopg.Connection) -> None:
        conn.execute("SELECT 1")
        together.wait(timeout=30)

    threads = [threading.Thread(target=pool.run, args=(read,)) for _ in range(readers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def refusals_of_a_submit_burst(logins: dict[str, str]) -> list[str]:
    """The refusals of the database to the connections of the submit calls and to the readiness
    probe, while the other services hold their own connections."""
    refused = []
    with ExitStack() as held:
        for login in ("dispatch", "control", "artifacts"):
            held.enter_context(psycopg.connect(logins[login]))
        for _ in range(SUBMIT_CALLS):
            for login in ("dispatch", "artifacts"):
                try:
                    held.enter_context(psycopg.connect(logins[login]))
                except psycopg.OperationalError as error:
                    refused.append(str(error))
        for login in ("dispatch", "control", "artifacts", "reader"):
            try:
                psycopg.connect(logins[login]).close()
            except psycopg.OperationalError as error:
                refused.append(str(error))
    return refused


def pool_after_a_read_burst(
    logins: dict[str, str], pool_limits: dict, opened: list | None = None
) -> ReaderPool:
    def connect() -> psycopg.Connection:
        if opened is not None:
            opened.append(1)
        return psycopg.connect(logins["reader"], autocommit=True)

    pool = ReaderPool(connect, **pool_limits)
    read_burst(pool, Limits().requests, pool_limits["size"])
    return pool


def test_the_database_has_the_slots_of_the_module(db):
    assert db.execute("SHOW max_connections").fetchone()[0] == str(MAX_CONNECTIONS)


def test_a_pool_that_keeps_every_connection_for_good_starves_the_next_calls(logins):
    pool = pool_after_a_read_burst(logins, {"size": Limits().requests, "idle_s": math.inf})
    try:
        refused = refusals_of_a_submit_burst(logins)
    finally:
        pool.close()
    assert refused
    assert all(REFUSED in error for error in refused)


def test_the_pool_of_the_limits_leaves_the_slots_to_the_next_calls(logins):
    limits = Limits()
    pool = pool_after_a_read_burst(
        logins, {"size": limits.reader_connections, "idle_s": limits.reader_idle_s}
    )
    try:
        assert refusals_of_a_submit_burst(logins) == []
    finally:
        pool.close()


def test_a_burst_over_the_size_opens_no_more_connections_than_the_size(logins):
    opened: list = []
    pool = pool_after_a_read_burst(logins, {"size": 4, "idle_s": math.inf}, opened)
    try:
        assert len(opened) == 4
    finally:
        pool.close()


def test_the_idle_connections_are_gone_after_the_limit(logins, db):
    pool = pool_after_a_read_burst(logins, {"size": 4, "idle_s": 0.5})
    try:
        assert backends_settle_at(db, 4)
        time.sleep(0.6)
        pool.reap()
        assert backends_settle_at(db, 0)
    finally:
        pool.close()


def backends_settle_at(db, expected: int, timeout_s: float = 10.0) -> bool:
    """Whether the reader backends of the database come to `expected` within `timeout_s`, since a
    backend ends a moment after its client closes the connection."""
    deadline = time.monotonic() + timeout_s
    while (count := reader_backends(db)) != expected and time.monotonic() < deadline:
        time.sleep(0.05)
    return count == expected


def reader_backends(db) -> int:
    return db.execute(
        "SELECT count(*) FROM pg_stat_activity WHERE usename LIKE 'standin_dsy_reader%'"
    ).fetchone()[0]
