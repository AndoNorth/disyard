"""The evidence of a soak run, its export and the result written from it.

A criterion reads one slice of the evidence, keyed `C1` to `C15`. Where the slice comes from is an
`EvidenceSource`: `LiveSource` reads the cluster and writes an export of what it read, and
`FileSource` reads an earlier export, so the runner's loop, the result and the offline recompute of
`just soak export` run against recorded evidence with no cluster.

An export is a folder `exports/<seconds>s/` of the run folder. It holds the evidence, every raw
answer the evidence was computed from, a copy of each ledger with its reconcile, the Temporal
workflow list and the histories the criteria name, the monitor's readings and a snapshot of the
version and config. Its `manifest.json` names each item with its size and the time range it covers,
and the reason for each criterion it could not read.
"""

import hashlib
import json
import random
import re
import shutil
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from string import Template
from typing import Any, Protocol

from dsy_worker.activity import HEARTBEAT_EVERY_S

from ..harness import preflight
from . import timetable
from .abort import COMPONENTS_LOG, HOST_LOG, component, component_evidence, watched
from .criteria import bounds
from .criteria.c01_c08 import CRITERIA as FIRST
from .criteria.c01_c08 import JOB_TERMINAL, TASK_COMMIT, Outcome
from .criteria.c09_c15 import CRITERIA as SECOND
from .criteria.c09_c15 import WATCHDOG

ROOT = Path(__file__).resolve().parents[5]
SOAK_SCHEMA = "urn:dsy:schema:baseline:soak:1.0"
CRITERIA = {**FIRST, **SECOND}
EVIDENCE_FILE = "evidence.json"
MANIFEST_FILE = "manifest.json"
EXPORTS_DIR = "exports"
LEDGERS_DIR = "ledgers"
TEMPLATE = ROOT / "docs/characterization/templates/soak-results.md"
VERSIONS = ROOT / "deploy/versions.yaml"

# Temporal keeps a closed workflow for 24 h, the shortest retention a criterion reads, and an export
# every 6 h reads each one with three more chances to spare.
INTERVAL_S = 6 * 3600
STEP_S = 60
# The latency figures of C8 at the end of the run are read over its last 15 minutes.
LAST_S = 15 * 60
# The workflow list of each export reaches this far back before the end of the previous one.
LIST_OVERLAP_S = 3600
VERIFY_PER_LEDGER = 20
HISTORY_MAX = 100
COMPILE_SLOTS = "compile-worker"
TENANCY = "soak"
PLATFORM = 'namespace=~"dsy-(control|infra|workers|node-reader)"'

# The workloads each disruption of the timetable restarts or replaces, as named by their pods.
DISTURBS = {
    "worker_crash_hard": ("simulate-worker",),
    "scheduler_restart": ("placement",),
    "broker_restart": ("rabbitmq",),
    "engine_temporal_long": ("temporal-frontend",),
    "engine_appdb_long": ("appdb",),
    "engine_tempdb_long": ("temporaldb",),
    "node_loss": ("simulate-worker", "node-reader"),
    "rollout_pool_worker": ("compile-worker", "simulate-worker", "aggregate-worker"),
    "rollout_workflow_worker": ("workflow-worker",),
    "compile_mirror_down": ("mirror",),
}
# A long job runs on the simulate pool, so a disruption of it can cost the job its progress.
LONG_JOB_POOL = "simulate-worker"
# The monitor's name for the host folder the stores' volumes are kept in.
STORES_VOLUME = "stores"

# A Deployment's pod is `<name>-<replica set hash>-<suffix>`, a StatefulSet's `<name>-<ordinal>`
# and a DaemonSet's `<name>-<suffix>`, tried in that order. Kubernetes draws the hash and the suffix
# from an alphabet with no vowels, so the last word of a name such as `node-reader` is not taken for
# a hash.
SAFE = "[bcdfghjklmnpqrstvwxz2456789]"
POD_NAMES = (
    re.compile(rf"^(.+)-{SAFE}{{6,10}}-{SAFE}{{5}}$"),
    re.compile(r"^(.+)-\d+$"),
    re.compile(rf"^(.+)-{SAFE}{{5}}$"),
)


def ledger_id(run_name: str, preset: str) -> str:
    """The `dsy-load` run id of a preset the soak run started, so its ledger can be found from the
    run folder."""
    return f"{run_name}-{preset}"


class ExportError(Exception):
    """An export schedule that would let evidence expire before it is read."""


def shortest_retention(windows: Mapping[str, float] | None = None) -> tuple[str, float]:
    """The store with the shortest retention among those a criterion reads, and that retention."""
    windows = preflight.read_retention() if windows is None else windows
    store = min(windows, key=windows.__getitem__)
    return store, windows[store]


def schedule(
    length_s: int, interval_s: int = INTERVAL_S, windows: Mapping[str, float] | None = None
) -> list[int]:
    """The seconds after the start at which a run of `length_s` exports: every interval, and at the
    end. An interval not shorter than the shortest retention is refused, since data of that store
    could expire between two exports."""
    store, retention = shortest_retention(windows)
    if interval_s >= retention:
        raise ExportError(
            f"an export every {interval_s / 3600:g} h is not shorter than the "
            f"{retention / 3600:g} h retention of {store}, so its data could expire unread"
        )
    return [*range(interval_s, length_s, interval_s), length_s]


@dataclass(frozen=True)
class RunRecord:
    """What the runner knows of its run, which an export reads beside the cluster.

    Times are seconds after the start of the run, except `started`, the wall-clock time of the
    start. `ran` holds the timetable entries whose disruption was run by then, `ledgers` the
    `dsy-load` run id of each load started."""

    run_name: str
    started: float
    upto_s: float
    length_s: int
    rehearsal: bool
    git_sha: str
    timetable: Mapping
    ran: Sequence[Mapping] = ()
    ledgers: Sequence[str] = ()
    slots: Mapping[str, int] = field(default_factory=dict)
    pause: Mapping | None = None
    notes: Sequence[str] = ()
    final: bool = False

    @property
    def end(self) -> float:
        return self.started + self.upto_s


