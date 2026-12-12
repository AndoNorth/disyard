"""Classify each entry of a ledger against what the API shows, in the classes and the order of the
load epic: an entry counts in the first class that matches.

`Reconciler.run` reads the batch counts and job pages of every batch of the ledger, and a job
read only for a job that no page lists, for a job that waits at `accepted` past the grace period,
with a verifier for each sampled job and, with `times`, once for each job it first sees ended,
because a page carries no times. The grace period of `in_progress`, `stuck` and `lost` runs from
the time the tool first saw the job at its current status, kept as `job` lines.
"""

import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import dsy_keys
from dsy_dispatchapi.control_table import TERMINAL

from .http import request
from .ledger import LedgerWriter, batches
from .models import EntryLine, NonClean, ObservationLine, Reconcile, ReconcileCounts, Scenario
from .ports import Clock
from .status import PAGE, ApiError

GRACE_S = 14_400.0
POLL_S = 10.0
IN_PROGRESS = frozenset({"accepted", "admitted", "running", "resume-pending"})
NOT_FOUND = "JOB_NOT_FOUND"
CLASSES = (
    "completed", "failed_expected", "stopped_expected", "paused_expected", "rejected_expected",
    "in_progress", "stuck", "unexpected", "lost", "duplicated", "unknown",
)  # fmt: skip
FAILING = ("stuck", "lost", "duplicated", "unexpected", "unknown")
STOPPING = {"cancelled": "cancel", "terminated": "terminate"}


class SystemClock:
    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class Reads:
    """The reads of the two listeners: batches and pages on the dispatch one, jobs on the control
    one. A read of something that is not there answers None."""

    def __init__(self, dispatch: str, control: str):
        self.dispatch, self.control = dispatch, control

    def _get(self, base: str, path: str, missing: str) -> dict | None:
        status, body = request(f"{base}{path}")
        if status == 200:
            return body
        if body.get("code") == missing:
            return None
        raise ApiError(f"GET {path} answered {status}: {body.get('code', body)}", body.get("code"))

    def batch(self, tenant: str, batch_key: str) -> dict | None:
        return self._get(self.dispatch, _root(tenant, batch_key), "BATCH_NOT_FOUND")

    def jobs(self, tenant: str, batch_key: str) -> dict[str, dict]:
        """Every job of the batch by job id, from its pages."""
        found: dict[str, dict] = {}
        after = None
        while True:
            query = f"?limit={PAGE}" + (f"&after={after}" if after else "")
            page = self._get(
                self.dispatch, f"{_root(tenant, batch_key)}/jobs{query}", "BATCH_NOT_FOUND"
            )
            if page is None:
                return found
            found.update({job["job_id"]: job for job in page["jobs"]})
            after = page["next"]
            if after is None:
                return found

    def job(self, tenant: str, job_id: str) -> dict | None:
        return self._get(self.control, f"/v1/tenants/{quote(tenant)}/jobs/{job_id}", NOT_FOUND)


def _root(tenant: str, batch_key: str) -> str:
    return f"/v1/tenants/{quote(tenant)}/batches/{quote(batch_key)}"


@dataclass
class Unit:
    """One distinct key of the ledger: what the API answered for it, or none when it did not."""

    tenant: str
    batch_key: str
    key: str
    entries: list[EntryLine] = field(default_factory=list)
    status: str | None = None
    changed_at: float | None = None
    klass: str | None = None
    detail: str | None = None
    verdict: tuple[str, str | None] | None = None

    @property
    def sent(self) -> list[EntryLine]:
        return [e for e in self.entries if e.outcome in ("accepted", "duplicate")]

    @property
    def job_id(self) -> str | None:
        return next((e.job_id for e in self.sent), None)


