"""The submit client: uploads the source bundles a run refers to, sends each call as one chunked
NDJSON body while the answer is read as it arrives, and writes the ledger around every call.

A `request` line is on disk before the first byte of its call, and an `entry` line is written as
its answer is read, so a client killed in the middle of a call leaves a ledger that `resume` can
finish: a call with an answer for every index is skipped, and any other is sent again whole, which
the API answers with `duplicate` for what it already holds.
"""

import hashlib
import http.client
import json
import socket
import subprocess
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

import dsy_keys
from dsy_artifactclient.keys import content_key, uri_of

from . import matrix
from .arrival import HoldDepthController, PlannedCall, plan, read_depth
from .control import Controller, Executor, Running, Scheduler
from .duplicate import Again, first_number, send_duplicates
from .http import CALL_TIMEOUT_S, HttpError, request
from .ledger import LedgerError, LedgerWriter, RunDir, read
from .models import (
    SEED_MAX,
    CallLine,
    EntryLine,
    NoteLine,
    RequestLine,
    RunLine,
    Scenario,
    Shape,
)
from .ports import Clock, Observer
from .reconcile import Reads
from .runner import Stop, SystemClock, run_hold_depth, run_open_loop
from .shapes import NO_RUN_ENTRY, bundle_bytes, template
from .verify import seed_of

API_CONTRACT = 3
SOURCE_NAME = "bundle.tar"
BACKOFF_S = (0.25, 0.5, 1.0, 2.0, 4.0)
CHUNK_BYTES = 16 * 1024
ONE_MILLION = 1_000_000


class ClientError(Exception):
    """A run the client cannot carry on: an upload the API refused, or a call it refused for a
    reason that waiting does not cure."""


class Changed(ClientError):
    """The scenario or a template differs from the `run` line of the run being resumed."""


def _canonical(document: Mapping) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode()


def now() -> datetime:
    return datetime.now(UTC)


def batch_key(scenario: str, run_id: str, call_index: int, point: str | None = None) -> str:
    return (
        f"{scenario}-{run_id}-{point}-{call_index}"
        if point
        else f"{scenario}-{run_id}-{call_index}"
    )


def is_faulty(call_index: int, fraction: float) -> bool:
    """Whether call `call_index` carries the entry with no Run class: the calls are spread evenly,
    `fraction` of them, and the same calls on every run."""
    parts = round(fraction * ONE_MILLION)
    return (call_index + 1) * parts // ONE_MILLION > call_index * parts // ONE_MILLION


class Sources:
    """The source bundles of a run by name and variant, built once, with the reference the API
    answers when it holds them."""

    def __init__(self) -> None:
        self._made: dict[tuple[str, int], tuple[bytes, dict]] = {}

    def get(self, name: str, variant: int) -> tuple[bytes, dict]:
        if (name, variant) not in self._made:
            data = bundle_bytes(None if variant == 0 else f"{name}-{variant}")
            sha256 = hashlib.sha256(data).hexdigest()
            reference = {
                "uri": uri_of("source", content_key("source", sha256)),
                "sha256": sha256,
                "size": len(data),
                "name": SOURCE_NAME,
                "kind": "source",
            }
            self._made[(name, variant)] = (data, reference)
        return self._made[(name, variant)]


def build_template(shape: Shape, reference: dict, faulty: bool) -> dict:
    """The template of one call: the shape's document with its compile tasks on the uploaded
    source, and on an entry with no Run class when the call is faulty."""
    document = template(shape)
    for task in document["tasks"].values():
        if task["type"] == "compile":
            task["params"]["source"] = reference
            if faulty:
                task["params"]["entry"] = NO_RUN_ENTRY
    return document


@dataclass(frozen=True)
class Built:
    document: dict
    sha256: str
    source_sha256: str


