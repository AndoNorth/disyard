"""An in-process dispatch and control API on the loopback, which answers every route of
contracts/api/routes.yaml from the models of dsy_dispatchapi, so a lane tests against it without a
cluster, and so `tests/test_conformance.py` can hold it to the deployed API.

It keeps jobs in memory and has no workflow: a job stays at `accepted` until a test sets its
status, and a control call moves a job as the control table does for a row with no workflow.
It does not validate a template or the parameters of an entry, and it accepts a source upload of
any bytes. A failure, a delay, a depth series and a status are scripted by the test.
"""

import bisect
import hashlib
import itertools
import os
import re
import socket
import threading
import time
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote

import dsy_keys
import yaml
from dsy_artifactclient.keys import HASH, attempt_key, content_key, uri_of
from dsy_dispatchapi.contract import canonical, reasons, routes
from dsy_dispatchapi.keys import identify, job_key
from dsy_dispatchapi.limits import CallSlots, Limits, TooManyCalls
from dsy_dispatchapi.models import (
    CONTRACT,
    HEADER_LINE_MAX_BYTES,
    PAGE_MAX,
    BatchSummary,
    ControlAnswer,
    ControlRequest,
    ControlSummary,
    DeadLetter,
    Depth,
    EntryAnswer,
    EntryError,
    ErrorBody,
    ErrorLine,
    Health,
    JobLine,
    JobPage,
    JobStatus,
    ObjectAnswer,
    SubmitSummary,
    SummaryLine,
)
from dsy_dispatchapi.ndjson import Reader, Rejected, Stop, Writer, request_body
from dsy_events.models import UUID_PATTERN, ContentReference, ResultReference
from dsy_workflow.models import StatusQuery, TaskStatus
from pydantic import BaseModel, ValidationError

from .store import FakeStore, sha256_of

STATUS = yaml.safe_load((CONTRACT / "status.yaml").read_text())
TERMINAL = frozenset(STATUS["terminal"])
HTTP = {row.code: row.http for row in reasons().reasons}
SOURCE_NAME, INDEX_NAME = "bundle.tar", "index.jsonl"
ACTIONS = ("cancel", "terminate", "pause", "resume")
TARGET = {"cancel": "cancelled", "terminate": "terminated"}
# What a stopped job reads as while the action is outstanding.
VIEWS = {"cancel": "cancelling", "pause": "pausing"}
OBJECT_CAP = 128 * 1024 * 1024
LINGER_S = 2.0
PROBES = frozenset({"healthz", "readyz"})

# The name of each route, by method and path, for counting calls and scripting failures.
ROUTE_NAMES = {
    ("PUT", "/v1/tenants/{tenant}/objects/{kind}/{sha256}"): "upload",
    ("POST", "/v1/tenants/{tenant}/batches"): "submit",
    ("GET", "/v1/tenants/{tenant}/batches/{batch_key}"): "batch",
    ("GET", "/v1/tenants/{tenant}/batches/{batch_key}/jobs"): "jobs",
    ("GET", "/v1/tenants/{tenant}/depth"): "depth",
    ("GET", "/v1/tenants/{tenant}/jobs/{job_id}"): "job",
    ("POST", "/v1/tenants/{tenant}/jobs/{job_id}/{action}"): "control-job",
    ("POST", "/v1/tenants/{tenant}/batches/{batch_key}/{action}"): "control-batch",
    ("GET", "/healthz"): "healthz",
    ("GET", "/readyz"): "readyz",
}
PARAM = re.compile(r"^\{(\w+)\}$")


