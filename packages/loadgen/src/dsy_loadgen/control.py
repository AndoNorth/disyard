"""Control of the jobs of a run: the calls, the targets a ledger names, and the scheduled actions
of a scenario's `controls`.

Every control writes one `control` line with the outcome counts, then an `observation` line with
the batch counts per status. A refusal of one job is counted and never stops the rest.
"""

import hashlib
import http.client
import json
import random
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

from .http import CALL_TIMEOUT_S, HttpError
from .ledger import LedgerWriter, RunDir, batches
from .models import IDS_INLINE_MAX, ControlCounts, ControlLine, NoteLine, Scenario, Selector
from .observe import observe_batch
from .ports import Clock, Observer
from .reconcile import Reads, SystemClock
from .runner import Stop, sleep_until_stopped

# A scheduled action reaches only jobs that have not started to end.
SCHEDULED_STATES = frozenset({"accepted", "running"})
OUTCOMES = ("applied", "requested", "noop", "refused")
# A pause is a request the workflow takes up after the call answers, so the observation waits for
# the jobs asked to pause to read as paused, for this long at most.
SETTLE_S = 30.0
# The refusal of a patch whose module cannot read the checkpoint format comes from the workflow
# after the call answered, and is carried by the job's status query.
FORMAT_REFUSAL = "CHECKPOINT_FORMAT_UNREADABLE"
SETTLE_POLL_S = 1.0


class ControlError(Exception):
    """A call the API refused as a whole, or ended before its summary."""


class BatchNotFound(ControlError):
    """The API holds no batch of that key, as for a call that was refused and made no job."""


@dataclass
class Outcome:
    counts: Counter = field(default_factory=Counter)
    refusals: Counter = field(default_factory=Counter)

    def add(self, other: "Outcome") -> None:
        self.counts.update(other.counts)
        self.refusals.update(other.refusals)

    def model(self) -> ControlCounts:
        return ControlCounts(**{name: self.counts[name] for name in OUTCOMES})


def _post(url: str, body: bytes = b"{}") -> tuple[int, list[dict]]:
    """The status and JSON lines of a POST with a control request, empty unless `body` is given."""
    parts = urlsplit(url)
    connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=CALL_TIMEOUT_S)
    try:
        connection.request("POST", parts.path, body=body)
        answer = connection.getresponse()
        text = answer.read().decode()
    except (OSError, http.client.HTTPException) as error:
        raise HttpError(f"{parts.netloc} unreachable: {error}") from error
    finally:
        connection.close()
    return answer.status, [json.loads(line) for line in text.splitlines() if line.strip()]


class Controller:
    """The two control routes of the control listener, `base` being `http://host:port`."""

    def __init__(self, base: str):
        self.base = base

    def batch(self, tenant: str, batch_key: str, action: str) -> Outcome:
        """One batch control call. Counts come from the summary line, and each refused job adds
        its code."""
        status, lines = _post(
            f"{self.base}/v1/tenants/{quote(tenant)}/batches/{quote(batch_key)}/{action}"
        )
        if status == 404 and any(line.get("code") == "BATCH_NOT_FOUND" for line in lines):
            raise BatchNotFound(f"{action} of {batch_key} answered {status}: {lines}")
        if status != 200:
            raise ControlError(f"{action} of {batch_key} answered {status}: {lines}")
        outcome, summary = Outcome(), None
        for line in lines:
            if "summary" in line:
                summary = line["summary"]
            elif "code" in line:
                outcome.refusals[line["code"]] += 1
            elif "error" in line:
                raise ControlError(f"{action} of {batch_key} ended: {line['error']['code']}")
        if summary is None:
            raise ControlError(f"{action} of {batch_key} ended before its summary")
        outcome.counts.update({name: summary[name] for name in OUTCOMES})
        return outcome

    def jobs(self, tenant: str, job_ids: Iterable[str], action: str) -> Outcome:
        """One control call for each job. A refused call counts as `refused` with its code."""
        outcome = Outcome()
        for job_id in job_ids:
            status, lines = _post(f"{self.base}/v1/tenants/{quote(tenant)}/jobs/{job_id}/{action}")
            body = lines[0] if lines else {}
            if status == 200:
                outcome.counts[body["outcome"]] += 1
            else:
                outcome.counts["refused"] += 1
                outcome.refusals[body.get("code", str(status))] += 1
        return outcome

    def resume_patched(self, tenant: str, job_ids: Iterable[str], template: dict) -> Outcome:
        """One resume call for each job, each carrying the patched template. A refused call counts
        as `refused` with its code."""
        body = json.dumps({"template": template}).encode()
        outcome = Outcome()
        for job_id in job_ids:
            status, lines = _post(
                f"{self.base}/v1/tenants/{quote(tenant)}/jobs/{job_id}/resume", body
            )
            answer = lines[0] if lines else {}
            if status == 200:
                outcome.counts[answer["outcome"]] += 1
            else:
                outcome.counts["refused"] += 1
                outcome.refusals[answer.get("code", str(status))] += 1
        return outcome