@dataclass
class Result:
    run_id: str
    counts: Counter = field(default_factory=Counter)
    oldest_in_progress_s: float | None = None
    oldest_stuck_s: float | None = None
    non_clean: list[NonClean] = field(default_factory=list)

    def failing(self) -> bool:
        return any(self.counts[name] for name in FAILING)

    def model(self) -> Reconcile:
        return Reconcile(
            run_id=self.run_id,
            counts=ReconcileCounts(**{name: self.counts[name] for name in CLASSES}),
            oldest_in_progress_s=self.oldest_in_progress_s,
            oldest_stuck_s=self.oldest_stuck_s,
            non_clean=self.non_clean,
        )

    def table(self) -> str:
        out = [f"{name}: {self.counts[name]}" for name in CLASSES]
        for label, age in (("oldest in_progress", self.oldest_in_progress_s),
                           ("oldest stuck", self.oldest_stuck_s)):  # fmt: skip
            out.append(f"{label}: " + ("-" if age is None else f"{age:.0f} s"))
        out += [f"{x.reconcile_class} {x.key}: {x.detail or ''}".rstrip() for x in self.non_clean]
        return "\n".join(out)


class Verifier:
    """What `--verify` adds: the sampled keys, and the verdict on a succeeded job."""

    sample: frozenset[str]

    def verdict(self, unit: Unit, job: dict) -> tuple[str, str | None]:
        """`completed`, `unexpected` with the first difference, or `duplicated` with the two
        references of a task."""
        raise NotImplementedError


