"""What the points read and drive on a live cluster: the simulate and compile Deployments, one
load step through `dsy-load`, and the ledger it wrote.

Every seam is a plain callable, so the points are tested without a cluster."""

import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dsy_dispatchapi.control_table import TERMINAL
from dsy_loadgen import cli
from dsy_loadgen.commands.reconcile import CONTROL_ENDPOINT
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.models import Scenario

CONTEXT = "kind-dsy"
NAMESPACE = "dsy-workers"
SIMULATE = f"{NAMESPACE}/simulate-worker"
COMPILE = f"{NAMESPACE}/compile-worker"
READY_DEADLINE_S = 600.0
RECONCILE_WAIT_S = 6 * 3600.0


class StepFailed(Exception):
    """A load step that did not end with every job accepted and reconciled."""


@dataclass(frozen=True)
class PodState:
    name: str
    node: str | None
    phase: str
    ready: bool
    reason: str | None = None


@dataclass(frozen=True)
class StepRun:
    run_id: str
    accepted_at: float
    terminal_at: list[float]
    end_to_end_s: list[float]
    jobs: int
    succeeded: int
    duplicates: int


@dataclass
class Live:
    """The cluster the points drive. Each field is replaced in a test."""

    scale: Callable[[str, int], None]
    pods: Callable[[str], list[PodState]]
    deployment_facts: Callable[[str], dict[str, Any]]
    node_facts: Callable[[], list[dict[str, Any]]]
    run_step: Callable[[Scenario, str], StepRun]
    instant: Callable[[str], list[dict]]
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.time
    ready_deadline_s: float = READY_DEADLINE_S
    notes: list[str] = field(default_factory=list)


def _kubectl(*args: str) -> Any:
    done = subprocess.run(
        ["kubectl", f"--context={CONTEXT}", *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise StepFailed(f"kubectl {' '.join(args)}: {done.stderr.strip()}")
    return json.loads(done.stdout)


def read_pods(deployment: str) -> list[PodState]:
    namespace, _, name = deployment.partition("/")
    items = _kubectl(
        "get", "pods", "-n", namespace, "-l", f"app.kubernetes.io/name={name}", "-o", "json"
    )["items"]
    pods = []
    for item in items:
        status = item.get("status", {})
        conditions = {c["type"]: c for c in status.get("conditions", [])}
        scheduled = conditions.get("PodScheduled", {})
        pods.append(
            PodState(
                name=item["metadata"]["name"],
                node=item.get("spec", {}).get("nodeName"),
                phase=status.get("phase", "Unknown"),
                ready=conditions.get("Ready", {}).get("status") == "True",
                reason=scheduled.get("message") if scheduled.get("status") == "False" else None,
            )
        )
    return pods


def read_deployment_facts(deployment: str) -> dict[str, Any]:
    namespace, _, name = deployment.partition("/")
    spec = _kubectl("get", "deployment", name, "-n", namespace, "-o", "json")["spec"]
    pod = spec["template"]["spec"]
    resources = pod["containers"][0].get("resources", {})
    return {
        "replicas": spec.get("replicas"),
        "node_selector": pod.get("nodeSelector", {}),
        "affinity": pod.get("affinity"),
        "topology_spread": pod.get("topologySpreadConstraints"),
        "requests": resources.get("requests", {}),
        "limits": resources.get("limits", {}),
    }


def read_node_facts() -> list[dict[str, Any]]:
    return [
        {
            "name": n["metadata"]["name"],
            "labels": n["metadata"].get("labels", {}),
            "allocatable": n["status"]["allocatable"],
        }
        for n in _kubectl("get", "nodes", "-o", "json")["items"]
    ]


def ready_count(pods: list[PodState]) -> int:
    return sum(1 for p in pods if p.ready)


def scale_and_wait(live: Live, deployment: str, replicas: int) -> list[PodState]:
    """Scales a Deployment and waits for `replicas` pods Ready and no other pod, up to the
    deadline. Returns the pods as last read, which a caller compares with the request: a pod that
    cannot be scheduled stays Pending and its reason is in `PodState.reason`."""
    live.scale(deployment, replicas)
    deadline = live.now() + live.ready_deadline_s
    while True:
        pods = live.pods(deployment)
        if ready_count(pods) == replicas and len(pods) == replicas:
            return pods
        if live.now() >= deadline:
            return pods
        live.sleep(5.0)


def to_epoch(value) -> float:
    return value.timestamp()


def read_step(run_id: str, jobs: int) -> StepRun:
    """The ledger of a finished run as accept and terminal times. A job's end to end runs from its
    `created_at` to its `terminal_at` as the API answered them on its first terminal `job` line."""
    lines, _ = read(RunDir(run_id).ledger)
    accepted: dict[str, float] = {}
    duplicates = 0
    ended: dict[str, Any] = {}
    for line in lines:
        if line.kind == "entry" and line.outcome == "accepted" and line.job_id:
            if line.job_id in accepted:
                duplicates += 1
            accepted.setdefault(line.job_id, to_epoch(line.ts))
        elif line.kind == "observation" and line.name == "job" and line.status in TERMINAL:
            ended.setdefault(line.job_id, line)
    terminal, e2e = [], []
    for job_id, seen in ended.items():
        if seen.created_at is None or seen.terminal_at is None:
            raise StepFailed(f"{run_id}: job {job_id} ended with no created_at and terminal_at")
        end = to_epoch(seen.terminal_at)
        terminal.append(end)
        e2e.append(end - to_epoch(seen.created_at))
    return StepRun(
        run_id=run_id,
        accepted_at=min(accepted.values()) if accepted else 0.0,
        terminal_at=sorted(terminal),
        end_to_end_s=e2e,
        jobs=jobs,
        succeeded=sum(1 for s in ended.values() if s.status == "succeeded"),
        duplicates=duplicates,
    )


def dsy_load_step(
    directory: Path, endpoint: str, control: str = CONTROL_ENDPOINT
) -> Callable[[Scenario, str], StepRun]:
    """Runs one scenario through `dsy-load run` and then `reconcile --wait --times`, so the step
    ends when no job is in progress and each ended job carries its own times, and reads its
    ledger."""

    def run(scenario: Scenario, run_id: str) -> StepRun:
        path = directory / f"{run_id}.yaml"
        path.write_text(
            yaml.safe_dump(scenario.model_dump(mode="json", by_alias=True, exclude_none=True))
        )
        code = cli.main(["run", str(path), "--run-id", run_id, "--endpoint", endpoint])
        if code != 0:
            raise StepFailed(f"dsy-load run {run_id} exited {code}")
        code = cli.main(
            [
                "reconcile", run_id, "--wait", "--times",
                "--endpoint", endpoint, "--control-endpoint", control,
            ]
        )  # fmt: skip
        if code != 0:
            raise StepFailed(f"dsy-load reconcile {run_id} exited {code}")
        return read_step(run_id, scenario.jobs)

    return run
