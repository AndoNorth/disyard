"""The batches a failure scenario submitted, and their close once the scenario's test has ended.

The runner names a file in `DSY_FAILURES_BATCHES` for each scenario, and a submit notes its
batch there before it sends a byte, so a test that fails, runs out of time, is stopped by a signal
or is killed outright still leaves the runner every batch it may have had accepted. The runner then
closes each: a cancel while any of its jobs is open, sent again while some stay open, until none is
or the patience runs out.
"""

import contextlib
import http.client
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .bounds import REPO_ROOT
from .cluster import Observation, State
from .errors import DeadlineExceeded
from .wait import wait_for

NOTES_ENV = "DSY_FAILURES_BATCHES"
NOTES_SUFFIX = ".batches"
STATUS = REPO_ROOT / "contracts/status/status.yaml"
PORTS = REPO_ROOT / "deploy/host/ports.yaml"
REASON = "failure scenario ended"
CALL_S = 120.0
# A crash window leaves up to 1,050 jobs, most not yet admitted, which a cancel ends on their rows.
PATIENCE_S = 900.0
# A cancel reaches only the jobs that exist when it runs, so one sent again reaches a job that a
# submit still in flight added after it.
RESEND_S = 60.0
EVERY_S = 5.0
CALL_ERRORS = (OSError, ValueError, http.client.HTTPException)


@dataclass(frozen=True)
class Batch:
    tenant: str
    key: str


def notes(directory: Path, scenario_id: str) -> Path:
    """The file the batches of one scenario are noted in, in the run's folder beside its record."""
    return directory / f"{scenario_id}{NOTES_SUFFIX}"


def note(tenant: str, batch_key: str, environ: Mapping[str, str] = os.environ) -> None:
    """Adds the batch to the file the runner named, and does nothing outside a run. The line goes
    in one append, which a kill cannot tear and which processes noting at once do not interleave."""
    path = environ.get(NOTES_ENV)
    if not path:
        return
    line = json.dumps({"tenant": tenant, "batch_key": batch_key}).encode() + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def noted(path: Path) -> list[Batch]:
    """Each batch noted in the file once, in the order it was first noted."""
    if not path.is_file():
        return []
    lines = [json.loads(line) for line in path.read_text().splitlines() if line]
    return list(dict.fromkeys(Batch(n["tenant"], n["batch_key"]) for n in lines))


@dataclass
class Closed:
    """What a close found and left. `cancelled` holds each batch that had a job open when the test
    ended, with that count; `left` each batch still open when the patience ran out, with its count,
    or the error of its last read, and the error of its last cancel when that failed."""

    batches: int
    cancelled: dict[Batch, int | str] = field(default_factory=dict)
    left: dict[Batch, int | str] = field(default_factory=dict)
    took_s: float = 0.0


def close(
    batches: Iterable[Batch],
    open_jobs: Callable[[Batch], int],
    cancel: Callable[[Batch], None],
    *,
    patience_s: float = PATIENCE_S,
    resend_s: float = RESEND_S,
    every_s: float = EVERY_S,
    clock: Callable[[], float] = time.monotonic,
    pause: Callable[[float], None] | None = None,
) -> Closed:
    """Cancels each batch while any of its jobs is open, and waits until none is. A batch whose read
    fails is treated as open, so an API that is down at first is asked again. `pause` replaces the
    pause of the wait between reads."""

    def read(batch: Batch) -> int | str:
        try:
            return open_jobs(batch)
        except CALL_ERRORS as error:
            return f"unread: {error}"

    started = clock()
    listed = list(batches)
    pending = {b: state for b in listed if (state := read(b)) != 0}
    closed = Closed(len(listed), dict(pending))
    sent: dict[Batch, float] = {}
    refused: dict[Batch, str] = {}

    def probe() -> Observation:
        nonlocal pending
        # Until a first cancel is sent, the reading taken above is current.
        if sent:
            pending = {b: state for b in pending if (state := read(b)) != 0}
        for batch in pending:
            if batch not in sent or clock() - sent[batch] >= resend_s:
                sent[batch] = clock()
                try:
                    cancel(batch)
                    refused.pop(batch, None)
                except CALL_ERRORS as error:
                    refused[batch] = f"cancel failed: {error}"
        return Observation(not pending, f"{plural(len(pending), 'batch')} with a job open")

    pacing = {} if pause is None else {"pause": pause}
    with contextlib.suppress(DeadlineExceeded):
        wait_for(
            State("no job of the noted batches open", probe), patience_s, every_s, clock, **pacing
        )
    closed.left = {
        b: f"{state if isinstance(state, str) else plural(state, 'job')}, {refused[b]}"
        if b in refused
        else state
        for b, state in pending.items()
    }
    closed.took_s = clock() - started
    return closed


class Api:
    """The two calls of a close, on the dispatch and control listeners the host publishes."""

    def __init__(self, ports: Path = PORTS, status: Path = STATUS, timeout_s: float = CALL_S):
        listed = {p["name"]: p["host_port"] for p in yaml.safe_load(ports.read_text())["ports"]}
        self.dispatch = f"http://127.0.0.1:{listed['dispatch-api']}"
        self.control = f"http://127.0.0.1:{listed['control-api']}"
        self.ended = frozenset(yaml.safe_load(status.read_text())["terminal"])
        self.timeout_s = timeout_s

    def open_jobs(self, batch: Batch) -> int:
        """The jobs of the batch at a status that is not terminal. A batch with no row answers 404,
        as one whose submit the API refused or never read does, and has none."""
        url = f"{self.dispatch}/v1/tenants/{batch.tenant}/batches/{batch.key}"
        try:
            with urllib.request.urlopen(url, timeout=self.timeout_s) as answer:
                counts = json.load(answer)["counts"]
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return 0
            raise
        return sum(n for status, n in counts.items() if status not in self.ended)

    def cancel(self, batch: Batch) -> None:
        """Cancels every job of the batch, reading the answer to its end, a line per job."""
        url = f"{self.control}/v1/tenants/{batch.tenant}/batches/{batch.key}/cancel"
        body = json.dumps({"reason": REASON}).encode()
        call = urllib.request.Request(url, data=body, method="POST")
        call.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(call, timeout=self.timeout_s) as answer:
                answer.read()
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise


def plural(count: int, noun: str) -> str:
    if count == 1:
        return f"{count} {noun}"
    return f"{count} {noun}es" if noun.endswith("h") else f"{count} {noun}s"


def summary(scenario_id: str, closed: Closed) -> list[str]:
    """The lines a close prints: one for the scenario, then one per batch it left open."""
    if not closed.batches:
        return [f"closed {scenario_id}: no batch noted"]
    noted_ = plural(closed.batches, "batch")
    if not closed.cancelled:
        return [f"closed {scenario_id}: {noted_} noted, no job open"]
    jobs = sum(n for n in closed.cancelled.values() if isinstance(n, int))
    head = (
        f"closed {scenario_id}: cancelled {plural(jobs, 'job')} open in "
        f"{len(closed.cancelled)} of {noted_}"
    )
    if not closed.left:
        return [f"{head}, none open after {closed.took_s:.0f} s"]
    return [
        f"{head}, {plural(len(closed.left), 'batch')} still open after {closed.took_s:.0f} s"
    ] + [
        f"left open {scenario_id}: batch {b.key} of tenant {b.tenant}: "
        + (plural(state, "job") if isinstance(state, int) else state)
        for b, state in closed.left.items()
    ]
