"""The logic of N.3: a controller process is killed in one of the nine windows of its code, and the
jobs of the call it was serving are checked to be neither lost nor doubled once it is back.

`WINDOWS` maps each catalogue id to the code point of its window. Every function takes the reads
and the injections it makes as arguments, so the verdict runs against fakes in the unit tests, and
the test module wires it to the cluster.
"""

import http.client
import json
import socket
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

from ...clients import api
from .broker import TERMINAL, Verdict, poll
from .harness import Run

# The state a kill waits for is read this often. A window that a step passes in a few milliseconds
# is only caught by a poll this short.
OBSERVE_EVERY_S = 0.05
SAMPLE_EVERY_S = 2.0
# A read of a call's workflows lists them in pages of 50, and a read of the intake queues scrapes
# the broker, so the waits on them read less often.
READ_EVERY_S = 5.0
INVARIANTS = ("no_job_lost", "no_job_doubled", "caps_hold")


@dataclass(frozen=True)
class Window:
    id: str
    step: str
    target: str
    code_point: str


WINDOWS = {
    w.id: w
    for w in (
        Window(
            "crash_window_manifest",
            "manifest",
            "dispatch",
            "dsy_dispatchapi.submit._Call._put_manifest, after the object is stored and before "
            "the index transaction commits",
        ),
        Window(
            "crash_window_links",
            "links",
            "dispatch",
            "dsy_dispatchapi.submit._Call._link, after the link transaction commits",
        ),
        Window(
            "crash_window_rows",
            "rows",
            "dispatch",
            "dsy_dispatchapi.submit._Call._insert, after the rows and accepted events commit and "
            "before the answer lines are written",
        ),
        Window(
            "crash_window_answer",
            "answer",
            "dispatch",
            "dsy_dispatchapi.submit._Call._write of the entry answers, after they are written "
            "and before the publish",
        ),
        Window(
            "crash_window_publish",
            "publish",
            "dispatch",
            "dsy_dispatchapi.publish.Publisher._receipt, entered after the broker confirmed the "
            "publish and before the receipt is written",
        ),
        Window(
            "crash_window_receipt",
            "receipt",
            "dispatch",
            "dsy_dispatchapi.publish.Publisher._receipt, after the first receipt commits and "
            "before the next publish",
        ),
        Window(
            "crash_window_claim",
            "claim",
            "admission",
            "dsy_admission.intake.Intake._admit, after claim moved the row to admitted and "
            "before start is called",
        ),
        Window(
            "crash_window_start_ack",
            "start_ack",
            "admission",
            "dsy_admission.intake.Intake._admit, after start returned and before the delivery "
            "is acknowledged",
        ),
        Window(
            "crash_window_grant",
            "grant",
            "dispatch",
            "dsy_dispatchapi.control.control_job, after the request commits and before the "
            "retrier signals the workflow",
        ),
    )
}


class Call:
    """A submit call that sends its body from a thread while another reads the answer lines into
    `answers` as they arrive, so a test sees the lines a pod answered before it was killed. A
    connection the server drops ends the call with the lines it got, and `error` holds a call the
    server refused."""

    def __init__(self, url: str, lines: Iterable[bytes], timeout_s: float = 300.0):
        self.answers: list[dict] = []
        self.error: str | None = None
        self._url, self._lines, self._timeout_s = url, api.noting(url, lines), timeout_s
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        parts = urlsplit(self._url)
        try:
            sock = socket.create_connection((parts.hostname, parts.port), timeout=self._timeout_s)
        except OSError as error:
            self.error = str(error)
            return

        def send() -> None:
            try:
                sock.sendall(
                    f"POST {parts.path} HTTP/1.1\r\nHost: {parts.netloc}\r\n"
                    "Content-Type: application/x-ndjson\r\n"
                    "Transfer-Encoding: chunked\r\n\r\n".encode()
                )
                for line in self._lines:
                    sock.sendall(b"%x\r\n%b\r\n" % (len(line), line))
                sock.sendall(b"0\r\n\r\n")
            except OSError:
                # The server ended the call and closed, so the rest of the body has nowhere to go.
                pass

        sender = threading.Thread(target=send, daemon=True)
        sender.start()
        try:
            response = http.client.HTTPResponse(sock)
            response.begin()
            if response.status != 200:
                self.error = f"{self._url} answered {response.status}"
                return
            while text := response.readline():
                self.answers.append(json.loads(text))
        except (OSError, http.client.HTTPException):
            pass
        finally:
            sender.join(self._timeout_s)
            sock.close()

    def join(self, timeout_s: float | None = None) -> None:
        self._thread.join(timeout_s)

    def accepted(self) -> list[str]:
        return [a["job_id"] for a in self.answers if a.get("outcome") == "accepted"]


class Sampler:
    """The largest value `read` gave while it ran, sampled on its own thread."""

    def __init__(self, read: Callable[[], float], every_s: float = SAMPLE_EVERY_S):
        self._read, self._every_s = read, every_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.peak = 0.0

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.peak = max(self.peak, self._read())
            except Exception:  # noqa: BLE001
                # A sample that cannot be read, as while a pod restarts, is missing, not zero.
                pass
            self._stop.wait(self._every_s)

    def __enter__(self) -> "Sampler":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join()