class Refused(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


class _Ended(Exception):
    """The call stops with a reason code after the entries answered so far."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


class _Dropped(Exception):
    """The connection goes with no further line, as a killed server's does."""


@dataclass
class _Failure:
    code: str | None
    times: int | None
    after_entries: int | None
    drop: bool


@dataclass
class FakeJob:
    job_id: str
    tenant: str
    key: str
    batch_key: str
    batch_id: str
    seed: int
    fingerprint: str
    priority_class: str
    job_class: str
    trace_id: str
    statuses: list[str] = field(default_factory=lambda: ["accepted"])
    requested_action: str | None = None
    control_seq: int = 0
    published: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    terminal_at: datetime | None = None
    results: list[ResultReference] = field(default_factory=list)
    dead_letter: DeadLetter | None = None
    workflow: bool = False
    refuses_patch: str | None = None
    last_refusal: str | None = None

    @property
    def status(self) -> str:
        return self.statuses[0]

    def move(self, status: str) -> None:
        self.statuses = [status]
        self.updated_at = datetime.now(UTC)
        self.terminal_at = self.updated_at if status in TERMINAL else None

    def advance(self) -> None:
        """Moves to the next scripted status, if there is one."""
        if len(self.statuses) > 1:
            rest = self.statuses[1:]
            self.move(rest[0])
            self.statuses = rest

    @property
    def view(self) -> str | None:
        if self.status in TERMINAL:
            return None
        if self.requested_action == "pause" and self.status not in ("admitted", "running"):
            return None
        return VIEWS.get(self.requested_action or "")


class _Batch:
    def __init__(self) -> None:
        self.jobs: dict[str, FakeJob] = {}
        self._ordered: list[str] | None = None

    def add(self, job: FakeJob) -> None:
        self.jobs[job.job_id] = job
        self._ordered = None

    def drop(self, job_id: str) -> None:
        del self.jobs[job_id]
        self._ordered = None

    def ordered(self) -> list[str]:
        if self._ordered is None:
            self._ordered = sorted(self.jobs)
        return self._ordered


class FakeApi:
    """The dispatch listener and the control listener, each on its own loopback port.

    `calls` counts the requests of each route name (the values of ROUTE_NAMES), refused ones
    included. With `null`, a submit answers every entry `accepted` and keeps nothing, so a client's
    own ceiling can be measured.
    """

    def __init__(
        self,
        *,
        null: bool = False,
        tenants: Iterable[str] = ("acme", "e2e"),
        priority_classes: Iterable[str] = ("standard",),
        job_classes: Iterable[str] = ("short", "long"),
        limits: Limits | None = None,
        latency_s: float = 0.0,
        chunk_delay_s: float = 0.0,
    ):
        self.null = null
        self.tenants = frozenset(tenants)
        self.priority_classes = frozenset(priority_classes)
        self.job_classes = frozenset(job_classes)
        self.limits = limits or Limits()
        self.latency_s = latency_s
        self.chunk_delay_s = chunk_delay_s
        self.ready = True
        self.store = FakeStore()
        self.calls: Counter[str] = Counter()
        self.headers: list = []
        self._lock = threading.RLock()
        self._batches: dict[tuple[str, str], _Batch] = {}
        self._jobs: dict[tuple[str, str], FakeJob] = {}
        self._patches: dict[tuple[str, str], list[dict]] = {}
        self._failures: dict[str, list[_Failure]] = {}
        self._depth: dict[str, list[Mapping]] = {}
        self._in_flight = 0
        self._slots = CallSlots(self.limits)
        self._traces = itertools.count()
        self._table = [
            (route, route.path.split("/"), ROUTE_NAMES[(route.method, route.path)])
            for route in routes().routes
        ]
        self._servers: dict[str, ThreadingHTTPServer] = {}

    # The listeners.

    def start(self) -> "FakeApi":
        for listener in ("dispatch-api", "control-api"):
            handler = type("Handler", (_Handler,), {"api": self, "listener": listener})
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            server.daemon_threads = True
            server.request_queue_size = 128
            threading.Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
            ).start()
            self._servers[listener] = server
        return self

    def stop(self) -> None:
        for server in self._servers.values():
            server.shutdown()
            server.server_close()
        self._servers = {}

    def __enter__(self) -> "FakeApi":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    @property
    def dispatch_endpoint(self) -> str:
        return f"127.0.0.1:{self._servers['dispatch-api'].server_port}"

    @property
    def control_endpoint(self) -> str:
        return f"127.0.0.1:{self._servers['control-api'].server_port}"

    @property
    def dispatch_url(self) -> str:
        return "http://" + self.dispatch_endpoint

    @property
    def control_url(self) -> str:
        return "http://" + self.control_endpoint

    # What a test scripts.

    def fail(
        self,
        route: str,
        code: str | None = None,
        *,
        times: int | None = 1,
        after_entries: int | None = None,
        drop: bool = False,
    ) -> None:
        """Fails the next `times` calls of a route (every call when `times` is None).

        The call is refused with the HTTP status of `code` before its body is read. On `submit`,
        `after_entries` lets that many entries be answered, then ends the call with an error line
        of `code`, and `drop` then closes the connection with no error line instead.
        """
        if route not in ROUTE_NAMES.values():
            raise ValueError(f"{route} is not a route name: {sorted(ROUTE_NAMES.values())}")
        late = after_entries is not None or drop
        if late and route != "submit":
            raise ValueError("only a submit call can fail after its entries")
        if not drop and (code not in HTTP or (HTTP[code] is None and not late)):
            raise ValueError(f"{code} is not a code that {route} can answer")
        with self._lock:
            self._failures.setdefault(route, []).append(
                _Failure(code, times, 0 if drop and after_entries is None else after_entries, drop)
            )

    def set_depth(self, tenant: str, series: Iterable[Mapping[str, Mapping[str, int]]]) -> None:
        """The depth reads of the tenant answer these in order, then the last one for ever."""
        with self._lock:
            self._depth[tenant] = list(series)

    def job(self, tenant: str, job_id: str) -> FakeJob:
        return self._jobs[(tenant, job_id)]

    def job_by_key(self, tenant: str, key: str) -> FakeJob:
        return self.job(tenant, dsy_keys.job_id(tenant, key))

    def jobs_of(self, tenant: str, batch_key: str) -> list[FakeJob]:
        batch = self._batches[(tenant, batch_key)]
        return [batch.jobs[job_id] for job_id in batch.ordered()]

    def set_status(
        self,
        tenant: str,
        job_id: str,
        status: str,
        *,
        results: Mapping[str, bytes] | None = None,
        dead_letter: DeadLetter | None = None,
    ) -> None:
        """Moves the job to the status at once, and gives it a result object per task."""
        with self._lock:
            job = self.job(tenant, job_id)
            job.move(status)
            if results is not None:
                self.set_results(tenant, job_id, results)
            job.dead_letter = dead_letter

    def give_workflow(self, tenant: str, job_id: str, *, refuses_patch: str | None = None) -> None:
        """Makes the job one that started, so its resume takes a patch and its status read carries
        the workflow's detail. With `refuses_patch` the workflow refuses each patched resume with
        that code after the call answered, and the job returns to paused."""
        with self._lock:
            job = self.job(tenant, job_id)
            job.workflow, job.refuses_patch = True, refuses_patch

    def patches_of(self, tenant: str, job_id: str) -> list[dict]:
        """The templates of the patched resumes the job was sent, oldest first."""
        with self._lock:
            return list(self._patches.get((tenant, job_id), []))

    def script_status(self, tenant: str, job_id: str, statuses: Iterable[str]) -> None:
        """Each read of the job answers the next status, the last for ever. A batch read counts the
        status the job is at and does not advance it."""
        with self._lock:
            job = self.job(tenant, job_id)
            job.statuses = [job.status, *statuses]

    def set_results(
        self, tenant: str, job_id: str, results: Mapping[str, bytes], kind: str = "result"
    ) -> list[ResultReference]:
        """Stores one object per task, in task id order, and lists their references on the job."""
        with self._lock:
            job = self.job(tenant, job_id)
            references = []
            for task, data in sorted(results.items()):
                name = f"{kind}.json"
                producer = {"job": job_id, "task": task, "attempt": "r0a1"}
                extra = {} if kind == "summary" else {"seed": job.seed}
                key = attempt_key(kind, name, producer, tenant, job.batch_id, **extra)
                uri = uri_of(kind, key)
                self.store.put(uri, data)
                references.append(
                    ResultReference(
                        uri=uri,
                        sha256=sha256_of(data),
                        size=len(data),
                        name=name,
                        kind=kind,
                        producer=producer,
                    )
                )
            job.results = references
            return references

    def forget(self, tenant: str, job_id: str) -> None:
        """Removes a job, so a read of it answers JOB_NOT_FOUND and its batch counts one less."""
        with self._lock:
            job = self._jobs.pop((tenant, job_id))
            self._batches[(tenant, job.batch_key)].drop(job_id)

    def inject(self, tenant: str, batch_key: str, key: str) -> FakeJob:
        """Adds a job to a batch that no call of this client sent, as a foreign writer would."""
        with self._lock:
            return self._insert(
                tenant, batch_key, key, seed=0, fingerprint="0" * 64, pc="standard", jc="short"
            )

    # The state behind the routes.

    def _insert(self, tenant, batch_key, key, *, seed, fingerprint, pc, jc) -> FakeJob:
        job_id = dsy_keys.job_id(tenant, key)
        job = FakeJob(
            job_id=job_id,
            tenant=tenant,
            key=key,
            batch_key=batch_key,
            batch_id=dsy_keys.batch_id(tenant, batch_key),
            seed=seed,
            fingerprint=fingerprint,
            priority_class=pc,
            job_class=jc,
            trace_id=os.urandom(16).hex(),
        )
        self._jobs[(tenant, job_id)] = job
        self._batches.setdefault((tenant, batch_key), _Batch()).add(job)
        return job

    def _take_failure(self, route: str) -> _Failure | None:
        with self._lock:
            for failure in self._failures.get(route, []):
                if failure.times is None:
                    return failure
                if failure.times > 0:
                    failure.times -= 1
                    return failure
        return None

    def _match(self, listener: str, method: str, path: str):
        segments = path.split("/")
        for route, template, name in self._table:
            if route.method != method or listener not in route.listeners:
                continue
            if len(template) != len(segments):
                continue
            params = {}
            for part, segment in zip(template, segments, strict=True):
                if found := PARAM.match(part):
                    if not segment:
                        break
                    params[found.group(1)] = unquote(segment)
                elif part != segment:
                    break
            else:
                return name, params
        return None

    def _admit(self) -> bool:
        with self._lock:
            if self._in_flight >= self.limits.requests:
                return False
            self._in_flight += 1
            return True

    def _release(self) -> None:
        with self._lock:
            self._in_flight -= 1


