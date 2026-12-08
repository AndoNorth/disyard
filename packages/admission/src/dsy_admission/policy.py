"""The admission policy: which waiting work one cycle may grant, and in what order, within the caps
of the tenancy profile.

Pure, so a simulator can drive it as the service does. Priority classes are served in strict order,
except that every `reserve_interval`-th grant goes to the lowest class that waits. Inside a class
the granted resumes come first in `updated_at` order, then the tenants take turns, a tenant's turn
granting its oldest re-admission before its intake queue.
"""

from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from dsy_broker.models import TenancyProfile


@dataclass(frozen=True)
class Caps:
    """The figures of a tenancy profile that bound the live and the open jobs."""

    open: int
    global_: int
    quotas: Mapping[str, int]
    job_class: Mapping[str, int]
    reserve_interval: int

    @classmethod
    def of(cls, profile: TenancyProfile, global_cap: int | None = None) -> "Caps":
        """The caps of a profile, with the global cap lowered to `global_cap` when one is given."""
        global_ = profile.caps.global_.value
        return cls(
            open=profile.caps.open.value,
            global_=global_ if global_cap is None else min(global_, global_cap),
            quotas={tenant: t.quota.value for tenant, t in profile.tenants.items()},
            job_class={name: cap.value for name, cap in profile.caps.job_class.items()},
            reserve_interval=profile.reserve_interval.value,
        )


@dataclass(frozen=True)
class Snapshot:
    """The counts of one cycle, read from the job rows."""

    # Rows in `admitted` or `running`, by tenant and job class.
    live: Mapping[tuple[str, str], int]
    # The live rows plus the rows in `paused` and `resume-pending`.
    open: int
    # Resumes granted whose rows are still `resume-pending`, by tenant and job class.
    granted: Mapping[tuple[str, str], int] = field(default_factory=dict)


@dataclass(frozen=True)
class _Job:
    job_id: str
    priority_class: str
    tenant: str
    job_class: str
    updated_at: datetime


@dataclass(frozen=True)
class Resume(_Job):
    """A `resume-pending` row whose resume is requested and not yet granted."""


@dataclass(frozen=True)
class Readmission(_Job):
    """A row resumed before it started, whose intake message is already consumed."""


@dataclass(frozen=True)
class Queue:
    """An intake queue that may hold work. Its job class is known only after a pull, unless the
    queue is blocked on the class of the message it released last."""

    name: str
    tenant: str
    priority_class: str
    blocked_on: str | None = None


Grant = Resume | Readmission | Queue


@dataclass(frozen=True)
class Turn:
    """What one cycle hands the next: the grants made so far, which the reserve counts, and the
    tenant each priority class served last, so tenants keep their turns when few slots free."""

    grants: int = 0
    last: Mapping[str, str] = field(default_factory=dict)

    def after(self, grants: Iterable[Grant]) -> "Turn":
        """The turn once `grants` are carried out, which a cycle passes to its next plan."""
        count, last = self.grants, dict(self.last)
        for grant in grants:
            count += 1
            if not isinstance(grant, Resume):
                last[grant.priority_class] = grant.tenant
        return Turn(count, last)


class _Counts:
    def __init__(self, snapshot: Snapshot, caps: Caps):
        self.caps = caps
        rows = Counter(snapshot.live) + Counter(snapshot.granted)
        self.live = sum(rows.values())
        self.open = snapshot.open
        self.tenant = Counter()
        self.job_class = Counter()
        for (tenant, job_class), n in rows.items():
            self.tenant[tenant] += n
            self.job_class[job_class] += n

    def fits(self, tenant: str, job_class: str | None, opens: bool) -> bool:
        caps = self.caps
        return (
            self.live < caps.global_
            and self.tenant[tenant] < caps.quotas.get(tenant, 0)
            and (job_class is None or self.job_class[job_class] < caps.job_class.get(job_class, 0))
            and (not opens or self.open < caps.open)
        )

    def take(self, tenant: str, job_class: str | None, opens: bool) -> None:
        self.live += 1
        self.tenant[tenant] += 1
        if job_class is not None:
            self.job_class[job_class] += 1
        if opens:
            self.open += 1

    def give(self, tenant: str, job_class: str | None, opens: bool) -> None:
        self.live -= 1
        self.tenant[tenant] -= 1
        if job_class is not None:
            self.job_class[job_class] -= 1
        if opens:
            self.open -= 1


