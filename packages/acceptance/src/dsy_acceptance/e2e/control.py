"""Scenario C1: a running paced job is paused and resumed through the control API, and ends from
the checkpoint its pause stored, with the source bundle as it was or patched.

The scenario takes its clients as arguments, so a fake drives every verdict without a cluster.
"""

import hashlib
import io
import json
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from dsy_kernel.expected import expected_blocks
from dsy_kernel.reader import read, same_blocks
from dsy_keys import attempt_identity
from dsy_workflow.harness.cluster import TERMINAL
from dsy_workloads import bundle

from ..clients import Failed, api
from . import wait

# 350 simulated seconds at 10 a second is 35 slices of one second, so a pause lands while it runs,
# at a duty cycle that leaves the 250m simulate slot idle.
PACED = {
    "workload": "paced_sim",
    "args": {"sim_seconds": 350, "pace": 10, "duty_pct": 2, "heartbeat_every": 5},
    "seed": 7,
}
# Shorter than the run, so the checkpoints of a resumed attempt are told from the one it restored.
INTERVAL_S = 5
# The task that simulates, which the checkpoint rows and the result are read from.
SIM = "sim"
# The identities of contracts/store/roles.yaml that read each: only the simulate role reads the
# checkpoint bucket, and export reads the results.
CHECKPOINT_ROLE = "simulate"
RESULT_ROLE = "export"
# The states a paused and resumed job shows, in order, with others allowed between them.
SEQUENCE = ("pausing", "paused", "succeeded")
PAUSE_S = 60.0
RUN_S = 120.0
END_S = 240.0


class Jobs(Protocol):
    def submit_one(self, document: dict, batch_key: str) -> str: ...

    def status(self, job_id: str) -> dict: ...


def shown(answer: dict) -> str:
    """What a status read or a control answer shows of a job: its view, else its status."""
    return answer.get("view") or answer["status"]


def running_tasks(answer: dict) -> list[str]:
    return [
        t["id"] for t in (answer.get("detail") or {}).get("tasks", []) if t["state"] == "running"
    ]


class Trail:
    """The states a job showed, each once in a run of the same state, and the status answers that
    ended the pause and the run."""

    def __init__(self) -> None:
        self.states: list[str] = []
        self.job_id = ""
        self.paused: dict = {}
        self.ended: dict = {}

    def add(self, answer: dict) -> dict:
        state = shown(answer)
        if not self.states or self.states[-1] != state:
            self.states.append(state)
        return answer

    @property
    def last(self) -> str:
        return self.states[-1] if self.states else "none"


def until(
    jobs: Jobs, job_id: str, trail: Trail, done: Callable[[dict], bool], timeout_s: float, what: str
) -> dict:
    """Polls the status until `done` holds, recording each state. A timeout is an AssertionError
    that names the state seen last."""

    def check() -> dict | None:
        answer = trail.add(jobs.status(job_id))
        if answer["status"] in TERMINAL and not done(answer):
            raise AssertionError(f"{job_id} ended {answer['status']} before {what}: {trail.states}")
        return answer if done(answer) else None

    try:
        return wait(check, timeout_s, f"{what} of {job_id}")
    except TimeoutError:
        raise AssertionError(
            f"no {what} of {job_id} in {timeout_s:.0f} s, last {trail.last}: {trail.states}"
        ) from None


def pause_resume(
    jobs: Jobs,
    act: Callable[..., dict],
    document: dict,
    batch_key: str,
    timeouts: tuple[float, float, float] = (RUN_S, PAUSE_S, END_S),
    patch: dict | None = None,
    guest_running: Callable[[str], bool] = lambda job_id: True,
) -> Trail:
    """Submits the paced job, pauses it while its simulate task runs, checks the pause released
    the slot, resumes it, with `patch` as the template of the resume when given, and waits for
    `succeeded`. `guest_running(job_id)` holds once the guest has run long enough to have a
    checkpoint to stop at, which the status does not show. Returns the states seen and the answers
    that ended the pause and the run."""
    run_s, pause_s, end_s = timeouts
    job_id = jobs.submit_one(document, batch_key)
    trail = Trail()
    trail.job_id = job_id

    def simulating(answer: dict) -> bool:
        return (
            answer["status"] == "running" and SIM in running_tasks(answer) and guest_running(job_id)
        )

    until(jobs, job_id, trail, simulating, run_s, "running simulate task")
    trail.add(act(job_id, "pause"))
    trail.paused = until(jobs, job_id, trail, lambda a: a["status"] == "paused", pause_s, "pause")
    if held := running_tasks(trail.paused):
        raise AssertionError(f"{job_id} is paused but tasks {held} still hold a slot")
    trail.add(act(job_id, "resume") if patch is None else act(job_id, "resume", patch))
    trail.ended = until(jobs, job_id, trail, lambda a: a["status"] == "succeeded", end_s, "success")
    rest = iter(trail.states)
    if not all(state in rest for state in SEQUENCE):
        raise AssertionError(f"{job_id} showed {trail.states}, not {list(SEQUENCE)} in order")
    return trail


