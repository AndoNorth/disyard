"""The soak runner: one wall-clock run of the platform under the soak load and the disruption
timetable, ending in a result with the 15 criteria.

`run_soak` holds the loop and touches the world only through `Ports`, so the same loop runs
against `FakeCluster` and recorded evidence at T0 and against the cluster from `just soak`. The
scripts/soak.sh wrapper holds the cluster lock for the run's whole length.

Exit codes: 0 the run completed and every criterion passed, 1 a criterion failed, 2 usage,
4 refused, 5 aborted as infrastructure.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol

import yaml
from dsy_faults.cluster import Cluster
from dsy_faults.scenario import Entry
from dsy_loadgen.control import Controller
from dsy_loadgen.reconcile import Reads

from ..harness import limit as limit_detector
from ..harness import preflight
from ..model import host_class
from ..report.layout import RunFolder, data_dir
from . import export, fault, patch, pause, timetable
from .abort import SoakAbort, check_slots, live_monitor, read_pods

ROOT = Path(__file__).resolve().parents[5]
LOCK_FILE = Path("/tmp/dsy-cluster.lock")
KUBE_CONTEXT = "kind-dsy"
BASELINES = ROOT / "docs/characterization/baselines.md"
PRESET = "soak"
TICK_S = 60
COMPLETED, FAILED, USAGE, REFUSED, ABORTED = 0, 1, 2, 4, 5

# The scratch bucket is read at these hours of a full run (spec section 0.2).
EXPIRY_HOURS = (27, 50)


@dataclass(frozen=True)
class Mode:
    name: str
    length_s: int
    rehearsal: bool


MODES = {
    "shakedown": Mode("shakedown", 30 * 60, True),
    "rehearsal": Mode("rehearsal", 6 * 3600, True),
    "run": Mode("run", timetable.FULL_RUN_S, False),
}

# The `dsy-load` presets that make up the load. Each starts at its fraction of the run, and a preset
# of the max-load window starts when the window opens. `long-60h` runs in the full run only: a
# shorter run has no room for a 60 h job.
LONG_PRESET = "soak-long-60h"
ALWAYS = ("soak-steady", "soak-flood", "soak-bundles", "soak-long-30m")
FULL_RUN_ONLY = (LONG_PRESET,)
IN_MAX_LOAD_WINDOW = ("soak-maxload-short",)
MID_RUN = ("soak-aggregate",)


def load_plan(mode: Mode, window: tuple[int, int]) -> list[tuple[int, str]]:
    """The seconds after the start at which each preset starts, in order."""
    plan = [(0, name) for name in ALWAYS]
    if not mode.rehearsal:
        plan += [(0, name) for name in FULL_RUN_ONLY]
    plan += [(window[0], name) for name in IN_MAX_LOAD_WINDOW]
    plan += [(mode.length_s // 2, name) for name in MID_RUN]
    return sorted(plan, key=lambda item: item[0])


def window_stops(window: tuple[int, int]) -> list[tuple[int, str]]:
    """The seconds after the start at which each max-load preset stops and its open jobs are
    cancelled. The window's depth is held above the global cap, and the steady load leaves too
    little headroom to drain what is left, so a preset left running or uncancelled keeps the
    backlog for hours after the window and fails the late criteria."""
    return [(window[1], name) for name in IN_MAX_LOAD_WINDOW]


class Load(Protocol):
    def stop(self) -> None: ...

    def failed(self) -> str | None:
        """What went wrong if the load tool exited non-zero, else None."""


class Expiry(Protocol):
    """The scratch-bucket check of the store's lifecycle expiry."""

    def begin(self) -> None: ...

    def observe(self, hour: int) -> str: ...

    def end(self) -> None: ...


@dataclass
class Ports:
    cluster: Cluster
    injectors: Mapping[str, timetable.Injector]
    preflight: Callable[[], preflight.Result]
    read_slots: Callable[[], dict[str, int]]
    # Starts a preset. The second argument is how many seconds from now the seeded fault fires in
    # the preset's jobs, None for a preset that runs without it.
    start_load: Callable[[str, float | None], Load]
    monitor: Callable[[], Mapping[str, limit_detector.Sample]]
    source: export.EvidenceSource
    expiry: Expiry | None = None
    abort_requested: Callable[[], bool] = lambda: False
    jobs: pause.Jobs | None = None
    long_job_id: Callable[[], str] | None = None
    # Cancels the jobs of a preset's ledger that are still open, returning the counts the control
    # command printed.
    cancel_open: Callable[[str], str | None] = lambda name: None
    now: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    entries: list[Entry] | None = None
    wall: Callable[[], float] = time.time


@dataclass
class Outcome:
    exit_code: int
    result: dict | None = None
    refusal: str | None = None
    notes: list[str] = field(default_factory=list)