@dataclass
class Collection:
    """The evidence of each criterion an export could read, and why each other one is missing."""

    evidence: dict[str, dict]
    gaps: dict[str, str] = field(default_factory=dict)


class EvidenceSource(Protocol):
    def collect(self, record: RunRecord | None = None) -> Collection:
        """The evidence of every criterion it can read, by criterion id. A criterion it cannot read
        is absent with its reason, and the result records it as an abort."""


class FileSource:
    """Evidence written by an earlier export: `evidence.json` of a run folder, with the reasons of
    its `manifest.json` for what it lacks."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.path = folder / EVIDENCE_FILE

    def collect(self, record: RunRecord | None = None) -> Collection:
        evidence = json.loads(self.path.read_text()) if self.path.exists() else {}
        manifest = self.folder / MANIFEST_FILE
        gaps = json.loads(manifest.read_text()).get("gaps", {}) if manifest.exists() else {}
        return Collection(evidence, gaps)


def write_evidence(folder: Path, evidence: Mapping[str, dict]) -> Path:
    path = folder / EVIDENCE_FILE
    path.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    return path


@dataclass(frozen=True)
class Header:
    run_id: str
    day: date
    git_sha: str
    preset: str
    host_class: str
    rehearsal: bool
    duration_s: int

    def as_document(self) -> dict:
        return {
            "run_id": self.run_id,
            "date": self.day.isoformat(),
            "git_sha": self.git_sha,
            "preset": self.preset,
            "host_class": self.host_class,
            "rehearsal": self.rehearsal,
            "duration_s": self.duration_s,
        }


def compute(
    evidence: Mapping[str, dict], reasons: Mapping[str, str] | None = None
) -> tuple[dict[str, Outcome | None], list[str]]:
    """The outcome of each criterion, and a line for each one that could not be computed.

    A missing slice or one the criterion cannot read is an infrastructure gap, so the criterion
    has no outcome and the result records it as an abort. `reasons` says why the export could not
    read a slice, and joins the line of that criterion.
    """
    outcomes: dict[str, Outcome | None] = {}
    gaps: list[str] = []
    for name, criterion in CRITERIA.items():
        if name not in evidence:
            outcomes[name] = None
            reason = (reasons or {}).get(name)
            gaps.append(f"{name}: no evidence was collected" + (f": {reason}" if reason else ""))
            continue
        try:
            outcomes[name] = criterion(evidence[name])
        except (KeyError, TypeError, ValueError, IndexError) as error:
            outcomes[name] = None
            gaps.append(f"{name}: evidence unreadable ({type(error).__name__}: {error})")
    return outcomes, gaps


def _sort_key(name: str) -> int:
    return int(name[1:])


def result_document(
    header: Header,
    outcomes: Mapping[str, Outcome | None],
    abort_evidence: list[str],
    explained: bool,
) -> dict:
    """A soak result for `contracts/baseline/check.sh --as soak`.

    `explained` says an infrastructure abort or a preflight finding lies in the run: a failed
    criterion is then `explained`, and otherwise a `defect`. A criterion with no outcome is an
    `abort`, which needs the run's abort cause, so its gap joins the evidence.
    """
    table = bounds.table()
    criteria = {}
    for name in sorted(outcomes, key=_sort_key):
        outcome = outcomes[name]
        direction, limit = table[name]
        entry = {"direction": direction, "bound": limit}
        if outcome is None:
            entry |= {"verdict": "abort", "value": None, "source": "no evidence", "triage": "none"}
        else:
            entry |= {
                "verdict": outcome.verdict,
                "value": outcome.value,
                "source": outcome.source,
                "triage": ("explained" if explained else "defect")
                if outcome.verdict == "fail"
                else "none",
            }
        criteria[name] = entry
    return {
        "schema": SOAK_SCHEMA,
        "header": header.as_document(),
        "criteria": criteria,
        "abort": {
            "cause": "infrastructure" if abort_evidence else "none",
            "evidence": abort_evidence,
        },
    }


def verdicts(document: Mapping) -> dict[str, str]:
    return {name: c["verdict"] for name, c in document["criteria"].items()}


def render(document: Mapping, timetable: Mapping, notes: list[str]) -> str:
    """The write-up of a result, from the template."""
    rows = [
        f"| {name} | {c['verdict']} | {c['value']} | {c['direction']} {c['bound']} | "
        f"{c['source']} | {c['triage']} |"
        for name, c in document["criteria"].items()
    ]
    entries = [
        f"| {e['at_s']} | {e['ends_at_s']} | {e['scenario']} | {e['seed']} |"
        for e in timetable["entries"]
    ]
    abort = document["abort"]
    header = document["header"]
    return Template(TEMPLATE.read_text()).substitute(
        run_id=header["run_id"],
        date=header["date"],
        git_sha=header["git_sha"],
        preset=header["preset"],
        host_class=header["host_class"],
        rehearsal=str(header["rehearsal"]).lower(),
        duration_s=header["duration_s"],
        criteria="\n".join(rows),
        timetable="\n".join(entries) or "| none | | | |",
        abort_cause=abort["cause"],
        abort_evidence="\n".join(f"- {line}" for line in abort["evidence"]) or "- none",
        notes="\n".join(f"- {line}" for line in notes) or "- none",
    )


class Gap(Exception):
    """Evidence a criterion needs that the export could not read, with the reason."""


@dataclass
class Readers:
    """The reads of a live export, each a function so a test hands in its own.

    `series` is a range query, `[{"metric", "values": [[t, "v"], ...]}]` over wall-clock times;
    `instant` an instant query, `[{"metric", "value": [t, "v"]}]`; `sql` the one JSON value a query
    of the application database selects. `reconcile` runs `dsy-load reconcile` over the copy of a
    ledger kept under a folder and returns its document; `ledgers` is the folder `dsy-load` keeps
    its runs in. `job` reads a job's status, `read_object` an object of the store and `stored_at`
    the wall-clock time the store took it. `workflows` lists the Temporal workflows of a visibility
    query and `history` the history of a job's workflow. `pods` lists the cluster's pods as
    `kubectl get pods -o json` lists them. `scratch` is the object state of the store's expiry
    check, or None when it has none.
    """

    series: Callable[[str, float, float, int], list[dict]]
    instant: Callable[[str], list[dict]]
    sql: Callable[[str], Any]
    reconcile: Callable[[str, Path], dict]
    ledgers: Path
    job: Callable[[str, str], dict | None]
    read_object: Callable[[str], bytes]
    stored_at: Callable[[str], float]
    workflows: Callable[[str], list[dict]]
    history: Callable[[str], list[dict]]
    pods: Callable[[], list[dict]]
    scratch: Callable[[], dict | None] = lambda: None


def _event_type(*names: str) -> str:
    """A regular expression of the full event types of the short names, `job.started` for
    `dev.dsy.job.started.v1`."""
    return "^dev\\.dsy\\.(" + "|".join(re.escape(n) for n in sorted(names)) + ")\\.v[0-9]+$"


TERMINAL_TYPE = _event_type(*JOB_TERMINAL)
COMMIT_TYPE = _event_type(TASK_COMMIT)
RESUMED_TYPE = _event_type("job.resumed")
ACCEPTED_TYPE = _event_type("job.accepted")
ADMITTED_TYPE = _event_type("job.admitted")


def workload(pod: str) -> str:
    """The workload a pod belongs to, from the pod's name."""
    for pattern in POD_NAMES:
        if found := pattern.match(pod):
            return found[1]
    return pod