def _rejected(reason: str, index: int | None, job_id: str | None = None) -> EntryAnswer:
    fields = {"index": index, "job_id": job_id}
    return EntryAnswer(
        outcome="rejected", reason=reason, **{k: v for k, v in fields.items() if v is not None}
    )


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    api: FakeApi
    listener: str

    def do_GET(self):
        self._route("GET")

    def do_PUT(self):
        self._route("PUT")

    def do_POST(self):
        self._route("POST")

    def log_message(self, format, *args):
        pass

    def finish(self):
        """Reads what the client still sends before the close, so an answer given before the body
        ended is not lost to a reset."""
        super().finish()
        try:
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(LINGER_S)
            deadline = time.monotonic() + LINGER_S
            while time.monotonic() < deadline and self.connection.recv(65_536):
                pass
        except OSError:
            pass

    def _route(self, method: str) -> None:
        api = self.api
        self.close_connection = True
        self.trace_id = os.urandom(16).hex()
        path, _, query = self.path.partition("?")
        found = api._match(self.listener, method, path)
        if found is None:
            return self._send(404, b"", None)
        name, params = found
        with api._lock:
            api.calls[name] += 1
        if name in PROBES:
            return self._probe(name)
        if not api._admit():
            limit = api.limits.requests
            return self.refuse("TOO_MANY_CALLS", f"the process has {limit} requests in flight")
        try:
            if (tenant := params.get("tenant")) is not None and tenant not in api.tenants:
                return self.refuse("UNKNOWN_TENANT", f"{tenant} is not a tenant of the profile")
            failure = api._take_failure(name)
            if failure and failure.after_entries is None and not failure.drop:
                return self.refuse(failure.code, "scripted failure")
            if api.latency_s:
                time.sleep(api.latency_s)
            try:
                getattr(self, "_" + name.replace("-", "_"))(params, query, failure)
            except Refused as refused:
                self.refuse(refused.code, refused.message)
            except _NoRoute:
                self._send(404, b"", None)
            except _Dropped:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        finally:
            api._release()

    def _probe(self, name: str) -> None:
        if name == "readyz" and not self.api.ready:
            return self.answer(503, Health(status="not-ready"))
        self.answer(200, Health(status="ok" if name == "healthz" else "ready"))

    # Writing.

    def _send(self, status: int, body: bytes, content_type: str | None) -> None:
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def answer(self, status: int, model: BaseModel) -> None:
        self._send(status, model.model_dump_json().encode(), "application/json")

    def refuse(self, code: str, message: str) -> None:
        self.answer(HTTP[code], ErrorBody(code=code, message=message, trace_id=self.trace_id))

    def ndjson(self) -> Writer:
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        return Writer(self.wfile, self.api.limits, self.connection)

    def body(self):
        self.connection.settimeout(self.api.limits.idle_timeout_s)
        return request_body(self.rfile, self.headers)

    def control_request(self) -> ControlRequest:
        data = self.body().read(HEADER_LINE_MAX_BYTES + 1)
        if len(data) > HEADER_LINE_MAX_BYTES:
            raise Refused("INVALID_QUERY", f"the body is above {HEADER_LINE_MAX_BYTES} bytes")
        try:
            return ControlRequest.model_validate_json(data or b"{}")
        except ValidationError as error:
            raise Refused("INVALID_QUERY", f"the body is not a control request: {error}") from None

    # Upload.

    def _upload(self, params, query, failure) -> None:
        kind, sha256 = params["kind"], params["sha256"]
        if kind not in ("source", "index"):
            raise Refused("BAD_KIND", f"{kind} is not source or index")
        if not HASH.fullmatch(sha256):
            raise Refused("HASH_MISMATCH", f"{sha256!r} is not a lowercase hex SHA-256")
        data = self.body().read(OBJECT_CAP + 1)
        if len(data) > OBJECT_CAP:
            raise Refused("OBJECT_TOO_LARGE", f"more than the {kind} cap of {OBJECT_CAP} bytes")
        if (digest := sha256_of(data)) != sha256:
            raise Refused("HASH_MISMATCH", f"the body hashes to {digest}")
        uri = uri_of(kind, content_key(kind, sha256))
        created = self.api.store.put(uri, data)
        reference = ContentReference(
            uri=uri,
            sha256=sha256,
            size=len(data),
            name=SOURCE_NAME if kind == "source" else INDEX_NAME,
            kind=kind,
        )
        self.answer(201 if created else 200, ObjectAnswer(reference=reference, created=created))

    # Submit.

    def _submit(self, params, query, failure) -> None:
        tenant, api = params["tenant"], self.api
        try:
            with api._slots.hold(tenant):
                _Call(self, tenant, failure).run()
        except TooManyCalls as error:
            raise Refused("TOO_MANY_CALLS", str(error)) from None

    # Reads.

    def _batch(self, params, query, failure) -> None:
        tenant, batch_key = params["tenant"], params["batch_key"]
        with self.api._lock:
            batch = self.api._batches.get((tenant, batch_key))
            if batch is None or not batch.jobs:
                raise Refused("BATCH_NOT_FOUND", f"tenant {tenant} has no batch {batch_key}")
            counts = Counter(job.status for job in batch.jobs.values())
            answer = BatchSummary(
                batch_id=dsy_keys.batch_id(tenant, batch_key),
                total=sum(counts.values()),
                counts=dict(counts),
            )
        self.answer(200, answer)

    def _jobs(self, params, query, failure) -> None:
        tenant, batch_key = params["tenant"], params["batch_key"]
        values = dict(parse_qsl(query, keep_blank_values=True))
        if unknown := set(values) - {"status", "after", "limit"}:
            raise Refused("INVALID_QUERY", f"unknown parameters {sorted(unknown)}")
        status, after, limit = values.get("status"), values.get("after"), values.get("limit")
        if status is not None and status not in STATUS["statuses"]:
            raise Refused("INVALID_QUERY", f"status {status!r} is not a job status")
        if after is not None and not re.fullmatch(UUID_PATTERN, after):
            raise Refused("INVALID_QUERY", f"after {after!r} is not a job id")
        if limit is not None and not (
            re.fullmatch("[0-9]+", limit) and 1 <= int(limit) <= PAGE_MAX
        ):
            raise Refused("INVALID_QUERY", f"limit {limit!r} is not from 1 to {PAGE_MAX}")
        size = int(limit) if limit else PAGE_MAX
        with self.api._lock:
            batch = self.api._batches.get((tenant, batch_key))
            if batch is None or not batch.jobs:
                raise Refused("BATCH_NOT_FOUND", f"tenant {tenant} has no batch {batch_key}")
            ordered = batch.ordered()
            start = bisect.bisect_right(ordered, after) if after else 0
            matching = (
                job
                for job in (batch.jobs[i] for i in ordered[start:])
                if status is None or job.status == status
            )
            rows = list(itertools.islice(matching, size + 1))
            lines = [
                JobLine(job_id=j.job_id, submission_key=j.key, status=j.status, view=j.view)
                for j in rows[:size]
            ]
        self.answer(200, JobPage(jobs=lines, next=lines[-1].job_id if len(rows) > size else None))

    def _depth(self, params, query, failure) -> None:
        tenant = params["tenant"]
        with self.api._lock:
            series = self.api._depth.get(tenant)
            if series:
                cells = series.pop(0) if len(series) > 1 else series[0]
            else:
                cells = {}
                for job in self.api._jobs.values():
                    if job.tenant == tenant and job.status == "accepted":
                        row = cells.setdefault(job.priority_class, {})
                        row[job.job_class] = row.get(job.job_class, 0) + 1
        self.answer(200, Depth(depth={pc: dict(jc) for pc, jc in cells.items()}))

    def _job(self, params, query, failure) -> None:
        tenant, job_id = params["tenant"], params["job_id"]
        with self.api._lock:
            job = self.api._jobs.get((tenant, job_id))
            if job is None:
                raise Refused("JOB_NOT_FOUND", f"tenant {tenant} has no job {job_id}")
            answer = JobStatus(
                job_id=job.job_id,
                tenant=tenant,
                batch_id=job.batch_id,
                submission_key=job.key,
                status=job.status,
                view=job.view,
                requested_action=job.requested_action,
                control_seq=job.control_seq,
                control_delivered=False,
                priority_class=job.priority_class,
                job_class=job.job_class,
                published=job.published,
                created_at=job.created_at,
                updated_at=job.updated_at,
                terminal_at=job.terminal_at,
                trace_id=job.trace_id,
                detail=_detail(job),
                detail_error=None if job.workflow else "no-workflow",
                results=job.results,
                dead_letter=job.dead_letter,
            )
            job.advance()
        self.answer(200, answer)

    # Control.

    def _action(self, params) -> str:
        if params["action"] not in ACTIONS:
            raise _NoRoute()
        return params["action"]

    def _control_job(self, params, query, failure) -> None:
        action = self._action(params)
        body = self.control_request()
        tenant, job_id = params["tenant"], params["job_id"]
        with self.api._lock:
            job = self.api._jobs.get((tenant, job_id))
            if job is None:
                raise Refused("JOB_NOT_FOUND", f"tenant {tenant} has no job {job_id}")
            if body.template is not None and action != "resume":
                raise Refused("TEMPLATE_NOT_ALLOWED", "a template is sent with a resume only")
            answer = _apply(job, action, body.template is not None)
            if body.template is not None:
                self.api._patches.setdefault((tenant, job_id), []).append(body.template)
        self.answer(200, answer)

    def _control_batch(self, params, query, failure) -> None:
        action = self._action(params)
        body = self.control_request()
        tenant, batch_key = params["tenant"], params["batch_key"]
        if body.template is not None:
            raise Refused("TEMPLATE_NOT_ALLOWED", "a template is not sent to a batch")
        with self.api._lock:
            batch = self.api._batches.get((tenant, batch_key))
            if batch is None or not batch.jobs:
                raise Refused("BATCH_NOT_FOUND", f"tenant {tenant} has no batch {batch_key}")
            lines, counts = [], Counter()
            for job_id in batch.ordered():
                job = batch.jobs[job_id]
                try:
                    line = _apply(job, action, False)
                    counts[line.outcome] += 1
                except Refused as refused:
                    line = EntryError(
                        job_id=job_id,
                        submission_key=job.key,
                        code=refused.code,
                        message=refused.message,
                    )
                    counts["refused"] += 1
                lines.append(line)
        writer = self.ndjson()
        for start in range(0, len(lines), self.api.limits.chunk_entries):
            writer.write(*lines[start : start + self.api.limits.chunk_entries])
        writer.write(SummaryLine(summary=ControlSummary(**{k: counts[k] for k in _OUTCOMES})))
        writer.end()