class Reconciler:
    def __init__(
        self,
        lines: list,
        reads: Reads,
        *,
        scenario: Scenario | None = None,
        clock: Clock | None = None,
        grace_s: float = GRACE_S,
        writer: LedgerWriter | None = None,
        verifier: Verifier | None = None,
        run_dir: Path | None = None,
        times: bool = False,
    ):
        self.lines, self.reads, self.times = lines, reads, times
        self.scenario, self.clock, self.grace_s = scenario, clock or SystemClock(), grace_s
        self.writer, self.verifier, self.run_dir = writer, verifier, run_dir
        self.run_id = next((line.run_id for line in lines), "")
        self._seen = {
            line.job_id: line for line in lines if line.kind == "observation" and line.name == "job"
        }

    def run(self, *, wait: bool = False, recover: bool = False, poll_s: float = POLL_S) -> Result:
        """One poll, or with `wait` polls until no job is `in_progress`."""
        while True:
            result = self._poll(recover)
            if not wait or not result.counts["in_progress"]:
                return result
            self.clock.sleep(poll_s)

    def _record(self, line) -> None:
        self.lines.append(line)
        if self.writer:
            self.writer.append(line)

    def _stamp(self, seconds: float) -> datetime:
        return datetime.fromtimestamp(seconds, UTC)

    def _units(self) -> dict[tuple[str, str], Unit]:
        tenant_of_call, answered, units = {}, set(), {}
        for line in self.lines:
            if line.kind == "request":
                tenant_of_call[line.call_id] = line.tenant
        batch_tenant = {
            b.batch_key: b.requests[0].tenant for b in batches(self.lines) if b.requests
        }
        for line in self.lines:
            if line.kind != "entry":
                continue
            tenant = tenant_of_call.get(line.call_id) or batch_tenant.get(line.batch_key, "")
            unit = units.setdefault(
                (line.batch_key, line.key), Unit(tenant, line.batch_key, line.key)
            )
            unit.entries.append(line)
            answered.add((line.batch_key, line.index))
        for line in self.lines:
            if line.kind != "request":
                continue
            for index in range(line.first_index, line.last_index + 1):
                if (line.batch_key, index) not in answered:
                    key = f"{line.batch_key}/{index}"
                    units.setdefault((line.batch_key, key), Unit(line.tenant, line.batch_key, key))
        return units

    def _poll(self, recover: bool) -> Result:
        now = self.clock.now()
        units = self._units()
        by_batch: dict[str, list[Unit]] = {}
        for unit in units.values():
            by_batch.setdefault(unit.batch_key, []).append(unit)
        result = Result(self.run_id)
        surplus: list[tuple[str, int]] = []
        for batch, members in by_batch.items():
            self._read_batch(batch, members, now, recover, surplus)
        for unit in units.values():
            self._classify(unit, now)
            result.counts[unit.klass] += 1
            if unit.klass in FAILING:
                result.non_clean.append(
                    NonClean(key=unit.key, reconcile_class=unit.klass, detail=unit.detail)
                )
        for batch, size in surplus:
            result.counts["duplicated"] += size
            detail = f"batch counts exceed the ledger by {size}"
            result.non_clean.append(
                NonClean(key=batch, reconcile_class="duplicated", detail=detail)
            )
        ages = [(now - u.changed_at, u.klass) for u in units.values() if u.changed_at is not None]
        for name in ("in_progress", "stuck"):
            old = max((age for age, k in ages if k == name), default=None)
            setattr(result, f"oldest_{name}_s", old)
        return result

    def _read_batch(self, batch, members, now, recover, surplus) -> None:
        tenant = members[0].tenant
        summary = self.reads.batch(tenant, batch)
        total = summary["total"] if summary else 0
        pages = self.reads.jobs(tenant, batch) if total else {}
        if recover:
            self._recover(members, pages, now)
        sent = [u for u in members if u.sent]
        for unit in sent:
            job = pages.get(unit.job_id)
            if job is None:
                job = self.reads.job(tenant, unit.job_id)
            unit.status = job["status"] if job else NOT_FOUND
            self._observe(unit, now, job)
        if total > len(sent):
            surplus.append((batch, total - len(sent)))
        if self.verifier:
            self._verify(sent)

    def _observe(self, unit: Unit, now: float, job: dict | None) -> None:
        last = self._seen.get(unit.job_id)
        if last and last.status == unit.status:
            unit.changed_at = last.ts.timestamp()
            return
        unit.changed_at = now
        line = ObservationLine(
            kind="observation", ts=self._stamp(now), run_id=self.run_id, name="job",
            tenant=unit.tenant, batch_key=unit.batch_key, job_id=unit.job_id, status=unit.status,
            **self._times(unit, job),
        )  # fmt: skip
        self._seen[unit.job_id] = line
        self._record(line)

    def _times(self, unit: Unit, job: dict | None) -> dict:
        """The server's `created_at` and `terminal_at` of a job seen ended, when `times` asks for
        them: the time of the poll that saw it is up to a whole run late when the poll starts
        after the run."""
        if not self.times or unit.status not in TERMINAL:
            return {}
        if job is None or "terminal_at" not in job:
            job = self.reads.job(unit.tenant, unit.job_id)
        if job is None:
            return {}
        return {"created_at": job["created_at"], "terminal_at": job["terminal_at"]}

    def _recover(self, members: list[Unit], pages: dict[str, dict], now: float) -> None:
        """Gives each unknown index the entry its job page shows, when the batch holds its job."""
        for unit in members:
            if unit.entries:
                continue
            job_id = dsy_keys.job_id(unit.tenant, unit.key)
            if job_id not in pages:
                continue
            line = EntryLine(
                kind="entry", ts=self._stamp(now), run_id=self.run_id, call_id="recovered",
                batch_key=unit.batch_key, index=int(unit.key.rsplit("/", 1)[1]), key=unit.key,
                job_id=job_id, outcome="accepted",
            )  # fmt: skip
            unit.entries.append(line)
            self._record(line)

    def _verify(self, sent: list[Unit]) -> None:
        for unit in sent:
            if unit.key not in self.verifier.sample or unit.status != "succeeded":
                continue
            job = self.reads.job(unit.tenant, unit.job_id)
            if job is not None:
                unit.verdict = self.verifier.verdict(unit, job)

    def _classify(self, unit: Unit, now: float) -> None:
        sent = unit.sent
        ids = {e.job_id for e in unit.entries if e.job_id}
        if unit.verdict and unit.verdict[0] == "duplicated":
            unit.klass, unit.detail = unit.verdict
        elif len(ids) > 1:
            unit.klass, unit.detail = "duplicated", f"two job ids for one key: {sorted(ids)}"
        elif sent and unit.job_id != dsy_keys.job_id(unit.tenant, unit.key):
            unit.klass = "duplicated"
            unit.detail = (
                f"answered {unit.job_id}, computed {dsy_keys.job_id(unit.tenant, unit.key)}"
            )
        elif unit.status == NOT_FOUND:
            lost = now - unit.changed_at >= self.grace_s
            unit.klass, unit.detail = ("lost" if lost else "in_progress"), "JOB_NOT_FOUND"
        elif not unit.entries:
            unit.klass, unit.detail = "unknown", "no entry line: the call was cut or refused"
        elif not sent:
            unit.klass, unit.detail = self._rejected(unit)
        else:
            unit.klass, unit.detail = self._by_status(unit, now)

    def _rejected(self, unit: Unit) -> tuple[str, str]:
        reason = unit.entries[-1].reason
        expected = set(self.scenario.expect.reject) if self.scenario else set()
        if self.scenario and self.scenario.duplicates.conflict:
            expected.add("KEY_CONFLICT")
        return ("rejected_expected" if reason in expected else "unexpected"), f"rejected {reason}"

    def _by_status(self, unit: Unit, now: float) -> tuple[str, str | None]:
        status = unit.status
        job = None
        if status in IN_PROGRESS and now - unit.changed_at >= self.grace_s:
            job = self.reads.job(unit.tenant, unit.job_id) if status == "accepted" else None
            if job and job.get("dead_letter"):
                return "unexpected", f"dead-lettered: {job['dead_letter']}"
            return "stuck", f"{status} for {now - unit.changed_at:.0f} s"
        if status in IN_PROGRESS:
            return "in_progress", f"{status} for {now - unit.changed_at:.0f} s"
        if status in STOPPING:
            stopped = self._controlled(unit, STOPPING[status])
            return (
                ("stopped_expected", None)
                if stopped
                else ("unexpected", f"{status}, no control line")
            )
        if status == "paused":
            ok = self._paused(unit)
            return ("paused_expected", None) if ok else ("unexpected", "paused, not asked for")
        if status == "succeeded":
            if unit.verdict:
                return unit.verdict
            if self.scenario and "succeeded" not in self.scenario.expect.terminal:
                return "unexpected", "succeeded, not expected"
            return "completed", None
        if status in ("failed", "partial") and self._fault_injected(unit):
            return "failed_expected", None
        if (
            status in ("failed", "partial")
            and self.scenario
            and status in self.scenario.expect.terminal
        ):
            return "failed_expected", None
        return "unexpected", f"ended {status}"

    def _fault_injected(self, unit: Unit) -> bool:
        if not self.scenario:
            return False
        shape = {t.name: t.shape for t in self.scenario.tenants}.get(unit.tenant)
        found = next((s for s in self.scenario.shapes if s.name == shape), None)
        return bool(found and (found.bundle.fault > 0 or found.failing_chains > 0))

    def _targets(self, control, unit: Unit) -> bool:
        if control.batch_key is not None:
            return control.batch_key == unit.batch_key
        if control.job_id is not None:
            return control.job_id == unit.job_id
        if control.job_ids is not None:
            return unit.job_id in control.job_ids
        if self.run_dir is None:
            return False
        path = self.run_dir / control.ids_file
        return path.is_file() and unit.job_id in path.read_text().split()

    def _controlled(self, unit: Unit, action: str) -> bool:
        return any(
            c.kind == "control" and c.action == action and self._targets(c, unit)
            for c in self.lines
        )

    def _paused(self, unit: Unit) -> bool:
        state = False
        for line in self.lines:
            if line.kind == "control" and line.action in ("pause", "resume"):
                if self._targets(line, unit):
                    state = line.action == "pause" or line.counts.refused > 0
        return state