def header_for(
    mode: Mode, git_sha: str, host_class: str, day: date, attempt: int = 1
) -> export.Header:
    """`attempt` numbers a later run of the same mode, commit and day, whose folder and ledgers
    must not collide with the earlier run's."""
    suffix = "" if attempt == 1 else f"-{attempt}"
    return export.Header(
        run_id=f"{day.isoformat()}-{PRESET}-{git_sha[:8]}-{mode.name}{suffix}",
        day=day,
        git_sha=git_sha,
        preset=PRESET,
        host_class=host_class,
        rehearsal=mode.rehearsal,
        duration_s=mode.length_s,
    )


class _Run:
    """The state of one run that its ticking sleep updates."""

    def __init__(
        self,
        mode: Mode,
        ports: Ports,
        tt: timetable.Timetable,
        folder: RunFolder,
        git_sha: str,
        exports: list[int],
    ):
        self.mode, self.ports, self.tt = mode, ports, tt
        self.folder, self.git_sha, self.exports = folder, git_sha, exports
        self.began = ports.now()
        self.started_at = ports.wall()
        self.started: list[str] = []
        self.exporter = ThreadPoolExecutor(max_workers=1, thread_name_prefix="soak-export")
        self.exported: list[tuple[float, Future]] = []
        self.loads: list[tuple[int, str]] = list(load_plan(mode, tt.max_load_window or (0, 0)))
        self.running: list[Load] = []
        self.by_name: dict[str, Load] = {}
        self.stops: list[tuple[int, str]] = window_stops(tt.max_load_window or (0, 0))
        self.canceller = ThreadPoolExecutor(max_workers=1, thread_name_prefix="soak-cancel")
        self.cancelled: list[tuple[str, Future]] = []
        self.slots = ports.read_slots()
        self.series: dict[str, list[limit_detector.Sample]] = {}
        self.limits: dict[str, limit_detector.Limit] = {}
        self.notes: list[str] = []
        self.expiry_hours = list(EXPIRY_HOURS) if not mode.rehearsal and ports.expiry else []
        self.pause: pause.PausePlan | None = None
        self.pause_record: dict | None = None
        self.pause_error: str | None = None

    def elapsed(self) -> float:
        return self.ports.now() - self.began

    def tick(self) -> None:
        if self.ports.abort_requested():
            raise SoakAbort(["the operator asked for an abort"])
        check_slots(self.slots, self.ports.read_slots())
        while self.loads and self.loads[0][0] <= self.elapsed():
            _, name = self.loads.pop(0)
            load = self.ports.start_load(name, self.fault_in_s(name))
            self.running.append(load)
            self.by_name[name] = load
            self.started.append(name)
            self.ports.cluster.annotate(f"load start: {name}")
        while self.stops and self.stops[0][0] <= self.elapsed():
            _, name = self.stops.pop(0)
            if name in self.by_name:
                self.end_window_load(name)
        for load in self.running:
            failure = load.failed()
            if failure and failure not in self.notes:
                self.notes.append(failure)
        while self.expiry_hours and self.elapsed() >= self.expiry_hours[0] * 3600:
            hour = self.expiry_hours.pop(0)
            self.notes.append(f"scratch bucket at hour {hour}: {self.ports.expiry.observe(hour)}")
        for component, sample in self.ports.monitor().items():
            samples = self.series.setdefault(component, [])
            samples.append(sample)
            found = limit_detector.first_limit(component, samples)
            if found and component not in self.limits:
                self.limits[component] = found
                self.ports.cluster.annotate(f"limit: {found.component} {found.signal}")
                self.notes.append(f"limit {found.component} {found.signal} at t={found.t:g} s")
        while self.exports and self.elapsed() >= self.exports[0]:
            self.exports.pop(0)
            self.export()

    def record(self, final: bool = False) -> export.RunRecord:
        upto = self.elapsed()
        return export.RunRecord(
            run_name=self.folder.path.name,
            started=self.started_at,
            upto_s=upto,
            length_s=self.mode.length_s,
            rehearsal=self.mode.rehearsal,
            git_sha=self.git_sha,
            timetable=self.tt.as_document(),
            ran=[
                {"at_s": e.at_s, "scenario": e.scenario, "seed": e.seed, "ends_at_s": e.ends_at_s}
                for e in self.tt.entries
                if e.at_s <= upto and e.scenario in self.ports.injectors
            ],
            ledgers=[export.ledger_id(self.folder.path.name, name) for name in self.started],
            slots=dict(self.slots),
            pause=self.pause_record,
            notes=list(self.notes),
            final=final,
        )

    def export(self) -> None:
        """Starts a scheduled export beside the loop, so a slow read of the cluster never delays a
        disruption. The exports run one at a time, in order."""
        record = self.record()
        self.exported.append(
            (record.upto_s, self.exporter.submit(self.ports.source.collect, record))
        )

    def finish_exports(self) -> None:
        """Waits for the scheduled exports. One that failed is a note and not an abort: the next
        export reads the run again from its start."""
        self.exporter.shutdown(wait=True)
        for upto, future in self.exported:
            if (error := future.exception()) is not None:
                self.notes.append(f"export at {upto:g} s failed: {error}")

    def fault_in_s(self, name: str) -> float | None:
        """For the 60 h preset of a run that pauses its job, the seconds from now to the planned
        pause, when the seeded fault fires; None for any other preset."""
        if name != LONG_PRESET or self.pause is None:
            return None
        return self.pause.at_s - self.elapsed()

    def sleep(self, seconds: float) -> None:
        """Sleeps in steps of `TICK_S`, ticking the monitor between them, so a disruption that
        waits for its time does not stop the checks. A step that is running an injector is not
        ticked, since the injector holds the thread until its pod is back. The deliberate pause
        runs here once its time has come, in a stretch the plan keeps clear of every disruption."""
        end = self.ports.now() + seconds
        while True:
            left = end - self.ports.now()
            if left <= 0:
                return
            self.ports.sleep(min(TICK_S, left))
            self.tick()
            self.run_due_pause()

    def ticking_sleep(self, seconds: float) -> None:
        """`sleep` without the pause, for the pause's own waits."""
        end = self.ports.now() + seconds
        while True:
            left = end - self.ports.now()
            if left <= 0:
                return
            self.ports.sleep(min(TICK_S, left))
            self.tick()

    def run_due_pause(self) -> None:
        if self.pause is None or self.pause_record or self.pause_error:
            return
        if self.elapsed() < self.pause.at_s:
            return
        try:
            self.pause_record = pause.run_pause(
                self.pause,
                self.ports.long_job_id(),
                self.ports.jobs,
                self.ports.cluster,
                pause.RESUME_MARGIN_S,
                start=self.began,
                now=self.ports.now,
                sleep=self.ticking_sleep,
            )
        except pause.PauseError as error:
            self.pause_error = f"pause: {error}"
            self.notes.append(self.pause_error)

    def end_window_load(self, name: str) -> None:
        load = self.by_name.pop(name)
        load.stop()
        self.running = [r for r in self.running if r is not load]
        self.ports.cluster.annotate(f"load end: {name}")
        # Cancelling thousands of jobs takes minutes, which must not stall the minute loop.
        self.cancelled.append((name, self.canceller.submit(self.ports.cancel_open, name)))

    def stop_loads(self) -> None:
        """Stops every load and waits for the window's cancellations. A cancellation that failed
        is a note, since the backlog it leaves is the likely cause of the late criteria failing."""
        for load in self.running:
            load.stop()
        self.running = []
        self.canceller.shutdown(wait=True)
        for name, future in self.cancelled:
            if (error := future.exception()) is not None:
                self.notes.append(f"cancel of the open jobs of {name} failed: {error}")

    def cancel_started(self) -> None:
        """Cancels the open jobs of every load the run started, one load after another, noting
        each outcome. Stopping a load submits nothing more but leaves its jobs running, and the
        next run's preflight refuses a cluster with an open job."""
        for name in self.started:
            try:
                counts = self.ports.cancel_open(name)
            except Exception as error:
                self.notes.append(f"cancel of the open jobs of {name} failed: {error}")
            else:
                self.notes.append(f"cancel of the open jobs of {name}: {counts or 'done'}")