def selected(selector: Selector, number: int) -> bool:
    return (
        number >= selector.start
        and (selector.stop is None or number < selector.stop)
        and (number - selector.start) % selector.every == 0
    )


@dataclass(frozen=True)
class Job:
    job_id: str
    tenant: str
    batch_key: str
    number: int


def ledger_jobs(lines: list) -> list[Job]:
    """Each job the API accepted or already had, by its job number: the `job_base` of its call
    plus its entry's index."""
    base = {line.call_id: line.job_base for line in lines if line.kind == "request"}
    tenant = {b.batch_key: b.requests[0].tenant for b in batches(lines) if b.requests}
    found: dict[str, Job] = {}
    for line in lines:
        if line.kind == "entry" and line.job_id and line.outcome != "rejected":
            if line.call_id in base and line.batch_key in tenant:
                found.setdefault(
                    line.job_id,
                    Job(line.job_id, tenant[line.batch_key], line.batch_key,
                        base[line.call_id] + line.index),
                )  # fmt: skip
    return list(found.values())


def sample(jobs: list[Job], fraction: float, seed: int) -> list[Job]:
    """The same jobs for the same ledger, fraction and seed."""
    ordered = sorted(jobs, key=lambda job: job.job_id)
    return random.Random(seed).sample(ordered, round(len(ordered) * fraction))