@dataclass(frozen=True)
class Checkpoint:
    """A stored checkpoint as the store holds it: the reference the status named, the progress its
    metadata states, and the simulated second its data object holds."""

    reference: dict
    progress: float
    second: int


def kept_checkpoint(answer: dict, task: str = SIM) -> dict | None:
    """The newest kept checkpoint reference of `task` in a status answer, None while it has none."""
    for status in (answer.get("detail") or {}).get("tasks", []):
        if status["id"] == task:
            return status.get("checkpoint")
    return None


def verified(fetch: Callable[[str], bytes], reference: dict) -> bytes:
    data = fetch(reference["uri"])
    if hashlib.sha256(data).hexdigest() != reference["sha256"]:
        raise Failed(f"{reference['uri']} does not hash to {reference['sha256']}")
    return data


def read_checkpoint(fetch: Callable[[str], bytes], reference: dict, total_s: int) -> Checkpoint:
    """Reads the checkpoint of `reference`, whose metadata names its one data object, and checks
    the progress the guest reported against the second its data holds, out of `total_s`."""
    meta = json.loads(verified(fetch, reference))
    objects = meta["objects"]
    if len(objects) != 1:
        raise Failed(f"{reference['uri']} names {len(objects)} data objects, want 1")
    second = json.loads(verified(fetch, objects[0]))["second"]
    if abs(meta["progress"] - second / total_s) > 1e-9:
        raise Failed(
            f"{reference['uri']} states progress {meta['progress']} but its data is at second "
            f"{second} of {total_s}"
        )
    return Checkpoint(reference, meta["progress"], second)


class Reads(Protocol):
    """What the checks read beside the status: an object of the store by uri, the event rows of a
    job, and the task inputs its workflow scheduled, each a dict as the activity received it."""

    def fetch(self, uri: str, role: str) -> bytes: ...

    def events(self, job_id: str) -> list: ...

    def requests(self, job_id: str) -> list[dict]: ...

    def activity_started(self, job_id: str) -> datetime | None: ...


def checkpoint_reader(reads: Reads) -> Callable[[str], bytes]:
    return lambda uri: reads.fetch(uri, CHECKPOINT_ROLE)


def task_inputs(reads: Reads, job_id: str, task: str = SIM) -> list[dict]:
    """The inputs of the task's attempts, in the order the workflow scheduled them."""
    return [r for r in reads.requests(job_id) if r["request"]["taskid"] == task]


def attempt_of(task_input: dict) -> str:
    return attempt_identity(task_input["task_attempt"], task_input["resume_counter"])


def first_checkpoint(reads: Reads, kept: dict, attempt: str, total_s: int) -> Checkpoint:
    """The first checkpoint `attempt` stored, which sits under the key of `kept` with the attempt
    swapped and segment 1. A successful attempt reports no checkpoint event, so the store is the
    only place it shows; its hash is taken from the object, since no reference names it."""
    prefix, _, _, name = kept["uri"].rsplit("/", 3)
    uri = f"{prefix}/{attempt}/1/{name}"
    try:
        data = reads.fetch(uri, CHECKPOINT_ROLE)
    except Exception as error:
        raise Failed(
            f"the resumed attempt {attempt} of {SIM} stored no checkpoint at {uri}"
        ) from error
    reference = {**kept, "uri": uri, "sha256": hashlib.sha256(data).hexdigest()}
    return read_checkpoint(checkpoint_reader(reads), reference, total_s)


GUEST_RUN_S = 12.0


def guest_running_for(reads: Reads, seconds: float = GUEST_RUN_S) -> Callable[[str], bool]:
    """True once the pending simulate activity started `seconds` ago, so the guest has passed its
    first interval and a pause stops it part of the way through. The event table has no
    task.started row until the attempt ends, so the workflow's pending activity is the live read."""

    def running(job_id: str) -> bool:
        started = reads.activity_started(job_id)
        return started is not None and (datetime.now(UTC) - started).total_seconds() >= seconds

    return running


def stored_before_pause(trail: Trail, reads: Reads, total_s: int) -> Checkpoint:
    """The checkpoint row the paused job showed, read from the store, a checkpoint the guest wrote
    part of the way through its run."""
    reference = kept_checkpoint(trail.paused)
    if reference is None:
        raise Failed(f"{trail.job_id} paused with no checkpoint row on {SIM}")
    kept = read_checkpoint(checkpoint_reader(reads), reference, total_s)
    if not 0 < kept.progress < 1:
        raise Failed(f"the pause checkpoint is at progress {kept.progress}, want a part of the run")
    return kept