def _float(value: str) -> float | None:
    number = float(value)
    return None if number != number else number


def _runs(points: list[list[float]], step_s: int) -> list[tuple[float, float]]:
    """The first and last time of each run of points no more than two steps apart."""
    runs: list[tuple[float, float]] = []
    for t, _ in points:
        if runs and t - runs[-1][1] <= 2 * step_s:
            runs[-1] = (runs[-1][0], t)
        else:
            runs.append((t, t))
    return runs


class _Export:
    """One export being written: the reads of the criteria, each raw answer kept as an item of the
    manifest with the time range it covers."""

    def __init__(self, folder: Path, record: RunRecord, readers: Readers, run_folder: Path):
        self.folder, self.record, self.readers = folder, record, readers
        self.run_folder = run_folder
        self.items: list[dict] = []
        self.cache: dict[str, Any] = {}

    def keep(self, path: str, data: Any, kind: str, from_s: float, to_s: float, **extra) -> None:
        target = self.folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
        self.listed(path, kind, from_s, to_s, **extra)

    def listed(self, path: str, kind: str, from_s: float, to_s: float, **extra) -> None:
        size = (self.folder / path).stat().st_size
        item = {"path": path, "kind": kind, "bytes": size, "from_s": from_s, "to_s": to_s}
        self.items.append(item | extra)

    def at(self, t: float) -> float:
        """Seconds after the start of the run, whole where Prometheus aligned them to its step."""
        seconds = round(t - self.record.started, 3)
        return int(seconds) if seconds.is_integer() else seconds

    def points(self, values: list) -> list[list[float]]:
        return [[self.at(t), v] for t, raw in values if (v := _float(raw)) is not None]

    def series(self, name: str, expr: str, start_s: float = 0.0, end_s: float | None = None):
        end_s = self.record.upto_s if end_s is None else end_s
        start, end = self.record.started + start_s, self.record.started + end_s
        answer = self.readers.series(expr, start, end, STEP_S)
        self.keep(
            f"series/{name}.json",
            {"query": expr, "start": start, "end": end, "step_s": STEP_S, "result": answer},
            "series",
            start_s,
            end_s,
            query=expr,
        )
        return answer

    def line(self, name: str, expr: str, start_s: float = 0.0, end_s: float | None = None):
        """The points of a query that answers one series, empty when it answers none."""
        answer = self.series(name, expr, start_s, end_s)
        return self.points(answer[0]["values"]) if answer else []

    def by_label(self, name: str, expr: str, label: str) -> dict[str, list[list[float]]]:
        return {
            s["metric"].get(label, ""): self.points(s["values"]) for s in self.series(name, expr)
        }

    def instant(self, name: str, expr: str, at_s: float) -> list[dict]:
        answer = self.readers.instant(expr)
        self.keep(
            f"instant/{name}.json",
            {"query": expr, "result": answer},
            "instant",
            0,
            at_s,
            query=expr,
        )
        return answer

    def scalar(self, name: str, expr: str, at_s: float) -> float:
        answer = self.instant(name, expr, at_s)
        value = _float(answer[0]["value"][1]) if answer else None
        if value is None:
            raise Gap(f"{expr} answered no value")
        return value

    def sql(self, name: str, query: str) -> Any:
        rows = self.readers.sql(query)
        self.keep(
            f"sql/{name}.json",
            {"query": query, "result": rows},
            "sql",
            0,
            self.record.upto_s,
            query=query,
        )
        return rows

    def ledger(self, run_id: str) -> Path | None:
        """The copy of a ledger in the export, made on first use, or None when the load never
        wrote one. The copy is what reconcile writes to, so the live ledger of a running load is
        only ever read."""
        key = f"ledger:{run_id}"
        if key not in self.cache:
            source = self.readers.ledgers / run_id
            copy = self.folder / LEDGERS_DIR / run_id
            if (source / "ledger.jsonl").is_file():
                shutil.copytree(source, copy, dirs_exist_ok=True)
                self.cache[key] = copy
            else:
                self.cache[key] = None
        return self.cache[key]

    def list_ledgers(self) -> None:
        """Lists the ledger copies once reconcile has appended to them and written its result."""
        root = self.folder / LEDGERS_DIR
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            kind = "reconcile" if path.name == "reconcile.json" else "ledger"
            self.listed(str(path.relative_to(self.folder)), kind, 0, self.record.upto_s)

    def lines(self, run_id: str) -> tuple[list, Any] | None:
        """The ledger lines and the scenario of a load, or None when it wrote no ledger."""
        key = f"lines:{run_id}"
        if key not in self.cache:
            from dsy_loadgen.ledger import read
            from dsy_loadgen.models import Scenario

            copy = self.ledger(run_id)
            self.cache[key] = (
                None
                if copy is None
                else (
                    read(copy / "ledger.jsonl")[0],
                    Scenario.model_validate_json((copy / "scenario.json").read_bytes()),
                )
            )
        return self.cache[key]

    def monitor(self) -> None:
        """Copies the monitor's readings up to the time of the export into the export, once, at
        the paths the run folder keeps them at, so they are read like the run folder's. A line the
        monitor is still writing has no newline yet and is left to the next export."""
        if "monitor" in self.cache:
            return
        for path in (COMPONENTS_LOG, HOST_LOG):
            source = self.run_folder / path
            if not source.is_file():
                continue
            lines = source.read_text().split("\n")[:-1]
            kept = [(json.loads(line)["wall_s"], line) for line in lines]
            kept = [(t, line) for t, line in kept if t <= self.record.end]
            if not kept:
                continue
            target = self.folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("".join(f"{line}\n" for _, line in kept))
            self.listed(path, "monitor", self.at(kept[0][0]), self.at(kept[-1][0]))
        self.cache["monitor"] = True

    def owners(self) -> dict[str, str]:
        """The component of each workload, named from the labels of its pods as the monitor names
        it. A pod replaced during the run belongs to the same workload as the pod that replaced it,
        so the pods at the time of the export name the pods of the whole run."""
        if "owners" not in self.cache:
            pods = [p for p in self.readers.pods() if watched(p["metadata"]["namespace"])]
            listed = [
                {
                    "name": p["metadata"]["name"],
                    "namespace": p["metadata"]["namespace"],
                    "labels": p["metadata"].get("labels", {}),
                    "component": component(p),
                }
                for p in pods
            ]
            self.keep("kube/pods.json", listed, "pods", self.record.upto_s, self.record.upto_s)
            self.cache["owners"] = {workload(p["name"]): p["component"] for p in listed}
        return self.cache["owners"]

    def owner(self, metric: Mapping) -> str | None:
        return self.owners().get(workload(metric.get("pod", "")))

    def run(self) -> dict:
        return {"start_s": 0, "end_s": self.record.upto_s}

    def ran(self, poison: bool = True) -> list[dict]:
        return [
            dict(e) for e in self.record.ran if poison or not timetable.is_poison(e["scenario"])
        ]