def run_soak(
    mode: Mode,
    ports: Ports,
    folder: RunFolder,
    seed: int,
    git_sha: str,
    day: date | None = None,
) -> Outcome:
    pre = ports.preflight()
    if pre.failures:
        refusal = "; ".join(f"{f.id}: {f.detail}" for f in pre.failures)
        return Outcome(REFUSED, refusal=f"preflight failed: {refusal}")
    try:
        exports = export.schedule(mode.length_s)
    except export.ExportError as error:
        return Outcome(REFUSED, refusal=str(error))
    header = header_for(mode, git_sha, host_class(pre.host), day or datetime.now(UTC).date())
    # The folder's name is the run id, so a numbered later run keeps the ledgers it was given.
    header = replace(header, run_id=folder.path.name)
    tt = timetable.generate(seed, mode.length_s, mode.rehearsal, entries=ports.entries)
    folder.write_json("timetable.json", tt.as_document())

    # The last export of the schedule is the final one, made once the loop has ended.
    run = _Run(mode, ports, tt, folder, git_sha, exports[:-1])
    if ports.jobs and ports.long_job_id and not mode.rehearsal:
        try:
            run.pause = pause.plan(seed, tt)
        except pause.PauseError as error:
            run.pause_error = f"pause: {error}"
            run.notes.append(run.pause_error)
        else:
            folder.write_json("pause-plan.json", asdict(run.pause))
    abort: list[str] = []
    verdicts: list[timetable.Verdict] = []
    if ports.expiry and not mode.rehearsal:
        ports.expiry.begin()
    ports.cluster.annotate(f"soak {mode.name}: start")
    try:
        run.tick()
        verdicts = timetable.run_timetable(
            tt,
            ports.cluster,
            ports.injectors,
            entries=ports.entries,
            start=run.began,
            now=ports.now,
            sleep=run.sleep,
        )
        run.sleep(max(0.0, mode.length_s - run.elapsed()))
    except SoakAbort as stop:
        abort = stop.evidence
        ports.cluster.annotate(f"soak {mode.name}: abort, {'; '.join(abort)}")
    finally:
        run.stop_loads()
        if ports.expiry and not mode.rehearsal:
            ports.expiry.end()
    ports.cluster.annotate(f"soak {mode.name}: end")

    folder.write_json(
        "disruptions.json",
        [{"scenario": v.scenario, "at_s": v.at_s, "verdict": v.verdict} for v in verdicts],
    )
    run.finish_exports()
    try:
        collection = ports.source.collect(run.record(final=True))
    except Exception as error:
        failed = f"the final export failed: {type(error).__name__}: {error}"
        collection = export.Collection({}, {name: failed for name in export.CRITERIA})
    evidence = collection.evidence
    if run.pause_record is not None:
        folder.write_json("pause.json", run.pause_record)
        # A C14 the export could not read keeps its reason, rather than a pause with no caps.
        if "C14" in evidence:
            evidence["C14"]["pause"] = run.pause_record
    outcomes, gaps = export.compute(evidence, collection.gaps)
    # A criterion that could not be read belongs to an abort even when the loop ran to its end.
    abort_evidence = [*abort, *([run.pause_error] if run.pause_error else []), *gaps]
    if abort_evidence:
        # After the final export, so the evidence holds the jobs as the abort left them.
        run.cancel_started()
    warned = [f for f in pre.findings if f.status in ("warn", "required_action")]
    explained = bool(abort_evidence) or bool(warned)
    document = export.result_document(header, outcomes, abort_evidence, explained)
    folder.write_json("soak-result.json", document)
    notes = [*run.notes, *(f"preflight {f.id}: {f.detail}" for f in warned)]
    (folder.path / "soak-result.md").write_text(export.render(document, tt.as_document(), notes))
    if abort_evidence:
        code = ABORTED
    elif "fail" in export.verdicts(document).values():
        code = FAILED
    else:
        code = COMPLETED
    return Outcome(code, document, notes=notes)


