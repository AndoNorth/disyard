"""The reader pool over stand-in connections: those it opens, keeps and drops."""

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


@pytest.fixture
def pool(opened):
    def connect():
        opened.append(Conn())
        return opened[-1]

    return ReaderPool(connect, idle_max=2)


def test_sequential_reads_share_one_connection(pool, opened):
    assert [pool.run(lambda conn: conn) for _ in range(50)] == [opened[0]] * 50
    assert len(opened) == 1


def test_reads_in_flight_each_hold_a_connection_and_the_idle_ones_are_capped(pool, opened):
    def nested(depth):
        return pool.run(lambda conn: (conn, nested(depth - 1) if depth else None))

    nested(3)
    assert len(opened) == 4
    assert [conn.closed for conn in opened].count(False) == 2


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