def _c1(x: _Export) -> dict:
    counts: Counter = Counter()
    non_clean: list[dict] = []
    found = False
    for run_id in x.record.ledgers:
        copy = x.ledger(run_id)
        if copy is None:
            continue
        found = True
        document = x.readers.reconcile(run_id, copy.parent)
        counts.update(document["counts"])
        non_clean += document["non_clean"]
    if not found:
        raise Gap("no load of the run wrote a ledger")
    return {"reconcile": {"counts": dict(counts), "non_clean": non_clean}}


def _c2(x: _Export) -> dict:
    """Only the rows of a job with two completions or of a task with two committed attempts are
    read, which are all the criterion counts, each with its event time. The `job.resumed` rows of
    those jobs come with them: a recompile after a planned resume commits a second attempt, and the
    times tell whether it followed the resume."""
    start = x.record.started
    events = x.sql(
        "c02-events",
        f"""with rows as (
  select distinct on (event_id) event_id, type, job_id::text as job_id, task_id, attempt,
         extract(epoch from event_time) as event_time
  from event
  where event_time >= to_timestamp({start:.3f})
    and (type ~ '{TERMINAL_TYPE}' or type ~ '{COMMIT_TYPE}')
  order by event_id
), doubled as (
  select job_id from rows where type ~ '{TERMINAL_TYPE}' group by job_id having count(*) > 1
), recommitted as (
  select job_id, task_id from rows where type ~ '{COMMIT_TYPE}'
  group by job_id, task_id having count(distinct attempt) > 1
), selected as (
  select * from rows
  where job_id in (select job_id from doubled)
     or (job_id, task_id) in (select job_id, task_id from recommitted)
), resumed as (
  select distinct on (event_id) event_id, type, job_id::text as job_id, task_id, attempt,
         extract(epoch from event_time) as event_time
  from event
  where type ~ '{RESUMED_TYPE}'
    and job_id::text in (select job_id from selected)
  order by event_id
)
select coalesce(json_agg(r), '[]'::json)
from (select * from selected union all select * from resumed) r""",
    )
    return {"events": events}


