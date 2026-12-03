"""The reader pool over stand-in connections: those it opens, keeps and drops."""

import threading
from types import SimpleNamespace

import psycopg
import pytest
from dsy_dispatchapi.readerpool import ReaderPool
from psycopg.pq import TransactionStatus


class Conn:
    def __init__(self):
        self.closed = self.broken = False
        self.info = SimpleNamespace(transaction_status=TransactionStatus.IDLE)

    def close(self):
        self.closed = True


@pytest.fixture
def opened():
    return []


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


IDLE_S = 10.0


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pool(opened, clock):
    def connect():
        opened.append(Conn())
        return opened[-1]

    return ReaderPool(connect, size=2, idle_s=IDLE_S, clock=clock)


def test_sequential_reads_share_one_connection(pool, opened):
    assert [pool.run(lambda conn: conn) for _ in range(50)] == [opened[0]] * 50
    assert len(opened) == 1


def test_a_read_above_the_size_waits_for_a_connection_instead_of_opening_one(pool, opened):
    holding, release, third_started = threading.Barrier(3), threading.Event(), threading.Event()

    def hold(conn):
        holding.wait(timeout=5)
        release.wait(timeout=5)

    def third(conn):
        third_started.set()

    held = [threading.Thread(target=pool.run, args=(hold,)) for _ in range(2)]
    for thread in held:
        thread.start()
    holding.wait(timeout=5)
    waiting = threading.Thread(target=pool.run, args=(third,))
    waiting.start()
    assert not third_started.wait(timeout=0.2)
    assert len(opened) == 2
    release.set()
    for thread in (*held, waiting):
        thread.join(timeout=5)
    assert third_started.is_set()
    assert len(opened) == 2 and not any(conn.closed for conn in opened)


def test_many_reads_in_flight_share_the_connections_of_the_size(pool, opened):
    def read(conn):
        threading.Event().wait(0.005)

    threads = [threading.Thread(target=pool.run, args=(read,)) for _ in range(12 * 5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert 0 < len(opened) <= 2
    assert not any(conn.closed for conn in opened)


def test_a_read_that_raises_keeps_a_healthy_connection(pool, opened):
    def refuse(conn):
        raise KeyError("refused")

    with pytest.raises(KeyError):
        pool.run(refuse)
    assert pool.run(lambda conn: conn) is opened[0]


def test_a_connection_left_in_a_transaction_is_dropped(pool, opened):
    def dirty(conn):
        conn.info.transaction_status = TransactionStatus.INTRANS

    pool.run(dirty)
    assert opened[0].closed
    assert pool.run(lambda conn: conn) is opened[1]


def test_a_read_on_a_gone_connection_runs_again_on_a_new_one(pool, opened):
    pool.run(lambda conn: None)

    def gone(conn):
        if conn is opened[0]:
            conn.broken = True
            raise psycopg.OperationalError("server closed the connection")
        return conn

    assert pool.run(gone) is opened[1]
    assert opened[0].closed


def test_an_error_on_a_healthy_connection_is_not_retried(pool, opened):
    pool.run(lambda conn: None)

    def fail(conn):
        raise psycopg.OperationalError("canceling statement due to statement timeout")

    with pytest.raises(psycopg.OperationalError):
        pool.run(fail)
    assert len(opened) == 1


def test_an_error_on_a_new_connection_is_raised(pool, opened):
    def gone(conn):
        conn.broken = True
        raise psycopg.OperationalError("server closed the connection")

    with pytest.raises(psycopg.OperationalError):
        pool.run(gone)
    assert len(opened) == 1 and opened[0].closed


def test_close_ends_the_idle_connections(pool, opened):
    pool.run(lambda conn: None)
    pool.close()
    assert opened[0].closed


def test_a_connection_idle_for_the_limit_is_closed_by_the_next_read(pool, opened, clock):
    pool.run(lambda conn: None)
    clock.now = IDLE_S - 0.1
    assert pool.run(lambda conn: conn) is opened[0]
    clock.now = 2 * IDLE_S
    assert pool.run(lambda conn: conn) is opened[1]
    assert opened[0].closed and not opened[1].closed


def test_reap_closes_only_the_connections_idle_for_the_limit(pool, opened, clock):
    def nested(conn):
        pool.run(lambda other: None)

    pool.run(nested)
    clock.now = 6.0
    pool.run(lambda conn: None)
    clock.now = IDLE_S + 1
    pool.reap()
    assert [conn.closed for conn in opened] == [False, True]


def test_reap_leaves_a_pool_with_nothing_idle_alone(pool):
    pool.reap()
