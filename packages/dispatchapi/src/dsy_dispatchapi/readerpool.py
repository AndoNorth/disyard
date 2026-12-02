"""The idle connections of the reader login, kept between the read routes.

A connection costs the database a process start, which at the rate of an aggregate-only job's reads
is most of the CPU of a read. Reads set no session state and run in autocommit, so a connection
that answered one is as good for the next.
"""

import threading
from collections.abc import Callable
from typing import TypeVar

import psycopg
from psycopg.pq import TransactionStatus

T = TypeVar("T")


class ReaderPool:
    def __init__(self, connect: Callable[[], psycopg.Connection], idle_max: int):
        self._connect = connect
        self._idle_max = idle_max
        self._idle: list[psycopg.Connection] = []
        self._lock = threading.Lock()

    def run(self, read: Callable[[psycopg.Connection], T]) -> T:
        """The result of `read` over an idle connection, or over a new one when none is idle. A read
        that finds its idle connection gone, as after a restart of the database, runs once more on
        a new connection."""
        if (conn := self._take()) is not None:
            try:
                return read(conn)
            except psycopg.OperationalError:
                if not conn.closed and not conn.broken:
                    raise
            finally:
                self._give(conn)
        conn = self._connect()
        try:
            return read(conn)
        finally:
            self._give(conn)

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for conn in idle:
            conn.close()

    def _take(self) -> psycopg.Connection | None:
        with self._lock:
            return self._idle.pop() if self._idle else None

    def _give(self, conn: psycopg.Connection) -> None:
        with self._lock:
            if (
                len(self._idle) < self._idle_max
                and not conn.closed
                and not conn.broken
                and conn.info.transaction_status == TransactionStatus.IDLE
            ):
                self._idle.append(conn)
                return
        conn.close()