def _parent(entry: Path) -> int:
    """The parent pid from /proc/<pid>/stat, whose second field is the command in parentheses."""
    return int((entry / "stat").read_text().rsplit(")", 1)[1].split()[1])


def lock_holders(lock_file: Path | None = None, proc: Path = Path("/proc")) -> list[str]:
    """`pid command` of each process other than this one that has the lock file open and whose
    parent does not: a holder's children inherit its descriptor and are not the holder."""
    lock_file = lock_file or Path(os.environ.get("DSY_CLUSTER_LOCK_FILE", LOCK_FILE))
    holding: dict[int, tuple[int, str]] = {}
    for entry in proc.iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            if any(os.path.realpath(fd) == str(lock_file) for fd in (entry / "fd").iterdir()):
                command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode().strip()
                holding[int(entry.name)] = (_parent(entry), command)
        except (OSError, ValueError, IndexError):
            continue
    return [
        f"{pid} {command}"
        for pid, (ppid, command) in sorted(holding.items())
        if ppid not in holding
    ]


ROW = re.compile(r"^\|\s*(?P<preset>[a-z][a-z0-9-]*)\s*\|\s*(?P<host>[a-z0-9][a-z0-9._-]*)\s*\|")


def has_accepted_baseline(preset: str, host_class: str, path: Path = BASELINES) -> bool:
    """Whether `baselines.md` has a row whose first two cells are the preset and host class."""
    if not path.exists():
        return False
    return any(
        (m := ROW.match(line)) and (m["preset"], m["host"]) == (preset, host_class)
        for line in path.read_text().splitlines()
    )


def git_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def current_pointer() -> Path:
    return data_dir() / "soak-current"


@dataclass
class ProcessLoad:
    process: subprocess.Popen
    name: str

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def failed(self) -> str | None:
        code = self.process.poll()
        return None if code in (None, 0) else f"load {self.name} exited {code}"


def start_dsy_load(
    name: str, runs: Path, fault_in_s: float | None = None, clock: Callable[[], float] = time.time
) -> Load:
    """Starts `dsy-load run` for a soak preset. The run id carries the soak's name so the ledger of
    a preset can be found from the run folder. With `fault_in_s` the preset's bundles carry the
    seeded fault, set to the wall clock's second that many seconds from now."""
    preset = Path(ROOT / "packages/loadgen/src/dsy_loadgen/presets" / f"{name}.yaml")
    command = ["dsy-load", "run"]
    if fault_in_s is not None:
        epoch_s = round(clock() + fault_in_s)
        command = [sys.executable, "-m", fault.__name__, "--fail-at", str(epoch_s)]
    log = (runs / f"{name}.log").open("ab")
    process = subprocess.Popen(
        [*command, str(preset), "--run-id", export.ledger_id(runs.name, name)],
        stdout=log,
        stderr=subprocess.STDOUT,
        cwd=ROOT,
    )
    return ProcessLoad(process, name)