_OUTCOMES = ("applied", "requested", "noop", "refused")


class _NoRoute(Exception):
    pass


def _detail(job: FakeJob) -> StatusQuery | None:
    if not job.workflow:
        return None
    paused = job.status == "paused"
    refusal = job.last_refusal if paused else None
    return StatusQuery(
        job_status=job.status,
        pause_reason=("checkpoint-format-unreadable" if refusal else "operator")
        if paused
        else None,
        last_refusal=refusal,
        resume_counter=0,
        control_seq=job.control_seq,
        tasks=[
            TaskStatus(
                id="t0",
                state="paused" if paused else "running",
                task_attempt=1,
                guest_left=0,
                infra_left=0,
                reschedules=0,
                last_class=None,
                checkpoint=None,
            )  # fmt: skip
        ],
    )


def _apply(job: FakeJob, action: str, patch: bool) -> ControlAnswer:
    """The control table of a row with no workflow, for the statuses a fake can be at."""
    status, outcome = job.status, "noop"
    outstanding = job.requested_action
    if outstanding in TARGET and status not in TERMINAL and action != outstanding:
        if action in ("pause", "resume"):
            raise Refused("STOPPING", f"a {outstanding} is outstanding")
    elif outstanding == "pause" and action == "resume":
        raise Refused("PAUSE_IN_PROGRESS", "a pause is outstanding")
    if outstanding == action and status not in TERMINAL:
        pass
    elif status in TERMINAL:
        if action in ("pause", "resume"):
            raise Refused("ALREADY_ENDED", f"the job is {status}")
    elif action in TARGET:
        if status in ("admitted", "running"):
            outcome = "requested"
        else:
            outcome = "applied"
    elif action == "pause":
        if status == "resume-pending":
            raise Refused("RESUME_PENDING", "the job is at resume-pending")
        if status != "paused":
            outcome = "requested" if status in ("admitted", "running") else "applied"
    elif status != "paused" and status != "resume-pending":
        raise Refused("NOT_PAUSED", f"the job is {status}")
    elif patch and not job.workflow:
        raise Refused("PATCH_NOT_STARTED", "the job never started")
    elif job.workflow:
        outcome = "requested"
        refused = patch and job.refuses_patch
        job.statuses = ["resume-pending", "paused" if refused else "accepted"]
        job.last_refusal = job.refuses_patch if refused else None
    elif status == "paused":
        outcome = "applied"
    if outcome != "noop":
        job.control_seq += 1
        if outcome == "applied":
            job.requested_action = None
            job.move(TARGET.get(action) or {"pause": "paused", "resume": "accepted"}[action])
        else:
            job.requested_action = action
    return ControlAnswer(
        job_id=job.job_id,
        action=action,
        outcome=outcome,
        status=job.status,
        view=job.view,
        control_seq=job.control_seq,
    )