def _digests(summary: Mapping) -> str:
    canonical = json.dumps(summary.get("digests", []), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _summary(x: _Export, tenant: str, job_id: str) -> tuple[str, dict | None]:
    """The status of a job and, once it succeeded, the summary in the store."""
    status = x.readers.job(tenant, job_id)
    if status is None:
        return "not_found", None
    if status["status"] != "succeeded":
        return status["status"], None
    reference = next((r for r in status.get("results") or [] if r["kind"] == "summary"), None)
    if reference is None:
        return status["status"], None
    return status["status"], json.loads(x.readers.read_object(reference["uri"]))


def _expected(scenario, job) -> dict:
    """The summary a job of the ledger must hold, with the workload arguments its shape gives the
    simulate task."""
    from dsy_loadgen.shapes import expected_job_summary
    from dsy_loadgen.verify import seed_of, shape_of

    return expected_job_summary(shape_of(scenario, job.tenant), seed_of(scenario.seed, job.number))


def _c3(x: _Export) -> dict:
    """A seeded sample of the succeeded jobs of each load whose jobs write a digest list, their
    summary in the store against the digests their seeds give on this host."""
    from dsy_loadgen.control import ledger_jobs

    verified = []
    for run_id in x.record.ledgers:
        read = x.lines(run_id)
        if read is None:
            continue
        lines, scenario = read
        shapes = {s.name for s in scenario.shapes if s.aggregate == "digest_list"}
        tenants = {t.name for t in scenario.tenants if t.shape in shapes}
        jobs = sorted(
            (j for j in ledger_jobs(lines) if j.tenant in tenants), key=lambda j: j.job_id
        )
        for job in random.Random(scenario.seed).sample(jobs, min(VERIFY_PER_LEDGER, len(jobs))):
            _, summary = _summary(x, job.tenant, job.job_id)
            if summary is None:
                continue
            verified.append(
                {
                    "job_id": job.job_id,
                    "recomputed": _expected(scenario, job)["digests"],
                    "reported": summary.get("digests", []),
                }
            )
    if not verified:
        raise Gap("no succeeded job of a load that writes a digest list could be read")
    x.keep("verify.json", verified, "verify", 0, x.record.upto_s)
    return {"verify": verified}


def _c4(x: _Export) -> dict:
    """The dead letters of the run, by reason. The counter appears with its first dead letter and
    restarts with its pod, so each series counts from its value at the start, or from zero."""
    selector = "dsy_broker_dead_letter_total"
    span, end = round(x.record.upto_s), x.record.end
    late = x.instant(
        "c04-dead-letters-end", f"max_over_time({selector}[{span}s] @ {end:.0f})", x.record.upto_s
    )
    early = x.instant("c04-dead-letters-start", f"{selector} @ {x.record.started:.0f}", 0)
    before = {json.dumps(s["metric"], sort_keys=True): float(s["value"][1]) for s in early}
    seen: Counter = Counter()
    for s in late:
        key = json.dumps(s["metric"], sort_keys=True)
        seen[s["metric"].get("reason", "")] += float(s["value"][1]) - before.get(key, 0.0)
    return {
        "dead_letters": {reason: round(n) for reason, n in sorted(seen.items())},
        "timetable": x.ran(),
    }


def _c5(x: _Export) -> dict:
    """The components the monitor read, each with the `memory.events` `max` and OOM kills it saw,
    its memory from cAdvisor, the largest of its pods at each step, and the OOM kills
    kube-state-metrics recorded. A component with no working set series, such as a completed job,
    is listed as unmeasured."""
    x.monitor()
    seen = component_evidence(x.folder)
    if not seen:
        raise Gap("the monitor kept no component readings")
    containers = f'{PLATFORM},container!="",container!="POD"'
    working = f"sum by (pod) (container_memory_working_set_bytes{{{containers}}})"
    memory: dict[str, dict[float, float]] = {}
    for s in x.series("c05-memory", working):
        steps = memory.setdefault(x.owner(s["metric"]) or "", {})
        for t, v in x.points(s["values"]):
            steps[t] = max(v, steps.get(t, v))
    reason = f'kube_pod_container_status_last_terminated_reason{{{PLATFORM},reason="OOMKilled"}}'
    killed = x.series("c05-oom", f"max by (pod) ({reason})")
    already = x.instant("c05-oom-start", f"max by (pod) ({reason} @ {x.record.started:.0f})", 0)
    before = {s["metric"].get("pod") for s in already if float(s["value"][1]) >= 1}
    oom = {
        x.owner(s["metric"])
        for s in killed
        if s["metric"].get("pod") not in before and any(float(v) >= 1 for _, v in s["values"])
    }
    measured = sorted(name for name in seen if name in memory)
    if not measured:
        raise Gap("cAdvisor has no working set series for a pod of any component the monitor read")
    components = {
        name: {
            "memory_bytes": [[t, v] for t, v in sorted(memory[name].items())],
            "oom_killed": seen[name]["oom_killed"] or name in oom,
            "memory_events_max": [[x.at(t), n] for t, n in seen[name]["memory_events_max"]],
        }
        for name in measured
    }
    unmeasured = sorted(set(seen) - set(measured))
    return {"run": x.run(), "components": components, "unmeasured": unmeasured}


def _c6(x: _Export) -> dict:
    """Restarts read from the restart counters, and pods created during the run, each new pod being
    a new pod UID."""
    changes = []
    counter = f"kube_pod_container_status_restarts_total{{{PLATFORM}}}"
    restarts = x.series("c06-restarts", f"sum by (pod) (changes({counter}[{STEP_S}s]))")
    for s in restarts:
        for start, _ in _runs([p for p in x.points(s["values"]) if p[1] > 0], STEP_S):
            changes.append(
                {"kind": "restart", "component": workload(s["metric"]["pod"]), "t_s": start}
            )
    span, end = round(x.record.upto_s), x.record.end
    created = x.instant(
        "c06-created",
        f"max by (pod, uid) (max_over_time(kube_pod_created{{{PLATFORM}}}[{span}s] @ {end:.0f}))",
        x.record.upto_s,
    )
    for s in created:
        at = x.at(float(s["value"][1]))
        if at > 0:
            changes.append(
                {"kind": "pod_uid", "component": workload(s["metric"]["pod"]), "t_s": at}
            )
    disruptions = [
        {
            "scenario": e["scenario"],
            "at_s": e["at_s"],
            "ends_at_s": e["ends_at_s"],
            "components": list(DISTURBS.get(e["scenario"], ())),
        }
        for e in x.ran()
    ]
    return {"disruptions": disruptions, "changes": sorted(changes, key=lambda c: c["t_s"])}


def _caps(x: _Export) -> list[dict]:
    if "caps" not in x.cache:
        live = x.by_label("c07-live", "max by (job_class) (dsy_admission_live_jobs)", "job_class")
        paused = x.by_label(
            "c07-paused", "max by (job_class) (dsy_admission_paused_jobs)", "job_class"
        )
        cap = x.line("c07-cap-global", 'max(dsy_admission_cap_jobs{scope="global"})')
        if not cap or not live:
            raise Gap("the admission gauges of live jobs and of the global cap have no samples")
        live_at = {c: dict(map(tuple, points)) for c, points in live.items()}
        paused_at = {c: dict(map(tuple, points)) for c, points in paused.items()}
        x.cache["caps"] = [
            {
                "t_s": t,
                "live": {c: round(at[t]) for c, at in live_at.items() if t in at},
                "paused": {c: round(at[t]) for c, at in paused_at.items() if t in at},
                "cap_global": round(value),
            }
            for t, value in cap
        ]
    return x.cache["caps"]


def _c7(x: _Export) -> dict:
    return {"samples": _caps(x)}


def _latency(x: _Export, label: str, start_s: float, end_s: float) -> dict:
    span, at = round(end_s - start_s), x.record.started + end_s

    def p99(metric: str) -> str:
        return (
            f"histogram_quantile(0.99, sum by (le) (increase({metric}_bucket[{span}s] @ {at:.0f})))"
        )

    return {
        "backlog_age_s": x.scalar(
            f"c08-{label}-backlog-age",
            f"max(max_over_time(approximate_backlog_age_seconds[{span}s] @ {at:.0f}))",
            end_s,
        ),
        "admission_wait_s": x.scalar(
            f"c08-{label}-admission-wait", p99("dsy_admission_wait_seconds"), end_s
        ),
        "placement_s": x.scalar(
            f"c08-{label}-placement", p99("dsy_placement_place_seconds"), end_s
        ),
    }


def _admissions(x: _Export, start_s: float, end_s: float) -> dict:
    """The accept and admit times of every job accepted before the window ends that was admitted
    after it starts or not yet, in seconds since the run started. The histogram never counts a job
    still waiting, and a wait read from its buckets is a quantile placed inside a bucket."""
    started = x.record.started
    rows = x.sql(
        "c08-window-admissions",
        f"""with accepted as (
  select job_id, min(event_time) as accepted_at
  from event
  where type ~ '{ACCEPTED_TYPE}' and event_time >= to_timestamp({started:.3f})
  group by job_id
  having min(event_time) < to_timestamp({started + end_s:.3f})
), admitted as (
  select job_id, min(event_time) as admitted_at
  from event
  where type ~ '{ADMITTED_TYPE}' and event_time >= to_timestamp({started:.3f})
  group by job_id
)
select coalesce(json_agg(r), '[]'::json)
from (
  select a.job_id::text as job_id, j.tenant, j.priority_class,
         extract(epoch from a.accepted_at) - {started:.3f} as accepted_s,
         extract(epoch from d.admitted_at) - {started:.3f} as admitted_s
  from accepted a
  join accepted_job j on j.job_id = a.job_id
  left join admitted d on d.job_id = a.job_id
  where d.admitted_at is null or d.admitted_at >= to_timestamp({started + start_s:.3f})
  order by a.accepted_at, a.job_id
) r""",
    )
    return {"start_s": start_s, "end_s": end_s, "jobs": rows}


def _c8(x: _Export) -> dict:
    window = x.record.timetable["run"]["max_load_window"]
    if window is None:
        raise Gap("the timetable has no max-load window")
    if window["end_s"] > x.record.upto_s:
        raise Gap(f"the max-load window ends at {window['end_s']} s, after this export")
    end = x.record.upto_s
    return {
        "end": _latency(x, "end", max(0.0, end - LAST_S), end),
        "max_load_window": _latency(x, "window", window["start_s"], window["end_s"]),
        "window_admissions": _admissions(x, window["start_s"], window["end_s"]),
    }


def _backlog(x: _Export) -> list[list[float]]:
    if "backlog" not in x.cache:
        x.cache["backlog"] = x.line("c09-backlog-age", "max(approximate_backlog_age_seconds)")
    if not x.cache["backlog"]:
        raise Gap("approximate_backlog_age_seconds has no samples")
    return x.cache["backlog"]


def _c9(x: _Export) -> dict:
    """Each disruption with the first minute from its start in which a task attempt succeeded."""
    progress = x.line("c09-progress", 'sum(increase(dsy_worker_tasks_total{exit_class="ok"}[1m]))')
    entries = [
        e | {"progress_at_s": next((t for t, v in progress if t >= e["at_s"] and v > 0), None)}
        for e in x.ran()
    ]
    return {"run": x.run(), "timetable": entries, "backlog_age": _backlog(x)}


def _c10(x: _Export) -> dict:
    alerts = []
    for s in x.series("c10-alerts", 'ALERTS{alertstate="firing"}'):
        for start, end in _runs(x.points(s["values"]), STEP_S):
            alerts.append(
                {
                    "name": s["metric"].get("alertname", ""),
                    "severity": s["metric"].get("severity", ""),
                    "start_s": start,
                    "end_s": end,
                }
            )
    watchdog = x.line("c10-watchdog", f'max(ALERTS{{alertname="{WATCHDOG}",alertstate="firing"}})')
    return {
        "run": x.run(),
        "timetable": x.ran(),
        "alerts": sorted(alerts, key=lambda a: (a["start_s"], a["name"])),
        "watchdog": {"step_s": STEP_S, "samples": watchdog},
    }


def _c11(x: _Export) -> dict:
    """Volumes from the kubelet's gauges, or else the stores' volume as the monitor read it on the
    host: a volume of the local-path provisioner has no kubelet gauge."""
    up = x.by_label("c11-up", "avg by (job) (up)", "job")
    if not up:
        raise Gap("Prometheus answered no up series")
    ratio = (
        f"kubelet_volume_stats_used_bytes{{{PLATFORM}}} / "
        f"kubelet_volume_stats_capacity_bytes{{{PLATFORM}}}"
    )
    volumes = x.by_label(
        "c11-volumes", f"max by (persistentvolumeclaim) ({ratio})", "persistentvolumeclaim"
    )
    if not volumes:
        x.monitor()
        log = x.folder / HOST_LOG
        for line in log.read_text().splitlines() if log.is_file() else []:
            reading = json.loads(line)
            if (pct := reading["volumes_pct"].get(STORES_VOLUME)) is not None:
                volumes.setdefault(STORES_VOLUME, []).append([x.at(reading["wall_s"]), pct / 100])
    if not volumes:
        raise Gap("no volume was read: the kubelet has no gauge and the monitor no stores volume")
    return {"up": up, "volumes": volumes}


def windows(length_s: int, rehearsal: bool) -> tuple[dict, int]:
    """The early window of C12, right after the excluded first edge of the run and as long as it,
    and the length of its late window: 24 h of a full run and the last third of a rehearsal."""
    edge = timetable.edge_s(length_s, rehearsal)
    return {"start_s": edge, "end_s": 2 * edge}, length_s // 3 if rehearsal else 24 * 3600


def _c12(x: _Export) -> dict:
    early, late = windows(x.record.length_s, x.record.rehearsal)
    if early["end_s"] > x.record.upto_s:
        raise Gap(f"the early window ends at {early['end_s']} s, after this export")
    total, completed = 0.0, []
    for t, n in x.line("c12-completed", "sum(increase(dsy_workflow_jobs_total[1m]))"):
        total += n
        completed.append([t, round(total, 3)])
    size = x.line("c12-database-bytes", "max(dsy_state_database_size_bytes)")
    if not completed or not size:
        raise Gap("the job completion counter or the database size has no samples")
    return {
        "run": x.run(),
        "early_window": early,
        "late_window_s": late,
        "completed": completed,
        "database_bytes": size,
    }


def _times(x: _Export, job_id: str) -> dict:
    job = str(uuid.UUID(job_id))
    requested = _event_type("task.requested")
    return x.sql(
        f"c13-times-{job}",
        f"""select json_build_object(
  'started', (select extract(epoch from min(event_time)) from event
              where job_id = '{job}' and type ~ '{_event_type("job.started")}'),
  'ended', (select extract(epoch from min(event_time)) from event
            where job_id = '{job}' and type ~ '{TERMINAL_TYPE}'),
  'requests', (select coalesce(json_agg(json_build_object(
                  'at', extract(epoch from event_time),
                  'resume_uri', body::jsonb #>> '{{data,resume_checkpoint,uri}}')
                  order by event_time), '[]'::json) from event
               where job_id = '{job}' and type ~ '{requested}'
                 and body::jsonb #>> '{{data,task_type}}' = 'simulate'))""",
    )


def _long_loads(x: _Export) -> list[tuple[str, list, Any]]:
    """The loads whose jobs checkpoint, with their ledger lines and scenario."""
    found = []
    for run_id in x.record.ledgers:
        read = x.lines(run_id)
        if read is not None and any(s.checkpoint for s in read[1].shapes):
            found.append((run_id, *read))
    return found


def _resumed_from(x: _Export, requests: list[dict], disrupted_at_s: float) -> dict | None:
    """The checkpoint the first attempt requested after the disruption resumed from, with the time
    the request was made and the time the store took the checkpoint, or None when that attempt
    started from the beginning or none followed."""
    after = [r for r in requests if x.at(float(r["at"])) > disrupted_at_s]
    if not after or after[0]["resume_uri"] is None:
        return None
    return {
        "requested_at_s": x.at(float(after[0]["at"])),
        "stored_at_s": x.at(x.readers.stored_at(after[0]["resume_uri"])),
    }


def _c13(x: _Export) -> dict:
    """Each long job with each disruption of its pool while it ran: the checkpoint the next attempt
    of its simulate task resumed from and when the store took it, and the job's status and digests
    now. The events of the index are not read: they are written at segment and attempt ends, so
    they date a checkpoint late."""
    from dsy_loadgen.control import ledger_jobs

    from .scenario import timings

    loads = _long_loads(x)
    if not loads:
        raise Gap("no load of checkpointed long jobs wrote a ledger")
    hits = [e for e in x.ran(poison=False) if LONG_JOB_POOL in DISTURBS.get(e["scenario"], ())]
    jobs = []
    for _, lines, scenario in loads:
        for job in ledger_jobs(lines):
            times = _times(x, job.job_id)
            if times["started"] is None:
                continue
            started = x.at(float(times["started"]))
            ended = None if times["ended"] is None else x.at(float(times["ended"]))
            disrupted = [
                e for e in hits if started <= e["at_s"] and (ended is None or e["at_s"] <= ended)
            ]
            if not disrupted:
                continue
            status, summary = _summary(x, job.tenant, job.job_id)
            for entry in disrupted:
                resumed = _resumed_from(x, times["requests"], entry["at_s"])
                jobs.append(
                    {
                        "job_id": job.job_id,
                        "started_at_s": started,
                        "disrupted_at_s": entry["at_s"],
                        "resumed_from": resumed,
                        "status": status,
                        "digest": None if summary is None else _digests(summary),
                        "expected_digest": _digests(_expected(scenario, job)),
                    }
                )
    interval = min(timings(scenario.name).checkpoint_interval_s for _, _, scenario in loads)
    return {"interval_s": interval, "heartbeat_s": HEARTBEAT_EVERY_S, "jobs": jobs}


def _c14(x: _Export) -> dict:
    if x.record.pause is None:
        raise Gap(
            "no deliberate pause ran" + (": a rehearsal runs none" if x.record.rehearsal else "")
        )
    return {"pause": dict(x.record.pause), "caps": {"samples": _caps(x)}}


def _c15(x: _Export) -> dict:
    """The compile builds of each compile key, a key being the hash of the compile task's inputs,
    and the corrupt artifacts found since the start."""
    slots = x.record.slots.get(COMPILE_SLOTS)
    if not slots:
        raise Gap(f"the slot count of {COMPILE_SLOTS} was not read")
    builds = x.sql(
        "c15-builds",
        f"""select coalesce(json_object_agg(key, n), '{{}}'::json) from (
  select md5((body::jsonb #> '{{data,inputs}}')::text) as key, count(*) as n from event
  where event_time >= to_timestamp({x.record.started:.3f})
    and type ~ '{_event_type("task.requested")}'
    and body::jsonb #>> '{{data,task_type}}' = 'compile'
  group by 1) builds""",
    )
    corrupt = 'dsy_state_artifact_failures{code="ARTIFACT_CORRUPT"}'
    end = x.scalar("c15-corrupt-end", f"max({corrupt} @ {x.record.end:.0f})", x.record.upto_s)
    start = x.scalar("c15-corrupt-start", f"max({corrupt} @ {x.record.started:.0f})", 0)
    return {"slots": slots, "builds": builds, "hash_failures": max(0, round(end - start))}


COLLECTORS: dict[str, Callable[[_Export], dict]] = {
    "C1": _c1, "C2": _c2, "C3": _c3, "C4": _c4, "C5": _c5, "C6": _c6, "C7": _c7, "C8": _c8,
    "C9": _c9, "C10": _c10, "C11": _c11, "C12": _c12, "C13": _c13, "C14": _c14, "C15": _c15,
}  # fmt: skip


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _workflow_list(x: _Export, since: float) -> None:
    """The workflows closed since `since` and those still open, while Temporal still keeps them."""
    query = f"CloseTime >= '{_iso(since)}' OR ExecutionStatus = 'Running'"
    listed = x.readers.workflows(query)
    x.keep(
        "temporal/workflows.json",
        {"query": query, "workflows": listed},
        "temporal",
        x.at(since),
        x.record.upto_s,
        query=query,
    )


def _named_jobs(x: _Export, evidence: Mapping[str, dict]) -> list[str]:
    """The jobs whose workflow history an export keeps: the long jobs, and those C1 and C2 name."""
    from dsy_loadgen.control import ledger_jobs

    named: list[str] = []
    for _, lines, _ in _long_loads(x):
        named += [job.job_id for job in ledger_jobs(lines)]
    keys = {
        item["key"] for item in evidence.get("C1", {}).get("reconcile", {}).get("non_clean", [])
    }
    for run_id in x.record.ledgers:
        read = x.lines(run_id)
        if read is not None and keys:
            named += [e.job_id for e in read[0] if e.kind == "entry" and e.key in keys and e.job_id]
    named += [row["job_id"] for row in evidence.get("C2", {}).get("events", [])]
    return list(dict.fromkeys(named))[:HISTORY_MAX]


def _histories(x: _Export, evidence: Mapping[str, dict]) -> None:
    for job_id in _named_jobs(x, evidence):
        x.keep(
            f"temporal/history/{job_id}.json",
            x.readers.history(job_id),
            "history",
            0,
            x.record.upto_s,
        )


def _scratch(x: _Export) -> dict | None:
    """The expiry check's objects now. The final export comes after the bucket is removed, and
    then reads as an error beside the hours the runner observed."""
    try:
        return x.readers.scratch()
    except Exception as error:
        return {"error": _failure(error)}


def _snapshot(x: _Export) -> None:
    from dsy_broker.tenancy import load

    tenancy = load(TENANCY)
    x.keep(
        "snapshot.json",
        {
            "git_sha": x.record.git_sha,
            "versions_sha256": hashlib.sha256(VERSIONS.read_bytes()).hexdigest(),
            "slots": dict(x.record.slots),
            "caps": tenancy.caps.model_dump(mode="json"),
            "quotas": {n: t.model_dump(mode="json") for n, t in tenancy.tenants.items()},
            "scratch_bucket": {
                "observed": [n for n in x.record.notes if n.startswith("scratch bucket")],
                "objects": _scratch(x),
            },
            "notes": list(x.record.notes),
        },
        "snapshot",
        x.record.upto_s,
        x.record.upto_s,
    )


def _failure(error: Exception) -> str:
    return error.args[0] if isinstance(error, Gap) else f"{type(error).__name__}: {error}"


class LiveSource:
    """Reads the evidence from the cluster and writes it, with every raw answer, as an export of
    the run folder. `connect` opens the readers for one export and closes them after it, so no
    connection has to last the whole run."""

    def __init__(self, folder: Path, connect: Callable[[], AbstractContextManager[Readers]]):
        self.folder, self.connect = folder, connect
        self.listed_to: float | None = None

    def collect(self, record: RunRecord | None = None) -> Collection:
        if record is None:
            raise ValueError("a live export reads the record of its run")
        target = self.folder / EXPORTS_DIR / f"{round(record.upto_s):06d}s"
        target.mkdir(parents=True, exist_ok=True)
        evidence: dict[str, dict] = {}
        gaps: dict[str, str] = {}
        missing: dict[str, str] = {}
        with self.connect() as readers:
            x = _Export(target, record, readers, self.folder)
            # An export must not stop a run of days: whatever one read raises is that read's gap.
            for name, collector in COLLECTORS.items():
                try:
                    evidence[name] = collector(x)
                except Exception as error:
                    gaps[name] = _failure(error)
            since = record.started if self.listed_to is None else self.listed_to - LIST_OVERLAP_S
            for item, write in (
                ("temporal/workflows.json", lambda: _workflow_list(x, max(record.started, since))),
                ("temporal/history", lambda: _histories(x, evidence)),
                ("monitor", x.monitor),
                ("snapshot.json", lambda: _snapshot(x)),
            ):
                try:
                    write()
                except Exception as error:
                    missing[item] = _failure(error)
            if "temporal/workflows.json" not in missing:
                self.listed_to = record.end
            x.list_ledgers()
        write_evidence(target, evidence)
        x.listed(EVIDENCE_FILE, "evidence", 0, record.upto_s)
        manifest = {
            "run": record.run_name,
            "started": record.started,
            "upto_s": record.upto_s,
            "final": record.final,
            "items": x.items,
            "gaps": gaps,
            "missing": missing,
        }
        (target / MANIFEST_FILE).write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
        if record.final:
            write_evidence(self.folder, evidence)
            prefix = target.relative_to(self.folder)
            moved = [i | {"path": str(prefix / i["path"])} for i in x.items]
            (self.folder / MANIFEST_FILE).write_text(
                json.dumps(manifest | {"items": moved}, indent=1, sort_keys=True) + "\n"
            )
        return Collection(evidence, gaps)


@contextmanager
def readers_of(readers: Readers) -> Iterator[Readers]:
    """`connect` for readers that need no connection, such as a test's."""
    yield readers