class Templates:
    def __init__(self, scenario: Scenario, sources: Sources | None = None):
        self.scenario = scenario
        self.sources = sources or Sources()
        shapes = {s.name: s for s in scenario.shapes}
        self.tenants = {t.name: t for t in scenario.tenants}
        self.shapes = {t.name: shapes[t.shape] for t in scenario.tenants}
        self._cache: dict[tuple[str, int, bool], Built] = {}
        self._points = {
            p.name: Templates(p.scenario, self.sources) for p in matrix.points(scenario)
        }

    def of(self, call: PlannedCall) -> Built:
        if self._points:
            return self._points[call.point].of(call)
        shape = self.shapes[call.tenant]
        faulty = is_faulty(call.call_index, shape.bundle.fault)
        key = (call.tenant, call.variant, faulty)
        if key not in self._cache:
            _, reference = self.sources.get(shape.bundle.name, call.variant)
            document = build_template(shape, reference, faulty)
            self._cache[key] = Built(
                document, hashlib.sha256(_canonical(document)).hexdigest(), reference["sha256"]
            )
        return self._cache[key]

    def hashes(self, calls: Sequence[PlannedCall] | None) -> list[str]:
        """The template sha256 of each call of a planned schedule, or of each variant of each
        tenant when there is none, because a hold-depth run does not know its calls yet."""
        if calls is None:
            calls = [
                PlannedCall(0, name, name, 0, 1, 0, v)
                for name, shape in self.shapes.items()
                for v in range(shape.bundle.variants)
            ]
        return [self.of(c).sha256 for c in calls]

    def uploads(self, calls: Iterable[PlannedCall]) -> list[tuple[str, int]]:
        """The distinct (tenant, variant) pairs the calls need, in the order they first appear."""
        return list(dict.fromkeys((c.tenant, c.variant) for c in calls))


def _post(
    url: str,
    lines: Iterable[bytes],
    on_answer: Callable[[dict], None],
    timeout_s: float = CALL_TIMEOUT_S,
) -> tuple[int, dict]:
    """Posts the lines as one chunked NDJSON body and hands each answer line to `on_answer` as it
    arrives. Returns the HTTP status and, on a refusal, its JSON body. A connection that goes
    mid-answer returns 200, and the caller sees it in the lines it did not get."""
    parts = urlsplit(url)
    try:
        sock = socket.create_connection((parts.hostname, parts.port), timeout=timeout_s)
    except OSError as error:
        raise HttpError(f"{parts.netloc} unreachable: {error}") from error
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    failure: list[BaseException] = []

    def send() -> None:
        try:
            sock.sendall(
                f"POST {parts.path} HTTP/1.1\r\nHost: {parts.netloc}\r\n"
                "Content-Type: application/x-ndjson\r\nTransfer-Encoding: chunked\r\n\r\n".encode()
            )
            pending, size = [], 0
            for line in lines:
                pending.append(line)
                size += len(line)
                if size >= CHUNK_BYTES:
                    sock.sendall(b"%x\r\n%b\r\n" % (size, b"".join(pending)))
                    pending, size = [], 0
            if pending:
                sock.sendall(b"%x\r\n%b\r\n" % (size, b"".join(pending)))
            sock.sendall(b"0\r\n\r\n")
        except OSError:
            # The server ended the call and closed, so the rest of the body has nowhere to go.
            pass
        except BaseException as error:
            failure.append(error)

    sender = threading.Thread(target=send, daemon=True)
    sender.start()
    status, refusal = 0, {}
    try:
        response = http.client.HTTPResponse(sock)
        response.begin()
        status = response.status
        if status != 200:
            try:
                refusal = json.loads(response.read() or b"{}")
            except ValueError:
                refusal = {}
        else:
            while text := response.readline():
                on_answer(json.loads(text))
    except (OSError, http.client.HTTPException, ValueError):
        # The connection went with the server.
        pass
    finally:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()
        sender.join(timeout_s)
    if failure:
        raise failure[0]
    return status, refusal


@dataclass
class Outcome:
    """How one attempt at a call ended."""

    outcome: str
    code: str | None = None
    status: int | None = None
    answered: int = 0
    message: str = ""