class _Call:
    """One batch submit call: its header, then its entries in chunks, each chunk answered before
    the next is read."""

    def __init__(self, handler: _Handler, tenant: str, failure: _Failure | None):
        self.h, self.api, self.tenant, self.failure = handler, handler.api, tenant, failure
        self.writer: Writer | None = None
        self.seen: set[int] = set()
        self.counts = {"accepted": 0, "duplicate": 0, "rejected": 0}
        self.answered = 0
        self.manifest = ""

    def run(self) -> None:
        reader = Reader(self.h.body(), self.api.limits, self.h.connection)
        try:
            header = reader.header()
            if isinstance(header, Stop):
                raise _Ended(header.code, header.message)
            self.header = header
            with self.api._lock:
                self.api.headers.append(header)
            self.manifest = hashlib.sha256(canonical(header.template).encode()).hexdigest()
            self.batch_id = dsy_keys.batch_id(self.tenant, header.batch_key)
            self._entries(reader)
            summary = SubmitSummary(batch_id=self.batch_id, **self.counts)
            self._write(SummaryLine(summary=summary))
            self.writer.end()
        except _Ended as ended:
            self._stop(ended.code, ended.message)

    def _stop(self, code: str, message: str) -> None:
        if self.writer is None and HTTP[code] is not None:
            raise Refused(code, message)
        self._write(
            ErrorLine(error=ErrorBody(code=code, message=message, trace_id=self.h.trace_id))
        )
        self.writer.end()

    def _write(self, *lines) -> None:
        if self.writer is None:
            self.writer = self.h.ndjson()
        self.writer.write(*lines)

    def _entries(self, reader: Reader) -> None:
        chunk: list = []
        for item in reader.entries():
            if isinstance(item, Stop):
                self._chunk(chunk)
                raise _Ended(item.code, item.message)
            chunk.append(item)
            if len(chunk) == self.api.limits.chunk_entries:
                self._chunk(chunk)
                chunk = []
        self._chunk(chunk)

    def _chunk(self, items: list) -> None:
        failure, cut = self.failure, False
        if failure is not None and failure.after_entries is not None:
            room = failure.after_entries - self.answered
            cut = len(items) >= room
            items = items[:room]
        if not items and not cut:
            return
        if self.api.chunk_delay_s:
            time.sleep(self.api.chunk_delay_s)
        with self.api._lock:
            answers = [self._answer(item) for item in items]
        for answer in answers:
            self.counts[answer.outcome] += 1
        self.answered += len(answers)
        if answers:
            self._write(*answers)
        if cut:
            if failure.drop:
                raise _Dropped()
            raise _Ended(failure.code, "scripted failure")

    def _answer(self, item) -> EntryAnswer:
        api, tenant, header = self.api, self.tenant, self.header
        if isinstance(item, Rejected):
            return _rejected(item.reason, item.index)
        key = job_key(header.batch_key, item)
        job_id = dsy_keys.job_id(tenant, key)
        if item.index in self.seen:
            return _rejected("DUPLICATE_INDEX", item.index, job_id)
        self.seen.add(item.index)
        if api.null:
            trace = f"{next(api._traces):032x}"
            return EntryAnswer(index=item.index, outcome="accepted", job_id=job_id, trace_id=trace)
        identity = identify(tenant, header, item, self.manifest)
        if identity.priority_class not in api.priority_classes:
            return _rejected("UNKNOWN_PRIORITY_CLASS", item.index, job_id)
        if identity.job_class not in api.job_classes:
            return _rejected("UNKNOWN_JOB_CLASS", item.index, job_id)
        if (existing := api._jobs.get((tenant, job_id))) is not None:
            if existing.fingerprint != identity.fingerprint:
                return _rejected("KEY_CONFLICT", item.index, job_id)
            return EntryAnswer(
                index=item.index,
                outcome="duplicate",
                job_id=job_id,
                status=existing.status,
                trace_id=existing.trace_id,
            )
        job = api._insert(
            tenant,
            header.batch_key,
            key,
            seed=item.seed,
            fingerprint=identity.fingerprint,
            pc=identity.priority_class,
            jc=identity.job_class,
        )
        return EntryAnswer(
            index=item.index, outcome="accepted", job_id=job_id, trace_id=job.trace_id
        )