def cancel_open_jobs(run_id: str) -> str:
    """Cancels every open job of a load's ledger and returns the counts the control command
    printed, such as `applied=0 requested=12 noop=300 refused=0`."""
    done = subprocess.run(
        [
            str(ROOT / "scripts/load-test.sh"),
            "control",
            run_id,
            "cancel",
            "--sample",
            "1.0",
            "--seed",
            "1",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        said = done.stderr.strip().splitlines() or ["no output"]
        raise RuntimeError(f"load-test control exited {done.returncode}: {said[-1]}")
    return "; ".join(done.stdout.strip().splitlines())


WORKER_LABEL = "app.kubernetes.io/name"


def read_replicas(runner=subprocess.run) -> dict[str, int]:
    """The replica count of each worker deployment, by name, from the cluster."""
    done = runner(
        ["kubectl", "--context", KUBE_CONTEXT, "get", "deployments", "-A", "-o", "json"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if done.returncode != 0:
        raise SoakAbort([f"the slot counts could not be read: {done.stderr.strip()}"])
    return {
        item["metadata"]["name"]: item["spec"]["replicas"]
        for item in json.loads(done.stdout)["items"]
        if item["metadata"].get("labels", {}).get(WORKER_LABEL, "").endswith("-worker")
    }


def preset_replicas(preset: str = PRESET) -> dict[str, int]:
    """The replica count each pool Deployment has when the preset is rolled out: one pod per node
    of the pool, as `deploy/workers/pool.star` renders it."""
    nodes = yaml.safe_load((ROOT / f"deploy/presets/{preset}.yaml").read_text())["nodes"]
    pools = {"compile", "simulate", "aggregate"}
    counts: dict[str, int] = {}
    for node in nodes:
        if node["role"] in pools:
            counts[f"{node['role']}-worker"] = (
                counts.get(f"{node['role']}-worker", 0) + node["count"]
            )
    return counts


READY_DEADLINE_S = 300


def restore_replicas(runner=subprocess.run, preset: str = PRESET) -> list[str]:
    """Scales each pool Deployment back to the preset's count and waits for its pods to be Ready,
    returning what it changed. The characterization sweeps end with a pool at one pod, so a soak
    that followed one would run its long jobs on a single slot and starve the rest of the load."""
    have = read_replicas(runner)
    changed = []
    for name, want in preset_replicas(preset).items():
        if have.get(name) == want:
            continue
        for command in (
            ["scale", f"deployment/{name}", f"--replicas={want}"],
            ["rollout", "status", f"deployment/{name}", f"--timeout={READY_DEADLINE_S}s"],
        ):
            done = runner(
                ["kubectl", "--context", KUBE_CONTEXT, "-n", "dsy-workers", *command],
                capture_output=True,
                text=True,
                timeout=READY_DEADLINE_S + 30,
            )
            if done.returncode != 0:
                raise SoakAbort([f"{name} could not be scaled to {want}: {done.stderr.strip()}"])
        changed.append(f"{name} {have.get(name)} -> {want}")
    return changed


class ScratchBucket:
    """The expiry check of spec section 0.2: a bucket with a one-day `Days` rule and one object.

    The lifecycle job runs hourly and can be a day late, so an object still there at hour 27 is
    not a failure and one still there at hour 50 is reported as not observed.
    """

    BUCKET = "dsy-soakcheck"
    KEY = "expiry-probe"

    def __init__(self, s3):
        self.s3 = s3

    def begin(self) -> None:
        self.s3.create_bucket(Bucket=self.BUCKET)
        self.s3.put_bucket_lifecycle_configuration(
            Bucket=self.BUCKET,
            LifecycleConfiguration={
                "Rules": [
                    {
                        "ID": "soak-expiry",
                        "Status": "Enabled",
                        "Filter": {"Prefix": ""},
                        "Expiration": {"Days": 1},
                    }
                ]
            },
        )
        self.s3.put_object(Bucket=self.BUCKET, Key=self.KEY, Body=b"expiry")

    def observe(self, hour: int) -> str:
        listed = self.s3.list_objects_v2(Bucket=self.BUCKET, Prefix=self.KEY)
        present = listed.get("KeyCount", 0) > 0
        if not present:
            return "the object has expired"
        return "present, not yet due" if hour < EXPIRY_HOURS[-1] else "not observed: still present"

    def state(self) -> dict:
        """The objects the bucket holds now."""
        listed = self.s3.list_objects_v2(Bucket=self.BUCKET)
        return {"bucket": self.BUCKET, "objects": [i["Key"] for i in listed.get("Contents", [])]}

    def end(self) -> None:
        for item in self.s3.list_objects_v2(Bucket=self.BUCKET).get("Contents", []):
            self.s3.delete_object(Bucket=self.BUCKET, Key=item["Key"])
        self.s3.delete_bucket(Bucket=self.BUCKET)


def scratch_bucket(env: Mapping[str, str] = os.environ) -> ScratchBucket | None:
    """The check against the store the cluster runs, or None when the admin credentials of
    `just up` are not named in the environment."""
    endpoint, credentials = env.get("DSY_SOAKCHECK_ENDPOINT"), env.get("DSY_SOAKCHECK_CREDENTIALS")
    if not endpoint or not credentials:
        return None
    from dsy_storecheck.s3 import client, load_credentials

    return ScratchBucket(client(endpoint, load_credentials(Path(credentials))["admin"]))


PATCH_TEMPLATE_ENV = "DSY_SOAK_PATCH_TEMPLATE"
CLASS_PRESETS = (LONG_PRESET, "soak-long-30m")


class PatchRefused(Exception):
    """The template for the pause's resume cannot be used."""


@dataclass(frozen=True)
class ResumePatch:
    template: dict
    # The patched bundle when the template names it, which the resume uploads before it sends the
    # template.
    bundle: bytes | None


def resume_patch(env: Mapping[str, str] = os.environ) -> ResumePatch:
    """The job template that the pause resumes the long job with: the JSON file named in the
    environment, or else the committed patch template. A template naming the patched bundle carries
    it for the upload; any other bundle a named template names must be in the store already.

    Raises PatchRefused for a file that holds no JSON object, and for a committed template that
    names a bundle the workload library no longer builds, so a run never starts with a resume the
    API would refuse.
    """
    named = env.get(PATCH_TEMPLATE_ENV)
    path = Path(named) if named else patch.TEMPLATE
    try:
        template = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise PatchRefused(
            f"the patch template {path} is not a JSON job template: {error}"
        ) from error
    if not isinstance(template, dict):
        raise PatchRefused(f"the patch template {path} is not a JSON object")
    data = patch.bundle_bytes()
    if hashlib.sha256(data).hexdigest() in patch.sources(template):
        return ResumePatch(template, data)
    if named:
        return ResumePatch(template, None)
    raise PatchRefused(
        f"the patch template {path} names a bundle that the workload library no longer builds; "
        "write it again with `uv run --frozen python -m dsy_characterize.soak.patch`"
    )


def live_jobs(folder: RunFolder, resume: ResumePatch, stack: ExitStack, epoch: float):
    """The pause's `Jobs` over the control API, a loopback forward to Prometheus held by `stack`,
    and the ledgers `dsy-load` keeps for the long class."""
    from dsy_faults.alerts import forwarded
    from dsy_obs.query import prom

    from ..report.runner import dispatch_endpoint
    from .jobs import CONTROL_ENDPOINT, ControlJobs, find_long_job

    address = stack.enter_context(forwarded(KUBE_CONTEXT, "dsy-obs", "svc/prometheus", 9090))
    control = f"http://{CONTROL_ENDPOINT}"
    ledgers = [export.ledger_id(folder.path.name, name) for name in CLASS_PRESETS]
    jobs = ControlJobs(
        lambda: find_long_job(ledgers[0]),
        resume.template,
        Controller(control),
        Reads(f"http://{dispatch_endpoint()}", control),
        lambda expr: prom(address, expr),
        epoch,
        ledgers,
        bundle=resume.bundle,
    )
    return jobs, lambda: jobs.job.job_id


def app_sql(query: str, runner=subprocess.run):
    """The one JSON value a query of the application database selects, run by `psql` in the
    database's pod in a read-only session, so no database port is forwarded for a run of days."""
    done = runner(
        ["kubectl", "--context", KUBE_CONTEXT, "-n", "dsy-infra", "exec", "appdb-0", "--",
         "env", "PGOPTIONS=-c default_transaction_read_only=on",
         "psql", "-U", "postgres", "-d", "postgres", "-At", "-v", "ON_ERROR_STOP=1", "-c", query],
        capture_output=True,
        text=True,
        timeout=600,
    )  # fmt: skip
    if done.returncode != 0:
        raise OSError(f"psql exited {done.returncode}: {done.stderr.strip()}")
    return json.loads(done.stdout)


def reconcile_copy(run_id: str, root: Path, control: str, runner=subprocess.run) -> dict:
    """`dsy-load reconcile` of the copy of a ledger kept under `root`, reading jobs from the control
    listener at `control`. Reconcile writes what it sees to the ledger it reads, so it reads the
    copy and the ledger of a running load keeps one writer."""
    done = runner(
        [sys.executable, "-m", "dsy_loadgen", "reconcile", run_id, "--control-endpoint", control],
        env={**os.environ, "DSY_LOAD_STATE": str(root)},
        capture_output=True,
        text=True,
        timeout=3600,
        cwd=ROOT,
    )
    if done.returncode not in (0, 1):
        raise OSError(
            f"dsy-load reconcile {run_id} exited {done.returncode}: {done.stderr.strip()}"
        )
    return json.loads((root / run_id / "reconcile.json").read_text())


async def _workflows(address: str, query: str) -> list[dict]:
    from dsy_workflow.testing import connect

    client = await connect(address, attempts=1)
    return [
        {
            "workflow_id": w.id,
            "run_id": w.run_id,
            "type": w.workflow_type,
            "status": w.status.name if w.status else None,
            "start_time": w.start_time.isoformat(),
            "close_time": w.close_time.isoformat() if w.close_time else None,
            "history_length": w.history_length,
        }
        async for w in client.list_workflows(query)
    ]


async def _history(address: str, job_id: str) -> list[dict]:
    import dsy_keys
    from dsy_workflow.testing import connect
    from google.protobuf.json_format import MessageToDict

    client = await connect(address, attempts=1)
    handle = client.get_workflow_handle(dsy_keys.workflow_id(job_id))
    return [MessageToDict(event) async for event in handle.fetch_history_events()]


@contextmanager
def live_readers(expiry: ScratchBucket | None = None) -> Iterator[export.Readers]:
    """The readers of one export over the cluster. Each forward opens on the first read that needs
    it and closes with the export, so a Temporal outage of the timetable costs only the reads of
    Temporal."""
    import asyncio

    from dsy_faults.alerts import forwarded
    from dsy_loadgen.ledger import state_dir
    from dsy_loadgen.verify import store_clock, store_reader
    from dsy_obs.query import prom

    from ..report.collect import live_fetch
    from ..report.runner import dispatch_endpoint
    from .jobs import CONTROL_ENDPOINT

    with ExitStack() as stack:
        opened: dict[str, Any] = {}

        def once(key: str, open_: Callable[[], Any]) -> Any:
            if key not in opened:
                opened[key] = open_()
            return opened[key]

        def prometheus() -> str:
            return once(
                "prometheus",
                lambda: stack.enter_context(
                    forwarded(KUBE_CONTEXT, "dsy-obs", "svc/prometheus", 9090)
                ),
            )

        def temporal() -> str:
            return once(
                "temporal",
                lambda: stack.enter_context(
                    forwarded(KUBE_CONTEXT, "dsy-infra", "svc/temporal-frontend", 7233)
                ).removeprefix("http://"),
            )

        def objectstore() -> str:
            # The cluster publishes no host port for the object store, so the readers go through
            # a forward of their own and not the loadgen's default address.
            return once(
                "objectstore",
                lambda: stack.enter_context(
                    forwarded(KUBE_CONTEXT, "dsy-infra", "svc/objectstore", 8333)
                ),
            )

        def store() -> Callable[[str], bytes]:
            return once("store", lambda: store_reader(objectstore()))

        def clock() -> Callable[[str], float]:
            return once("clock", lambda: store_clock(objectstore()))

        reads = Reads(f"http://{dispatch_endpoint()}", f"http://{CONTROL_ENDPOINT}")
        yield export.Readers(
            series=lambda expr, start, end, step: live_fetch(prometheus())(expr, start, end, step),
            instant=lambda expr: prom(prometheus(), expr),
            sql=app_sql,
            reconcile=lambda run_id, root: reconcile_copy(run_id, root, CONTROL_ENDPOINT),
            ledgers=state_dir(),
            job=reads.job,
            read_object=lambda uri: store()(uri),
            stored_at=lambda uri: clock()(uri),
            workflows=lambda query: asyncio.run(_workflows(temporal(), query)),
            history=lambda job_id: asyncio.run(_history(temporal(), job_id)),
            pods=read_pods,
            scratch=expiry.state if expiry else lambda: None,
        )


def live_ports(
    folder: RunFolder, stack: ExitStack, mode: Mode, resume: ResumePatch | None
) -> Ports:
    from dsy_faults.kube import KubeCluster

    for change in restore_replicas():
        print(f"scaled {change}")
    cluster = KubeCluster()
    jobs = long_job_id = None
    expiry = scratch_bucket()
    if not mode.rehearsal and resume is not None:
        jobs, long_job_id = live_jobs(folder, resume, stack, time.time())
    return Ports(
        cluster=cluster,
        injectors={
            **timetable.catalogue_injectors(folder.path / "scenarios"),
            **timetable.cluster_injectors(cluster.pods),
        },
        preflight=lambda: preflight.evaluate(
            preflight.read_probe(PRESET, PREFLIGHT_JOBS, MODES["run"].length_s, EXPORT_INTERVAL_S)
        ),
        read_slots=read_replicas,
        start_load=lambda name, fault_in_s: start_dsy_load(name, folder.path, fault_in_s),
        cancel_open=lambda name: cancel_open_jobs(export.ledger_id(folder.path.name, name)),
        monitor=live_monitor(folder, PRESET),
        source=export.LiveSource(folder.path, lambda: live_readers(expiry)),
        expiry=expiry,
        abort_requested=lambda: (folder.path / "abort.requested").exists(),
        jobs=jobs,
        long_job_id=long_job_id,
    )


PREFLIGHT_JOBS = 100_000
EXPORT_INTERVAL_S = export.INTERVAL_S


def request_abort() -> int:
    pointer = current_pointer()
    if not pointer.exists():
        print("refused: no soak run is recorded as current", file=sys.stderr)
        return REFUSED
    folder = Path(pointer.read_text().strip())
    (folder / "abort.requested").write_text("requested\n")
    print(f"abort requested for {folder.name}")
    return COMPLETED


def recompute(folder: Path) -> int:
    """Rewrites the result and its write-up of a run folder from its `evidence.json` and the gaps
    its `manifest.json` names, with no cluster."""
    previous = json.loads((folder / "soak-result.json").read_text())
    collection = export.FileSource(folder).collect()
    evidence = collection.evidence
    recorded = folder / "pause.json"
    if recorded.exists() and "C14" in evidence:
        evidence["C14"].setdefault("pause", json.loads(recorded.read_text()))
    outcomes, gaps = export.compute(evidence, collection.gaps)
    header = previous["header"]
    document = export.result_document(
        export.Header(
            header["run_id"],
            date.fromisoformat(header["date"]),
            header["git_sha"],
            header["preset"],
            header["host_class"],
            header["rehearsal"],
            header["duration_s"],
        ),
        outcomes,
        gaps,
        explained=bool(gaps),
    )
    (folder / "soak-result.json").write_text(json.dumps(document, indent=2) + "\n")
    tt = json.loads((folder / "timetable.json").read_text())
    (folder / "soak-result.md").write_text(export.render(document, tt, []))
    return ABORTED if gaps else (FAILED if "fail" in export.verdicts(document).values() else 0)


def export_last_hour(ledgers: list[str]) -> int:
    """`soak export` with no folder: an export of the cluster's last hour, reading the ledgers of
    the named `dsy-load` runs, into a new run folder with a result computed from it, which
    `soak export <folder>` recomputes from the export alone."""
    sha, day = git_sha(), datetime.now(UTC).date()
    mode = Mode("export", 3600, True)
    header = header_for(mode, sha, host_class(preflight.read_host()), day)
    folder = RunFolder(data_dir(), f"{header.run_id}-{int(time.time())}").create()
    document = timetable.Timetable(mode.length_s, True, None, ()).as_document()
    folder.write_json("timetable.json", document)
    try:
        slots = read_replicas()
    except SoakAbort:
        slots = {}
    record = export.RunRecord(
        run_name=folder.path.name,
        started=time.time() - mode.length_s,
        upto_s=mode.length_s,
        length_s=mode.length_s,
        rehearsal=True,
        git_sha=sha,
        timetable=document,
        ledgers=ledgers,
        slots=slots,
        final=True,
    )
    collection = export.LiveSource(folder.path, live_readers).collect(record)
    outcomes, gaps = export.compute(collection.evidence, collection.gaps)
    result = export.result_document(header, outcomes, gaps, explained=bool(gaps))
    folder.write_json("soak-result.json", result)
    (folder.path / "soak-result.md").write_text(export.render(result, document, []))
    print(json.dumps(export.verdicts(result), sort_keys=True))
    print(f"export: {folder.path}")
    return ABORTED if gaps else (FAILED if "fail" in export.verdicts(result).values() else 0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="soak")
    parser.add_argument(
        "command", choices=[*MODES, "export", "abort", "holders"], help="what to do"
    )
    parser.add_argument("folder", nargs="?", type=Path, help="export: the run folder")
    parser.add_argument(
        "--ledger",
        action="append",
        default=[],
        help="export with no folder: a dsy-load run id whose ledger the export reads",
    )
    parser.add_argument("--seed", type=int, default=16, help="the timetable's seed")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return USAGE if stop.code else 0
    if args.command == "holders":
        if os.environ.get("DSY_CLUSTER_LOCK_HELD"):
            return 0
        holders = lock_holders()
        if holders:
            print(f"refused: the cluster lock is held by {'; '.join(holders)}", file=sys.stderr)
            return REFUSED
        return 0
    if args.command == "abort":
        return request_abort()
    if args.command == "export":
        return recompute(args.folder) if args.folder else export_last_hour(args.ledger)

    mode = MODES[args.command]
    host = host_class(preflight.read_host())
    if mode.name == "run" and not has_accepted_baseline(PRESET, host, BASELINES):
        print(
            f"refused: no accepted baseline for preset {PRESET} and host class {host} "
            f"in {BASELINES.relative_to(ROOT)}",
            file=sys.stderr,
        )
        return REFUSED
    resume = None
    if mode.name == "run":
        try:
            resume = resume_patch()
        except PatchRefused as error:
            print(f"refused: {error}", file=sys.stderr)
            return REFUSED
    sha = git_sha()
    day = datetime.now(UTC).date()
    attempt = 1
    while (data_dir() / header_for(mode, sha, host, day, attempt).run_id).exists():
        attempt += 1
    folder = RunFolder(data_dir(), header_for(mode, sha, host, day, attempt).run_id).create()
    current_pointer().write_text(f"{folder.path}\n")
    with ExitStack() as stack:
        try:
            ports = live_ports(folder, stack, mode, resume)
        except SoakAbort as stop:
            print(f"refused: {'; '.join(stop.evidence)}", file=sys.stderr)
            return REFUSED
        outcome = run_soak(mode, ports, folder, args.seed, sha, day)
    if outcome.refusal:
        print(f"refused: {outcome.refusal}", file=sys.stderr)
    else:
        verdicts = export.verdicts(outcome.result)
        print(json.dumps(verdicts, sort_keys=True))
        print(f"result: {folder.path / 'soak-result.json'}")
    return outcome.exit_code


if __name__ == "__main__":
    sys.exit(main())