@dataclass
class Submitter:
    """Sends the calls of one run to the dispatch API and writes their ledger lines."""

    scenario: Scenario
    run_id: str
    endpoint: str
    ledger: LedgerWriter
    templates: Templates
    clock: Clock = field(default_factory=SystemClock)
    backoff_s: Sequence[float] = BACKOFF_S
    on_answered: Callable[[PlannedCall, int], None] | None = None
    attempts: dict[int, int] = field(default_factory=dict)
    unresolved: list[int] = field(default_factory=list)
    mismatches: list[str] = field(default_factory=list)
    sent: list[PlannedCall] = field(default_factory=list)
    last_entry_at: float | None = None

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        self._uploaded: set[tuple[str, str]] = set()

    @property
    def base(self) -> str:
        return f"http://{self.endpoint}"

    def upload(self, tenant: str, variant: int) -> None:
        """Puts the bundle of the tenant's shape at `variant` into the API, created or already
        present, so a batch never refers to a source the API does not hold."""
        shape = self.templates.shapes[tenant]
        data, reference = self.templates.sources.get(shape.bundle.name, variant)
        if (tenant, reference["sha256"]) in self._uploaded:
            return
        url = f"{self.base}/v1/tenants/{quote(tenant)}/objects/source/{reference['sha256']}"
        status, answer = request(url, "PUT", data)
        if status not in (200, 201):
            raise ClientError(f"the upload of {shape.bundle.name} answered {status}: {answer}")
        if answer.get("reference") != reference:
            raise ClientError(f"the API holds {answer.get('reference')}, not {reference}")
        self._uploaded.add((tenant, reference["sha256"]))

    def send(
        self,
        call: PlannedCall,
        planned_at: int,
        sent_at: int,
        span: tuple[int, int] | None = None,
        again: Again | None = None,
    ) -> None:
        """Sends one call and returns when it is answered, resending it after a refusal for too
        many calls, and once after it ends early. `span` is the first and last index of a call
        that is sent again, as its first `request` line recorded them."""
        first, last = span or (0, call.entries - 1)
        if again is None:
            with self._lock:
                self.sent.append(call)
        refusals, resent = 0, False
        while True:
            outcome = self._attempt(call, planned_at, sent_at, first, last, again)
            if outcome.outcome == "answered":
                return
            if outcome.outcome == "refused":
                if outcome.code != "TOO_MANY_CALLS" or refusals >= len(self.backoff_s):
                    raise ClientError(
                        f"call {call.call_index} refused with {outcome.code} "
                        f"after {refusals + 1} attempts: {outcome.message}"
                    )
                self.clock.sleep(self.backoff_s[refusals])
                refusals += 1
            elif not resent:
                resent = True
                self.clock.sleep(self.backoff_s[0])
            else:
                with self._lock:
                    self.unresolved.append(call.call_index)
                return

    def _attempt(
        self,
        call: PlannedCall,
        planned_at: int,
        sent_at: int,
        first: int,
        last: int,
        again: Again | None = None,
    ) -> Outcome:
        built = self.templates.of(call)
        tenant = self.templates.tenants[call.tenant]
        key = batch_key(self.scenario.name, self.run_id, call.call_index, call.point)
        number = again.call_index if again else call.call_index
        with self._lock:
            attempt = self.attempts.get(number, 0)
            self.attempts[number] = attempt + 1
        call_id = str(number) if attempt == 0 else f"{number}.{attempt}"
        self.ledger.append(
            RequestLine(
                kind="request",
                ts=now(),
                run_id=self.run_id,
                call_id=call_id,
                group=call.group,
                call_index=number,
                batch_key=key,
                tenant=call.tenant,
                point=call.point,
                entries=last - first + 1,
                first_index=first,
                last_index=last,
                job_base=call.job_base,
                template_sha256=built.sha256,
                source_sha256=[built.source_sha256],
                priority_class=tenant.priority_class,
                job_class=tenant.job_class,
                planned_at=planned_at,
                sent_at=sent_at,
                batch_id=dsy_keys.batch_id(call.tenant, key),
            )
        )
        shape = self.templates.shapes[call.tenant]
        header = {
            "batch_key": key,
            "template": built.document,
            "priority_class": tenant.priority_class,
            "job_class": tenant.job_class,
        }
        seen = {"summary": False, "error": None, "answered": 0}

        def on_answer(line: dict) -> None:
            if "summary" in line:
                seen["summary"] = True
            elif "error" in line:
                seen["error"] = line["error"].get("code") or "UNKNOWN"
            else:
                index = line.get("index")
                index = first + seen["answered"] if index is None else index
                seen["answered"] += 1
                entry = EntryLine(
                    kind="entry",
                    ts=now(),
                    run_id=self.run_id,
                    call_id=call_id,
                    batch_key=key,
                    index=index,
                    key=f"{key}/{index}",
                    job_id=line.get("job_id"),
                    outcome=line["outcome"],
                    reason=line.get("reason"),
                    status=line.get("status"),
                    trace_id=line.get("trace_id"),
                )
                self.ledger.append(entry)
                with self._lock:
                    stamp = entry.ts.timestamp()
                    self.last_entry_at = max(self.last_entry_at or stamp, stamp)
                if again and (difference := again.expect(entry)):
                    self._mismatch(f"{entry.key}: {difference}")
                if self.on_answered:
                    self.on_answered(call, seen["answered"])

        url = f"{self.base}/v1/tenants/{quote(call.tenant)}/batches"
        body = self._body(call, header, shape, first, last, again is not None and again.conflict)
        try:
            status, refusal = _post(url, body, on_answer)
        except HttpError:
            self._call_line(call_id, "ended", None, "CONNECTION_LOST")
            return Outcome("ended", "CONNECTION_LOST", answered=seen["answered"])
        if status == 0:
            self._call_line(call_id, "ended", None, "CONNECTION_LOST")
            return Outcome("ended", "CONNECTION_LOST", answered=seen["answered"])
        if status != 200:
            code = refusal.get("code") or "UNKNOWN"
            self._call_line(call_id, "refused", status, code)
            return Outcome("refused", code, status, message=refusal.get("message") or "")
        if seen["summary"]:
            self._call_line(call_id, "answered", None, None)
            return Outcome("answered", answered=seen["answered"])
        code = seen["error"] or "CONNECTION_LOST"
        self._call_line(call_id, "ended", None, code)
        return Outcome("ended", code, answered=seen["answered"])

    def _mismatch(self, text: str) -> None:
        with self._lock:
            self.mismatches.append(text)
        self.ledger.append(
            NoteLine(kind="note", ts=now(), run_id=self.run_id, text=f"unexpected: {text}")
        )

    def _call_line(self, call_id: str, outcome: str, status: int | None, code: str | None) -> None:
        self.ledger.append(
            CallLine(
                kind="call",
                ts=now(),
                run_id=self.run_id,
                call_id=call_id,
                outcome=outcome,
                http_status=status,
                reason=code,
            )
        )

    def _body(
        self,
        call: PlannedCall,
        header: dict,
        shape: Shape,
        first: int,
        last: int,
        conflict: bool = False,
    ) -> Iterator[bytes]:
        yield (json.dumps(header, separators=(",", ":")) + "\n").encode()
        for index in range(first, last + 1):
            seed = seed_of(self.scenario.seed, call.job_base + index)
            entry = {
                "index": index,
                "seed": (seed + 1) & SEED_MAX if conflict else seed,
                "parameters": shape.parameters,
            }
            yield (json.dumps(entry, separators=(",", ":")) + "\n").encode()