class Executor:
    """Controls a set of jobs or a batch and writes what it did to the ledger."""

    def __init__(
        self,
        lines: list,
        writer: LedgerWriter,
        run_dir: RunDir,
        controller: Controller,
        reads: Reads,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        observers: Iterable[Observer] = (),
        clock: Clock | None = None,
    ):
        self.lines, self.writer, self.run_dir = lines, writer, run_dir
        self.controller, self.reads, self.now = controller, reads, now
        self.clock = clock or SystemClock()
        self.observers = list(observers)
        self.run_id = next((line.run_id for line in lines), "")
        self._ids_written = sum(1 for line in lines if line.kind == "control")

    def _record(self, line) -> None:
        self.lines.append(line)
        self.writer.append(line)

    def _written(self, line: ControlLine, outcome: Outcome) -> None:
        self._record(line)
        for code, n in sorted(outcome.refusals.items()):
            self._record(
                NoteLine(
                    kind="note",
                    ts=line.ts,
                    run_id=self.run_id,
                    text=f"control {line.action}: {n} refused {code}",
                )  # fmt: skip
            )
        for observer in self.observers:
            observer.on_control(line.model_dump(mode="json", exclude_none=True))

    def _settle(self, tenant: str, batch_key: str, wanted: int) -> None:
        """Waits until `wanted` more jobs of the batch read as paused than now, or SETTLE_S."""
        first = self.reads.batch(tenant, batch_key)
        if first is None:
            return
        goal = first["counts"].get("paused", 0) + wanted
        deadline = self.clock.now() + SETTLE_S
        while self.clock.now() < deadline:
            batch = self.reads.batch(tenant, batch_key)
            if batch is None or batch["counts"].get("paused", 0) >= goal:
                return
            self.clock.sleep(SETTLE_POLL_S)

    def _patch_refused(self, jobs: list[Job]) -> list[Job]:
        """The jobs whose patched resume the workflow refused, read once each job has left
        resume-pending, for SETTLE_S at most."""
        refused = []
        for job in jobs:
            deadline = self.clock.now() + SETTLE_S
            while True:
                read = self.reads.job(job.tenant, job.job_id)
                if read is None or read["status"] != "resume-pending":
                    break
                if self.clock.now() >= deadline:
                    read = None
                    break
                self.clock.sleep(SETTLE_POLL_S)
            detail = (read or {}).get("detail") or {}
            if read and read["status"] == "paused" and detail.get("last_refusal") == FORMAT_REFUSAL:
                refused.append(job)
        return refused

    def resume_patched(self, jobs: list[Job], template: dict, name: str) -> Outcome:
        """Resumes the jobs with `template` as their patch, and records the patch and its answer.

        A job the workflow refuses to resume with FORMAT_REFUSAL stays paused, so it is counted
        `refused` and not as the `requested` the call answered. The command still succeeds, since
        the job is paused as the run asked."""
        canonical = json.dumps(template, sort_keys=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(canonical).hexdigest()
        outcome = Outcome()
        by_tenant: dict[str, list[Job]] = {}
        for job in jobs:
            by_tenant.setdefault(job.tenant, []).append(job)
        for tenant, tenant_jobs in sorted(by_tenant.items()):
            outcome.add(
                self.controller.resume_patched(
                    tenant, [job.job_id for job in tenant_jobs], template
                )
            )
        if outcome.counts["applied"] + outcome.counts["requested"]:
            for _ in self._patch_refused(jobs):
                taken = "requested" if outcome.counts["requested"] else "applied"
                outcome.counts[taken] -= 1
                outcome.counts["refused"] += 1
                outcome.refusals[FORMAT_REFUSAL] += 1
        ts = self.now()
        self._record(
            NoteLine(
                kind="note",
                ts=ts,
                run_id=self.run_id,
                text=f"control resume: patch {name} sha256 {digest}",
            )  # fmt: skip
        )
        self._write_resume(jobs, outcome, ts)
        return outcome

    def _write_resume(self, jobs: list[Job], outcome: Outcome, ts: datetime) -> None:
        ids = [job.job_id for job in jobs]
        target: dict = {"job_ids": ids}
        if len(ids) == 1:
            target = {"job_id": ids[0]}
        elif len(ids) > IDS_INLINE_MAX:
            self._ids_written += 1
            path, digest = self.run_dir.write_ids(self._ids_written, ids)
            target = {"ids_file": path, "ids_sha256": digest}
        line = ControlLine(
            kind="control", ts=ts, run_id=self.run_id, action="resume",
            counts=outcome.model(), **target,
        )  # fmt: skip
        self._written(line, outcome)
        size = Counter((job.tenant, job.batch_key) for job in jobs)
        self._observe(ts, size)

    def _observe(
        self,
        ts: datetime,
        targets: Iterable[tuple[str, str]],
        pausing: Callable[[str, str], int] = lambda tenant, batch_key: 0,
    ) -> None:
        for tenant, batch_key in dict.fromkeys(targets):
            if wanted := pausing(tenant, batch_key):
                self._settle(tenant, batch_key, wanted)
                ts = self.now()
            line = observe_batch(self.reads, self.writer, self.run_id, ts, tenant, batch_key)
            if line:
                self.lines.append(line)

    def batch(self, tenant: str, batch_key: str, action: str) -> Outcome:
        outcome = self.controller.batch(tenant, batch_key, action)
        ts = self.now()
        line = ControlLine(
            kind="control", ts=ts, run_id=self.run_id, action=action, batch_key=batch_key,
            counts=outcome.model(),
        )  # fmt: skip
        self._written(line, outcome)
        requested = outcome.counts["requested"] if action == "pause" else 0
        self._observe(ts, [(tenant, batch_key)], lambda *_: requested)
        return outcome

    def jobs(self, jobs: list[Job], action: str) -> Outcome:
        """One control line for the set, one observation for each batch it touches."""
        outcome = Outcome()
        for tenant in sorted({job.tenant for job in jobs}):
            outcome.add(
                self.controller.jobs(
                    tenant, [job.job_id for job in jobs if job.tenant == tenant], action
                )
            )
        ts, ids = self.now(), [job.job_id for job in jobs]
        target: dict = {"job_ids": ids}
        if len(ids) == 1:
            target = {"job_id": ids[0]}
        elif len(ids) > IDS_INLINE_MAX:
            self._ids_written += 1
            path, digest = self.run_dir.write_ids(self._ids_written, ids)
            target = {"ids_file": path, "ids_sha256": digest}
        line = ControlLine(
            kind="control", ts=ts, run_id=self.run_id, action=action,
            counts=outcome.model(), **target,
        )  # fmt: skip
        self._written(line, outcome)
        requested = outcome.counts["requested"] if action == "pause" else 0
        size = Counter((job.tenant, job.batch_key) for job in jobs)
        self._observe(ts, size, lambda tenant, batch_key: min(requested, size[(tenant, batch_key)]))
        return outcome


def faulty_call(scenario: Scenario, tenant: str) -> bool:
    """Whether the calls of a tenant may carry a fault. The ledger does not say which calls of a
    shape with `bundle.fault` use the broken bundle, so every call of such a shape counts."""
    shape = {t.name: t.shape for t in scenario.tenants}.get(tenant)
    found = next((s for s in scenario.shapes if s.name == shape), None)
    return bool(found and (found.bundle.fault > 0 or found.failing_chains > 0))


class Scheduler:
    """Fires the `controls` of a scenario at their offsets on the run clock.

    `lines` is the live ledger of the run, and the scheduler appends its own lines to it and to
    `writer`, so the runner must not append them again.
    """

    def __init__(
        self,
        scenario: Scenario,
        executor: Executor,
        *,
        clock: Clock | None = None,
        faulty: Callable[[str], bool] | None = None,
    ):
        self.scenario, self.executor = scenario, executor
        self.clock = clock or SystemClock()
        self.faulty = faulty or (lambda tenant: faulty_call(scenario, tenant))
        self.fired: list[tuple[float, float]] = []
        self._paused: list[Job] = []

    def run(self, start: float, stop: Stop | None = None) -> None:
        """Waits for each control in the order of its offset and fires it, leaving out the
        controls the ledger already holds a `control` line for. `start` is the run clock's time
        at the start of the run, and a set `stop` ends the run before the next control."""
        controls = sorted(self.scenario.controls, key=lambda c: c.at_s)
        done: dict[str, list] = {}
        for line in self.executor.lines:
            if line.kind == "control":
                done.setdefault(line.action, []).append(line)
        for control in controls:
            if done.get(control.action):
                self._replay(control.action, done[control.action].pop(0))
                continue
            wait = start + control.at_s - self.clock.now()
            if wait > 0:
                sleep_until_stopped(self.clock, wait, stop)
            if stop is not None and stop.is_set():
                return
            self.fired.append((control.at_s, self.clock.now() - start))
            self.fire(control)

    def _replay(self, action: str, line: ControlLine) -> None:
        """Takes a control the ledger already holds as fired, so a resumed run still resumes the
        jobs its earlier pause paused."""
        if action == "resume":
            self._paused = []
        elif action == "pause":
            ids = [line.job_id] if line.job_id else list(line.job_ids or [])
            if line.ids_file:
                ids = (self.executor.run_dir.path / line.ids_file).read_text().split()
            found = {job.job_id: job for job in ledger_jobs(list(self.executor.lines))}
            self._paused += [found[i] for i in ids if i in found]

    def fire(self, control) -> Outcome:
        if control.action == "resume":
            jobs, self._paused = self._paused, []
        else:
            jobs = self._eligible(control.selector)
        outcome = self.executor.jobs(jobs, control.action)
        if control.action == "pause":
            self._paused += jobs
        return outcome

    def _eligible(self, selector: Selector) -> list[Job]:
        """The selected jobs of calls with no fault that the batch read shows `accepted` or
        `running` now."""
        chosen: dict[tuple[str, str], list[Job]] = {}
        for job in ledger_jobs(list(self.executor.lines)):
            if selected(selector, job.number) and not self.faulty(job.tenant):
                chosen.setdefault((job.tenant, job.batch_key), []).append(job)
        found = []
        for (tenant, batch_key), jobs in chosen.items():
            status = {
                job_id: job["status"]
                for job_id, job in self.executor.reads.jobs(tenant, batch_key).items()
            }
            found += [job for job in jobs if status.get(job.job_id) in SCHEDULED_STATES]
        return found


class Running:
    """A scheduler on its own thread, for a run that sends calls while the controls fire.

    `finish` waits for the last control and raises what ended the thread, and a set `stop`, the
    run's own when it passes one, ends it before its next control."""

    def __init__(self, scheduler: Scheduler, start: float, stop: Stop | None = None):
        self.stop = stop or Stop()
        self.error: Exception | None = None
        self._thread = threading.Thread(
            target=self._run, args=(scheduler, start), daemon=True, name="scheduled-controls"
        )
        self._thread.start()

    def _run(self, scheduler: Scheduler, start: float) -> None:
        try:
            scheduler.run(start, self.stop)
        except Exception as error:
            self.error = error

    def finish(self) -> None:
        self._thread.join()
        if self.error is not None:
            raise self.error
