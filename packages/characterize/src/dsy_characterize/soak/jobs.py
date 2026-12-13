"""The `Jobs` port of the deliberate pause over the platform's own surfaces: the control API for
the job's state and its patched resume, the dispatch API for the bundle the patch names, the
live-jobs gauge for the slots it holds, and the `dsy-load` ledgers of the long class for the jobs
admitted while it waited."""

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from dsy_loadgen.control import Controller, Job, ledger_jobs
from dsy_loadgen.http import HttpError, request
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.reconcile import Reads

from .pause import PAUSED, RUNNING, JobView, PauseError

LIVE_JOBS = "dsy_admission_live_jobs"
PAUSED_JOBS = "dsy_admission_paused_jobs"
ADMITTED = "dsy_admission_admitted_total"
CONTROL_ENDPOINT = "127.0.0.1:18080"
RESUMED = "resumed"
# A job at one of these statuses holds a slot, or is about to.
SLOT_STATES = frozenset({"admitted", "running"})
# A resume that was sent and has not reached the workflow still reads as paused.
PAUSED_STATES = frozenset({PAUSED, "resume-pending"})

Instant = Callable[[str], list[dict]]


@dataclass(frozen=True)
class LongJob:
    """The 60 h job as its load ledger names it."""

    job_id: str
    tenant: str


def find_long_job(run_id: str, root: Path | None = None) -> LongJob:
    """The one job of the `dsy-load` run that started the long preset."""
    ledger = RunDir(run_id, root).ledger
    if not ledger.is_file():
        raise PauseError(f"the load ledger of {run_id} does not exist: {ledger}")
    found = ledger_jobs(read(ledger)[0])
    if len(found) != 1:
        raise PauseError(f"the load ledger of {run_id} holds {len(found)} accepted jobs, not one")
    return LongJob(found[0].job_id, found[0].tenant)


def upload_source(dispatch: str, tenant: str, data: bytes) -> dict:
    """Puts the source bundle `data` into the tenant's store through the dispatch API at `dispatch`,
    created or already present, and returns the reference the API answers."""
    sha256 = hashlib.sha256(data).hexdigest()
    url = f"{dispatch}/v1/tenants/{quote(tenant)}/objects/source/{sha256}"
    try:
        status, answer = request(url, "PUT", data)
    except HttpError as error:
        raise PauseError(f"the upload of the patched bundle failed: {error}") from error
    if status not in (200, 201):
        raise PauseError(
            f"the upload of the patched bundle answered {status}: {answer.get('code', answer)}"
        )
    return answer["reference"]


def _timestamp(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


class ControlJobs:
    """`Jobs` for one job of one tenant.

    `find_job` names the paused job. `epoch` is the wall time of second 0 of the pause's clock.
    `class_ledgers` are the run ids of every load run whose jobs are of the paused job's class,
    the paused job's own among them. `bundle` is the source bundle the template names, which the
    resume uploads before it sends the template, since the API refuses a template whose source it
    does not hold; None when the store already holds every source the template names.
    """

    def __init__(
        self,
        find_job: Callable[[], LongJob],
        template: dict,
        controller: Controller,
        reads: Reads,
        instant: Instant,
        epoch: float,
        class_ledgers: Iterable[str],
        ledger_root: Path | None = None,
        bundle: bytes | None = None,
    ):
        self._find_job, self._job = find_job, None
        self.template, self.bundle = template, bundle
        self.controller, self.reads, self.instant = controller, reads, instant
        self.epoch, self.class_ledgers, self.ledger_root = epoch, list(class_ledgers), ledger_root

    @property
    def job(self) -> LongJob:
        """Found on first use, since the load's ledger exists only once the long preset started."""
        if self._job is None:
            self._job = self._find_job()
        return self._job

    def _status(self, job_id: str) -> dict:
        read_ = self.reads.job(self.job.tenant, job_id)
        if read_ is None:
            raise PauseError(f"the control API has no job {job_id}")
        return read_

    def _gauge(self, expr: str) -> float:
        series = self.instant(expr)
        if not series:
            raise PauseError(f"no series for {expr}")
        return float(series[0]["value"][1])

    def view(self, job_id: str) -> JobView:
        """The job's state from its status, and the slot it holds from the class gauges.

        Both gauges are totals of the class, which other long jobs share, so they cannot name the
        paused job's slot alone. The status picks the gauge to read: a paused job holds a slot until
        the class's paused-jobs gauge counts it, and a running job holds one while the class has a
        live job.
        """
        status = self._status(job_id)
        klass = status["job_class"]
        if status["status"] in PAUSED_STATES:
            freed = self._gauge(f'sum({PAUSED_JOBS}{{job_class="{klass}"}})') >= 1
            return JobView(PAUSED, 0 if freed else 1)
        live = self._gauge(f'sum({LIVE_JOBS}{{job_class="{klass}"}})') >= 1
        return JobView(RUNNING if status["status"] in SLOT_STATES else status["status"], int(live))

    def resume_patched(self, job_id: str) -> str:
        if self.bundle is not None:
            upload_source(self.reads.dispatch, self.job.tenant, self.bundle)
        outcome = self.controller.resume_patched(self.job.tenant, [job_id], self.template)
        taken = outcome.counts["applied"] + outcome.counts["requested"]
        if taken == 1:
            return RESUMED
        codes = ", ".join(sorted(outcome.refusals)) or "noop"
        return f"refused {codes}" if outcome.counts["refused"] else codes

    def admitted_ahead(self, job_class: str, since_s: float, until_s: float) -> list[str]:
        """Jobs of the class admitted in the span that were submitted after the paused one.

        The admission counter says how many were admitted; the ledgers and the control API name
        them. A count with no job to name it is returned as its own entry, so it still fails C14.
        """

        # Two instants, not increase() over the span: the span is seconds long, often holds fewer
        # than the two samples increase() needs, and then answers no series. A class that was
        # never admitted has no series either, which counts as zero.
        def total(at_s: float) -> float:
            expr = (
                f'sum({ADMITTED}{{job_class="{job_class}"}} @ {self.epoch + at_s:.0f}) or vector(0)'
            )
            return self._gauge(expr)

        admitted = round(total(until_s) - total(since_s))
        if admitted <= 0:
            return []
        paused = self._status(self.job.job_id)
        started = _timestamp(paused["created_at"])
        names = []
        for job in self._class_jobs():
            if job.job_id == self.job.job_id:
                continue
            read_ = self.reads.job(job.tenant, job.job_id)
            if read_ is None or read_["status"] == "accepted":
                continue
            if _timestamp(read_["created_at"]) > started and (
                _timestamp(read_["updated_at"]) >= self.epoch + since_s
            ):
                names.append(job.job_id)
        return names or [f"{admitted} job(s) of class {job_class}, not named by a ledger"]

    def _class_jobs(self) -> list[Job]:
        found: dict[str, Job] = {}
        for run_id in self.class_ledgers:
            ledger = RunDir(run_id, self.ledger_root).ledger
            if ledger.is_file():
                found.update({j.job_id: j for j in ledger_jobs(read(ledger)[0])})
        return list(found.values())