def check_restore(trail: Trail, reads: Reads, kept: Checkpoint, total_s: int) -> dict:
    """The attempt after the pause restored the checkpoint the pause stored, started at its
    progress and went on from there, and the job's result is the straight run's. Returns the input
    of the resumed attempt."""
    runs = task_inputs(reads, trail.job_id)
    first, resumed = runs[0], runs[-1]
    if len(runs) < 2 or first["request"]["data"].get("resume_checkpoint"):
        raise Failed(f"{SIM} ran {len(runs)} attempts, the first with a checkpoint to restore")
    restored = resumed["request"]["data"].get("resume_checkpoint")
    if restored != kept.reference:
        raise Failed(f"the resumed {SIM} restores {restored}, not the paused row {kept.reference}")
    start = read_checkpoint(checkpoint_reader(reads), restored, total_s)
    if start != kept:
        raise Failed(f"the resumed {SIM} starts at {start}, the checkpoint row held {kept}")
    mine = attempt_of(resumed)
    advanced = first_checkpoint(reads, kept.reference, mine, total_s)
    if advanced.progress <= start.progress:
        raise Failed(f"{mine} stored progress {advanced.progress}, not past its start {start}")
    result = [r for r in trail.ended["results"] if r["producer"]["task"] == SIM][-1:]
    if not result or result[0]["producer"]["attempt"] != mine:
        raise Failed(f"the result of {SIM} is {result}, not from the resumed attempt {mine}")
    parsed = read(io.BytesIO(verified(lambda uri: reads.fetch(uri, RESULT_ROLE), result[0])))
    seed, args = PACED["seed"], PACED["args"]
    different = same_blocks(expected_blocks("paced_sim", seed, args), parsed["blocks"])
    if parsed["seed"] != seed or different:
        raise Failed(
            f"the resumed result differs from the straight run of seed {seed}: {different}"
        )
    return resumed


def component_of(task_input: dict) -> dict:
    """The component the attempt's request names."""
    found = [i for i in task_input["request"]["data"]["inputs"] if i["kind"] == "component"]
    if len(found) != 1:
        raise Failed(f"the request of {SIM} names {len(found)} components, want 1")
    return found[0]


def check_recompiled(trail: Trail, reads: Reads, build: str = "build") -> None:
    """After the resume the compile ran again, a cache miss for the patched source and no skip on
    a hit, and the resumed attempt read the component it made, not the first attempt's."""
    events = reads.events(trail.job_id)
    resumed_at = [n for n, e in enumerate(events) if e.type == "dev.dsy.job.resumed.v1"]
    if not resumed_at:
        raise Failed(f"{trail.job_id} stored no job.resumed event")
    after = [
        e.type.removeprefix("dev.dsy.").removesuffix(".v1")
        for e in events[resumed_at[-1] :]
        if e.task_id == build
    ]
    if "task.skipped" in after or not {"task.started", "task.succeeded"} <= set(after):
        raise Failed(f"after the resume {build} stored {after}, want a compile that ran, no hit")
    runs = task_inputs(reads, trail.job_id)
    before, now = component_of(runs[0]), component_of(runs[-1])
    if before["sha256"] == now["sha256"]:
        raise Failed(f"the resumed {SIM} reads the component of the first attempt {before['uri']}")


def paced_document(source: dict) -> dict:
    """The compile, the checkpointed paced simulate and the aggregate of a C1 job over `source`."""
    document = api.template(source, PACED, checkpoint=True)
    document["tasks"][SIM]["checkpoint_interval_s"] = INTERVAL_S
    return document


def paced_bundle(variant: str, patch: str | None = None) -> bytes:
    """The workload library bundle of `variant` that declares the checkpoint format paced_sim reads
    and writes. With `patch` the source of paced_sim differs by a line the guest never runs, so the
    bundle is another source hash with the same checkpoint format."""
    files = bundle.files(variant, bundle.CHECKPOINT_FORMATS)
    if patch is not None:
        name = "dsy_workloads/paced_sim.py"
        files[name] += f"\n# patched: {patch}\n".encode()
    with tempfile.TemporaryDirectory(prefix="dsy-bundle-") as work:
        return bundle.pack(Path(work), files).read_bytes()


def control_call(client: api.Api) -> Callable[..., dict]:
    """`act(job_id, action, template=None)` for pause and resume on the control listener of
    `client`, a resume carrying `template` as its patch."""

    def act(job_id: str, action: str, template: dict | None = None) -> dict:
        url = client.url(client.control, f"jobs/{job_id}/{action}")
        body = {"reason": "e2e", **({"template": template} if template else {})}
        code, answer = api.request(url, "POST", json.dumps(body).encode(), client.timeout_s)
        if code != 200:
            raise api.Failed(f"the {action} of {job_id} answered {code}: {answer}")
        return answer

    return act