class Plan:
    """The grants of one cycle, in the order to carry them out, made one at a time.

    A queue may be granted many times, once per message to pull. The job class of a pulled message
    is not counted here, except for the first pull of a blocked queue, so intake checks it against
    its cap with the earlier grants of the cycle counted.

    Only a pull tells whether a queue holds work, so a cycle drops a queue whose pull moved no job.
    Without the drop an empty queue of a higher class would take every grant up to the caps, and the
    classes below it would wait until the reserve reached them.
    """

    def __init__(
        self,
        snapshot: Snapshot,
        caps: Caps,
        priority_classes: Sequence[str],
        waiting: Iterable[Grant],
        *,
        turn: Turn | None = None,
    ):
        self.caps = caps
        self.priority_classes = priority_classes
        self.turn = turn or Turn()
        self._counts = _Counts(snapshot, caps)
        self._resumes: dict[str, list[Resume]] = {}
        self._readmissions: dict[tuple[str, str], list[Readmission]] = {}
        self._queues: dict[tuple[str, str], Queue] = {}
        # The job class each queue's last grant counted, which a drop gives back.
        self._counted: dict[tuple[str, str], str | None] = {}
        for item in waiting:
            if isinstance(item, Resume):
                self._resumes.setdefault(item.priority_class, []).append(item)
            elif isinstance(item, Readmission):
                self._readmissions.setdefault((item.priority_class, item.tenant), []).append(item)
            else:
                self._queues[(item.priority_class, item.tenant)] = item
        for jobs in (*self._resumes.values(), *self._readmissions.values()):
            jobs.sort(key=lambda job: job.updated_at)

    def __iter__(self) -> "Plan":
        return self

    def __next__(self) -> Grant:
        offers = [(cls, grant) for cls in self.priority_classes if (grant := self._next_of(cls))]
        if not offers:
            raise StopIteration
        reserve = (self.turn.grants + 1) % self.caps.reserve_interval == 0
        cls, grant = offers[-1] if reserve else offers[0]
        counts = self._counts
        if isinstance(grant, Resume):
            counts.take(grant.tenant, grant.job_class, opens=False)
            self._resumes[cls].remove(grant)
        elif isinstance(grant, Readmission):
            counts.take(grant.tenant, grant.job_class, opens=True)
            self._readmissions[(cls, grant.tenant)].remove(grant)
        else:
            # A blocked queue's first pull returns the message it released, of its blocked class.
            key = (cls, grant.tenant)
            counts.take(grant.tenant, grant.blocked_on, opens=True)
            self._counted[key] = grant.blocked_on
            self._queues[key] = replace(grant, blocked_on=None)
        self.turn = self.turn.after([grant])
        return grant

    def drop(self, queue: Queue) -> None:
        """Leaves a queue out of the rest of the plan and gives back the slot its last grant
        counted, for a pull that moved no job: the queue was empty, or its message was released."""
        key = (queue.priority_class, queue.tenant)
        if self._queues.pop(key, None) is not None and key in self._counted:
            self._counts.give(queue.tenant, self._counted.pop(key), opens=True)

    def _next_of(self, cls: str) -> Grant | None:
        counts = self._counts
        for resume in self._resumes.get(cls, ()):
            if counts.fits(resume.tenant, resume.job_class, opens=False):
                return resume
        order = sorted({tenant for c, tenant in (*self._readmissions, *self._queues) if c == cls})
        last = self.turn.last
        start = bisect_right(order, last[cls]) if cls in last else 0
        for tenant in order[start:] + order[:start]:
            for job in self._readmissions.get((cls, tenant), ()):
                if counts.fits(tenant, job.job_class, opens=True):
                    return job
            queue = self._queues.get((cls, tenant))
            if queue and counts.fits(tenant, queue.blocked_on, opens=True):
                return queue
        return None


def plan(
    snapshot: Snapshot,
    caps: Caps,
    priority_classes: Sequence[str],
    waiting: Iterable[Grant],
    *,
    turn: Turn | None = None,
) -> list[Grant]:
    """Every grant of one cycle whose pulls all move a job, the plan a cycle drops nothing from."""
    return list(Plan(snapshot, caps, priority_classes, waiting, turn=turn))
