"""What the API says about a run now: one batch read per call of the ledger, the depth of each
tenant, and optionally the status of every job, which it appends to the ledger as `job` lines."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import quote

from dsy_dispatchapi.control_table import TERMINAL

from .http import request
from .ledger import LedgerWriter, batches
from .models import ObservationLine

PAGE = 1000


class ApiError(Exception):
    """An answer the tool cannot read as a status, with the reason code the API gave, if any."""

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code


@dataclass
class Status:
    counts: Counter = field(default_factory=Counter)
    accepted: int = 0
    depth: dict[str, dict] = field(default_factory=dict)
    oldest_non_terminal_s: float | None = None
    changed: int = 0

    def as_dict(self) -> dict:
        return {
            "counts": dict(sorted(self.counts.items())),
            "accepted": self.accepted,
            "depth": self.depth,
            "oldest_non_terminal_s": self.oldest_non_terminal_s,
            "jobs_changed": self.changed,
        }


def _get(base: str, path: str, missing_ok: bool = False) -> dict | None:
    status, body = request(f"{base}{path}")
    if missing_ok and status == 404 and body.get("code") == "BATCH_NOT_FOUND":
        return None
    if status != 200:
        raise ApiError(f"GET {path} answered {status}: {body.get('code', body)}")
    return body


def _pages(base: str, root: str):
    after = None
    while True:
        page = _get(base, f"{root}/jobs?limit={PAGE}" + (f"&after={after}" if after else ""))
        yield from page["jobs"]
        after = page["next"]
        if after is None:
            return


def read_status(
    base: str,
    lines: list,
    writer: LedgerWriter | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Status:
    """`base` is `http://host:port` of the dispatch listener. With a `writer`, each job whose
    status differs from its last `job` line is appended as a new `job` line."""
    run_id = next((line.run_id for line in lines), "")
    seen = {
        line.job_id: line for line in lines if line.kind == "observation" and line.name == "job"
    }
    result, clock = Status(), now()
    first_ts: dict[str, datetime] = {}
    for batch in batches(lines):
        if not batch.requests:
            continue
        tenant, key = batch.requests[0].tenant, batch.batch_key
        root = f"/v1/tenants/{quote(tenant)}/batches/{quote(key)}"
        found = _get(base, root, missing_ok=True)
        if found is None:
            continue
        counts = found["counts"]
        result.counts.update(counts)
        result.accepted += sum(1 for e in batch.entries if e.outcome == "accepted")
        waiting = sum(n for status, n in counts.items() if status not in TERMINAL)
        if waiting and batch.entries:
            first_ts[key] = min(e.ts for e in batch.entries)
        if writer is None:
            continue
        for job in _pages(base, root):
            last = seen.get(job["job_id"])
            if last and last.status == job["status"]:
                continue
            line = ObservationLine(
                kind="observation", ts=clock, run_id=run_id, name="job", tenant=tenant,
                batch_key=key, job_id=job["job_id"], status=job["status"],
            )  # fmt: skip
            writer.append(line)
            seen[job["job_id"]] = line
            result.changed += 1
    for tenant in sorted({b.requests[0].tenant for b in batches(lines) if b.requests}):
        result.depth[tenant] = _get(base, f"/v1/tenants/{quote(tenant)}/depth")["depth"]
    ages = [(clock - ts).total_seconds() for ts in first_ts.values()]
    result.oldest_non_terminal_s = max(ages, default=None)
    return result


def table(status: Status) -> str:
    out = [f"accepted    {status.accepted}"]
    out += [f"{name:<12}{n}" for name, n in sorted(status.counts.items())]
    for tenant, cells in status.depth.items():
        total = sum(n for row in cells.values() for n in row.values())
        out.append(f"depth {tenant:<6}{total}  {cells}")
    age = status.oldest_non_terminal_s
    out.append("oldest non-terminal  " + ("-" if age is None else f"{age:.1f} s"))
    return "\n".join(out)
