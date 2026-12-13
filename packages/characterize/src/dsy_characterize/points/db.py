"""Reads of the application database through `psql` in its pod, for the points that count compile
claims, cache entries and cache lookups. The reads change nothing."""

import re
import subprocess
from collections.abc import Callable

from .live import CONTEXT, StepFailed

APPDB = ("dsy-infra", "appdb-0")

Sql = Callable[[str], str]


def psql(query: str) -> str:
    """The unaligned, tuple-only output of `query`."""
    namespace, pod = APPDB
    done = subprocess.run(
        ["kubectl", f"--context={CONTEXT}", "-n", namespace, "exec", pod, "--",
         "psql", "-U", "postgres", "-At", "-c", query],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    if done.returncode != 0:
        raise StepFailed(f"psql: {done.stderr.strip()}")
    return done.stdout.strip()


def count(sql: Sql, query: str) -> int:
    return int(sql(query).splitlines()[0])


def timed(script: str) -> float:
    """The seconds `psql` reports with `\\timing` for the last statement of `script`, so a loop run
    inside the database is not timed through the `kubectl exec` that starts it."""
    namespace, pod = APPDB
    done = subprocess.run(
        ["kubectl", f"--context={CONTEXT}", "-n", namespace, "exec", "-i", pod, "--",
         "psql", "-U", "postgres", "-At"],
        input=f"\\timing on\n{script}\n", capture_output=True, text=True, check=False,
    )  # fmt: skip
    found = re.findall(r"^Time: ([0-9.]+) ms", done.stdout, re.MULTILINE)
    if done.returncode != 0 or not found:
        raise StepFailed(f"psql: {done.stderr.strip() or done.stdout.strip()}")
    return float(found[-1]) / 1000