def settle_to(
    ids: list[str],
    status: Callable[[str], str],
    workflows: Callable[[list[str]], Counter],
    ended_s: float,
    expect: tuple[str, ...],
    drained: Callable[[], bool] = lambda: True,
) -> tuple[dict[str, bool], list[str]]:
    """Waits for every job to end and for `drained`, then answers whether none is lost (each ended
    with a status of `expect`) and none is doubled (one workflow each, no id twice). Returns them
    with the sentences that say what was read. Raises TimeoutError when a job does not end.

    `drained` says no message is left on the intake queues, so a message published again after the
    crash has reached admission before the workflows are counted. A queue that still holds one
    when the time runs out leaves the doubling unproven, which fails `no_job_doubled`."""

    def ended(job_id: str) -> str | None:
        # A busy cluster resets a connection now and then: the read is taken again.
        try:
            state = status(job_id)
        except OSError:
            return None
        return state if state in TERMINAL else None

    end = time.monotonic() + ended_s
    final = {
        job_id: poll(
            lambda j=job_id: ended(j), max(end - time.monotonic(), 0.0), f"end of job {job_id}"
        )
        for job_id in ids
    }
    try:
        poll(drained, max(end - time.monotonic(), 0.0), "intake queue drained", READ_EVERY_S)
        held = []
    except TimeoutError as error:
        held = [str(error)]
    found = workflows(ids)
    lost = [j for j, s in final.items() if s not in expect]
    doubled = [j for j in ids if found[j] != 1] + [j for j, n in Counter(ids).items() if n > 1]
    ends = ", ".join(f"{n} {state}" for state, n in sorted(Counter(final.values()).items()))
    return (
        {"no_job_lost": not lost, "no_job_doubled": not doubled and not held},
        [
            f"{len(ids)} jobs ended: {ends}",
            f"workflows per job: {sorted(set(found[j] for j in ids))}",
            *held,
        ],
    )


def every_started(ids: list[str], workflows: Callable[[list[str]], Counter]) -> bool:
    found = workflows(ids)
    return all(found[j] >= 1 for j in ids)


def crash_window(
    run: Run,
    window: Window,
    *,
    begin: Callable[[], list[str]],
    observed: Callable[[], str | None],
    kill: Callable[[], None],
    ready: Callable[[], bool],
    recover: Callable[[], None],
    restored: Callable[[], bool],
    status: Callable[[str], str],
    workflows: Callable[[list[str]], Counter],
    live: Callable[[], float],
    cap: Callable[[], float],
    expect: tuple[str, ...],
    wait_s: float,
    bound_s: float,
    ended_s: float,
    stop: Callable[[], object] | None = None,
    drained: Callable[[], bool] = lambda: True,
) -> Verdict:
    """The calls of one scenario begin, `observed` names the state the window waits for as soon as
    it holds, and the pod is force deleted. Once its replacement is ready, `recover` repeats what a
    client does (the call is sent again) and `restored` says the controller has caught up (every
    row is published, a control request delivered, every claimed job started). The scenario passes
    when every job ended with a status of `expect`, each with one workflow, and the live jobs never
    passed the cap. A state that never held is `not_reachable`, and a job that never ended fails it.

    A scenario whose call holds more jobs than the pool runs in `ended_s` passes `stop`, which
    cancels the jobs of the call still running. It is sent once every job has its workflow,
    because a job cancelled before admission starts it ends with none, and `expect` then holds
    `cancelled` too."""
    ids = begin()
    run.observe(f"{window.step}: {window.code_point}")
    try:
        seen = poll(observed, wait_s, f"state for {window.id}", OBSERVE_EVERY_S)
    except TimeoutError as error:
        run.observe(str(error))
        return Verdict("not_reachable", dict.fromkeys(INVARIANTS, True), None)
    run.observe(f"the pod was deleted when {seen}")
    with Sampler(live) as sampler:
        run.disrupt()
        kill()
        try:
            poll(ready, bound_s, "the replacement pod ready")
            recover()
            poll(restored, bound_s, "the controller caught up")
        except TimeoutError as error:
            run.observe(str(error))
            return Verdict("fail", {**dict.fromkeys(INVARIANTS, True), "no_job_lost": False}, None)
        recovered = time.time()
        try:
            if stop is not None:
                poll(
                    lambda: every_started(ids, workflows),
                    ended_s,
                    "workflow for every job",
                    READ_EVERY_S,
                )
                run.observe(f"every job had its workflow, and the cancel answered {stop()}")
            invariants, said = settle_to(ids, status, workflows, ended_s, expect, drained)
        except TimeoutError as error:
            run.observe(str(error))
            return Verdict(
                "fail", {**dict.fromkeys(INVARIANTS, True), "no_job_lost": False}, recovered
            )
    ceiling = cap()
    invariants["caps_hold"] = ceiling > 0 and sampler.peak <= ceiling
    for sentence in said:
        run.observe(sentence)
    run.observe(f"live-job cap {ceiling:.0f}, largest live jobs sampled {sampler.peak:.0f}")
    return Verdict("pass", invariants, recovered)
