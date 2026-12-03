"""The connections of the reader login, kept between the read routes.

A connection costs the database a process start, which is worth many reads of CPU. Reads set no
session state and run in autocommit, so a connection that answered one is as good for the next.

The database has a fixed count of connection slots that every service shares, so the pool holds at
most `size` connections, busy and idle together, and a read that finds all of them busy waits for
one instead of opening one that its release would close. It closes each idle connection after
`idle_s` without a read.
"""

import threading
import time
from collections.abc import Callable
from typing import TypeVar

import psycopg
from psycopg.pq import TransactionStatus

T = TypeVar("T")


class ReaderPool:
    def __init__(
        self,
        connect: Callable[[], psycopg.Connection],
        size: int,
        idle_s: float,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._connect = connect
        self._slots = threading.BoundedSemaphore(size)
        self._idle_s = idle_s
        self._clock = clock
        self._idle: list[tuple[psycopg.Connection, float]] = []
        self._lock = threading.Lock()

    def run(self, read: Callable[[psycopg.Connection], T]) -> T:
        """The result of `read` over an idle connection, or over a new one when none is idle, once
        fewer than `size` reads are in flight. A read that finds its idle connection gone, as after
        a restart of the database, runs once more on a new connection."""
        with self._slots:
            return self._run(read)

    def _run(self, read: Callable[[psycopg.Connection], T]) -> T:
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

    def reap(self) -> None:
        """Closes the idle connections that no read has used for `idle_s`."""
        with self._lock:
            expired = self._expired()
        for conn in expired:
            conn.close()

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for conn, _ in idle:
            conn.close()

    def _expired(self) -> list[psycopg.Connection]:
        """Removes the connections idle for `idle_s` and returns them, with the lock held."""
        cutoff = self._clock() - self._idle_s
        expired = [conn for conn, since in self._idle if since <= cutoff]
        self._idle = [(conn, since) for conn, since in self._idle if since > cutoff]
        return expired

    def _take(self) -> psycopg.Connection | None:
        with self._lock:
            expired = self._expired()
            conn = self._idle.pop()[0] if self._idle else None
        for old in expired:
            old.close()
        return conn

    def _give(self, conn: psycopg.Connection) -> None:
        with self._lock:
            if (
                not conn.closed
                and not conn.broken
                and conn.info.transaction_status == TransactionStatus.IDLE
            ):
                self._idle.append((conn, self._clock()))
                return
        conn.close()