def git_sha() -> str | None:
    try:
        found = subprocess.run(
            ["git", "-C", str(Path(__file__).parent), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return found.stdout.strip() or None if found.returncode == 0 else None


def check_ready(endpoint: str) -> None:
    status, _ = request(f"http://{endpoint}/readyz")
    if status != 200:
        raise HttpError(f"{endpoint} is not ready: /readyz answered {status}")


def _planned(scenario: Scenario) -> list[PlannedCall] | None:
    if scenario.arrival.kind == "hold-depth":
        return None
    return matrix.plan(scenario) if scenario.points else plan(scenario)


def _answered(lines: Sequence) -> dict[str, set[int]]:
    found: dict[str, set[int]] = {}
    for line in lines:
        if line.kind == "entry":
            found.setdefault(line.batch_key, set()).add(line.index)
    return found


def _recorded(scenario: Scenario, templates: Templates, requests: list[RequestLine]):
    """The calls of a hold-depth run as its `request` lines recorded them, each with the span it
    was first sent with. Its variant is the one whose source the line names."""
    sources = {
        (t, v): templates.sources.get(templates.shapes[t].bundle.name, v)[1]["sha256"]
        for t, shape in templates.shapes.items()
        for v in range(shape.bundle.variants)
    }
    calls = []
    for line in requests:
        variant = next(
            v for (t, v), sha in sources.items() if t == line.tenant and sha in line.source_sha256
        )
        calls.append(
            PlannedCall(
                line.call_index, line.tenant, line.group, 0, line.entries, line.job_base, variant
            )
        )
    return calls


class _Live:
    """The writer of a run, with the lines it has written kept in `lines` for the scheduled
    controls to read. A run without controls does not use it, so a 100,000 entry call is not held
    in memory."""

    def __init__(self, writer: LedgerWriter, lines: list):
        self.writer, self.lines = writer, lines

    def append(self, line) -> None:
        self.writer.append(line)
        self.lines.append(line)


@dataclass
class Result:
    run_id: str
    calls: int
    unresolved: list[int]
    mismatches: list[str] = field(default_factory=list)
    stopped: bool = False


def execute(
    scenario: Scenario,
    run_id: str,
    endpoint: str,
    directory: RunDir,
    *,
    resume: bool = False,
    allow_backlog: bool = False,
    observe: Callable[[LedgerWriter], Observer] | None = None,
    clock: Clock | None = None,
    backoff_s: Sequence[float] = BACKOFF_S,
    control_endpoint: str | None = None,
    sources: Sources | None = None,
    stop: Stop | None = None,
) -> Result:
    """Runs a scenario: writes its `scenario.json` copy and its `run` line before the first
    request, uploads the bundles, sends the calls, and writes the ledger as it goes. With `resume`
    the run directory already holds the run, and only what its ledger shows unanswered is sent.
    `sources` builds the bundles the templates name, the workload library's by default.

    The `controls` of the scenario fire at their offsets from the start of the run, while the calls
    go, through the control listener at `control_endpoint`, and the run returns after the last.

    `observe` builds the run's observer on the ledger writer, so its notes join the ledger, and
    its `close` runs however the run ends.

    A set `stop` ends the run early: no call, duplicate or control starts after it, every call that
    started is answered and written, a `note` line records the stop and the ledger is flushed before
    the observer's end, and `calls` counts the calls that were sent."""
    if scenario.controls and control_endpoint is None:
        raise ClientError("the scenario has controls, so a control endpoint is needed")
    clock = clock or SystemClock()
    stop = stop or Stop()
    templates = Templates(scenario, sources)
    planned = _planned(scenario)
    document = scenario.model_dump(mode="json", by_alias=True)
    hashes = templates.hashes(planned)
    lines, _ = read(directory.ledger) if resume else ([], None)
    started = now()
    if resume:
        run_line = next((x for x in lines if x.kind == "run"), None)
        if run_line is None:
            raise Changed("the ledger has no run line")
        try:
            digest = directory.write_scenario(document)
        except LedgerError as error:
            raise Changed("the scenario differs from the run's own copy") from error
        if digest != run_line.scenario_sha256:
            raise Changed("the scenario differs from the run line's")
        if hashes != run_line.templates:
            raise Changed("a template differs from the run line's")
    else:
        digest = directory.write_scenario(document)
        run_line = RunLine(
            kind="run",
            ts=started,
            run_id=run_id,
            scenario=scenario.name,
            scenario_sha256=digest,
            templates=hashes,
            points=[p.name for p in matrix.points(scenario)],
            seed=scenario.seed,
            git_sha=git_sha(),
            api_contract=API_CONTRACT,
            endpoint=endpoint,
            started=started,
        )
    begun = clock.now()
    with LedgerWriter.open(directory.ledger) as writer, ExitStack() as observing:
        ledger = _Live(writer, list(lines)) if scenario.controls else writer
        submitter = Submitter(
            scenario, run_id, endpoint, ledger, templates, clock=clock, backoff_s=backoff_s
        )
        if not resume:
            ledger.append(run_line)
        observer = observe(ledger) if observe else None
        if observer:
            observing.callback(observer.close)
            observer.before_run(run_line.model_dump(mode="json"))
        running = None
        if scenario.controls:
            control_base = f"http://{control_endpoint}"
            executor = Executor(
                ledger.lines, writer, directory, Controller(control_base),
                Reads(submitter.base, control_base),
                observers=[observer] if observer else (), clock=clock,
            )  # fmt: skip
            elapsed = (started - run_line.started).total_seconds()
            running = Running(Scheduler(scenario, executor, clock=clock), begun - elapsed, stop)
        try:
            if resume:
                work, spans, everything = _resume_work(
                    scenario, templates, lines, planned, submitter, ledger
                )
                _send_all(submitter, work, spans, scenario, stop)
                total = len(work)
                if not any(
                    x.kind == "request" and x.call_index >= first_number(everything) for x in lines
                ):
                    send_duplicates(submitter, everything, scenario.duplicates, begun, stop)
            elif planned is None:
                total = _hold(scenario, submitter, ledger, run_id, allow_backlog, clock, stop)
            else:
                for tenant, variant in templates.uploads(planned):
                    submitter.upload(tenant, variant)
                for group in matrix.in_turn(planned):
                    if stop.is_set():
                        break
                    run_open_loop(
                        group, submitter.send, calls_in_flight=scenario.arrival.calls_in_flight,
                        clock=clock, stop=stop,
                    )  # fmt: skip
                total = len(planned)
            if not resume:
                send_duplicates(
                    submitter, sorted(submitter.sent, key=lambda c: c.call_index),
                    scenario.duplicates, begun, stop,
                )  # fmt: skip
        except BaseException:
            if running:
                running.stop.set()
            raise
        if running:
            running.finish()
        if stopped := stop.is_set():
            total = len(submitter.sent)
            ledger.append(
                NoteLine(
                    kind="note", ts=now(), run_id=run_id,
                    text=f"stopped: {total} calls sent, none after the stop",
                )
            )  # fmt: skip
        # The observer's end can take minutes, and whoever stopped the run may kill it meanwhile.
        writer.flush()
        if observer:
            ended = {}
            if submitter.last_entry_at is not None:
                ended["last_entry_at"] = submitter.last_entry_at
            observer.after_run(run_line.model_dump(mode="json") | ended)
    return Result(run_id, total, sorted(submitter.unresolved), submitter.mismatches, stopped)


def _send_all(
    submitter: Submitter, work: list[PlannedCall], spans, scenario: Scenario, stop: Stop
) -> None:
    for tenant, variant in submitter.templates.uploads(work):
        submitter.upload(tenant, variant)
    if not work:
        return

    def send(call: PlannedCall, planned_at: int, sent_at: int) -> None:
        submitter.send(call, planned_at, sent_at, spans.get(call.call_index))

    for group in matrix.in_turn(work):
        if stop.is_set():
            return
        start = min(c.offset_us for c in group)
        rebased = [replace(c, offset_us=c.offset_us - start) for c in group]
        run_open_loop(
            rebased, send, calls_in_flight=scenario.arrival.calls_in_flight,
            clock=submitter.clock, stop=stop,
        )  # fmt: skip


def _resume_work(scenario, templates, lines, planned, submitter, ledger):
    """The calls a resumed run still owes: those never requested, and those with an index that has
    no `entry` line, which go again with the span their first `request` line recorded."""
    first_request: dict[int, RequestLine] = {}
    for line in lines:
        if line.kind == "request":
            first_request.setdefault(line.call_index, line)
            submitter.attempts[line.call_index] = submitter.attempts.get(line.call_index, 0) + 1
    calls = (
        planned
        if planned is not None
        else _recorded(scenario, templates, list(first_request.values()))
    )
    answered = _answered(lines)
    work, spans, skipped = [], {}, 0
    for call in calls:
        recorded = first_request.get(call.call_index)
        if recorded is None:
            work.append(call)
            continue
        key = batch_key(scenario.name, submitter.run_id, call.call_index, call.point)
        wanted = set(range(recorded.first_index, recorded.last_index + 1))
        if wanted <= answered.get(key, set()):
            skipped += 1
            continue
        spans[call.call_index] = (recorded.first_index, recorded.last_index)
        work.append(call)
    ledger.append(
        NoteLine(
            kind="note",
            ts=now(),
            run_id=submitter.run_id,
            text=f"resumed: {skipped} calls answered in full are skipped, {len(work)} are sent",
        )
    )
    return work, spans, calls


def _hold(scenario, submitter, ledger, run_id, allow_backlog, clock, stop) -> int:
    base = submitter.base
    classes = {t.name: (t.priority_class,) for t in scenario.tenants}
    controller = HoldDepthController(
        scenario,
        lambda tenant, _: read_depth(lambda path: request(base + path), tenant, classes[tenant]),
    )
    submitter.on_answered = controller.answered
    for tenant, variant in submitter.templates.uploads(
        PlannedCall(0, t.name, t.name, 0, 1, 0, v)
        for t in scenario.tenants
        for v in range(submitter.templates.shapes[t.name].bundle.variants)
    ):
        submitter.upload(tenant, variant)
    run_hold_depth(
        controller, submitter.send, ledger=ledger, run_id=run_id, allow_backlog=allow_backlog,
        clock=clock, stop=stop,
    )  # fmt: skip
    return len(submitter.attempts)
