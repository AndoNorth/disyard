"""The engine outage scenarios against the running cluster: the `Platform` of `outage` over the
clients of the suite, and `perform`, which runs one catalogue id and writes its record."""

import asyncio
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from dsy_clusterkit import INFRA, kubectl
from dsy_faults import Observation, State
from dsy_faults import record as records
from dsy_faults.kube import KubeCluster
from dsy_faults.runner import RUN_DIR_ENV, catalogue, run_dir
from dsy_workflow.harness.cluster import TERMINAL

from ...clients import Failed, api, observability, postgres, temporal
from ...e2e import CONTEXT, CONTROL_API, DISPATCH, TENANT
from ...e2e.negatives import name_of
from ...fixtures import bundles
from ...smoke import forwarded
from . import outage
from .outage import Engine, JobEvidence

# About 175 s in the 250m simulate slot, so a task is still running when a long outage ends.
UNITS = 30000
HEARTBEAT_EVERY = 100
# The ci preset has one simulate slot, so a second job would wait behind the first for a run.
JOBS = 1
CALL_S = 30.0
HEARTBEAT_TIMEOUTS = 'sum(activity_task_timeout{timeout_type="Heartbeat"})'
READY_PORTS = (CONTROL_API, DISPATCH)
# A cold Temporal frontend takes minutes to answer, so the restore waits well past the bound.
RESTORE_S = 600.0


class EngineCluster(KubeCluster):
    """`KubeCluster` that also scales the stateful sets of the two databases."""

    def scale_workload(self, engine: Engine, replicas: int) -> None:
        self._kubectl(
            "scale",
            f"{engine.kind}/{engine.workload}",
            f"--namespace={engine.namespace}",
            f"--replicas={replicas}",
        )


def _ready(base: str) -> bool:
    try:
        with urllib.request.urlopen(f"{base}/readyz", timeout=5) as answer:
            return answer.status == 200
    except (urllib.error.URLError, OSError):
        return False


class Live:
    def __init__(self, cluster: EngineCluster):
        self.cluster = cluster
        self.client = api.Api(DISPATCH, CONTROL_API, TENANT, CALL_S)
        self.source = self.client.upload_source(bundles.variant("engines"))
        self.loop = asyncio.new_event_loop()

    def _document(self, seed: int) -> dict:
        simulate = {
            "workload": "cpu_burn",
            "args": {"units": UNITS, "heartbeat_every": HEARTBEAT_EVERY},
            "seed": seed,
        }
        return api.template(self.source, simulate)

    def submit(self, count: int) -> list[str]:
        key = api.batch_key("engines")
        return [
            self.client.submit_one(self._document(seed), f"{key}-{seed}") for seed in range(count)
        ]

    def _status(self, job_id: str) -> dict | None:
        try:
            return self.client.status(job_id)
        except (Failed, urllib.error.URLError, OSError, json.JSONDecodeError):
            return None

    def simulating(self, job_ids: list[str]) -> list[str]:
        running = []
        for job_id in job_ids:
            tasks = ((self._status(job_id) or {}).get("detail") or {}).get("tasks", [])
            if any(t["id"] == outage.SIM and t["state"] == "running" for t in tasks):
                running.append(job_id)
        return running

    def engine(self, engine: Engine, replicas: int) -> None:
        self.cluster.scale_workload(engine, replicas)

    def engine_ready(self, engine: Engine) -> Observation:
        out = kubectl(
            CONTEXT,
            f"--namespace={engine.namespace}",
            "get",
            f"{engine.kind}/{engine.workload}",
            "-o",
            "json",
        )
        status = json.loads(out)["status"]
        pods = status.get("readyReplicas", 0)
        answering = [_ready(base) for base in READY_PORTS]
        return Observation(pods >= 1 and all(answering), f"{pods} ready pods, /readyz {answering}")

    def _events(self, job_ids: list[str]) -> dict[str, list]:
        with forwarded(INFRA, "pod/appdb-0", 5432) as address, postgres.connect(address) as conn:
            return {job_id: postgres.events(conn, job_id) for job_id in job_ids}

    def _started(self, job_ids: list[str]) -> dict[str, list[int]]:
        return {
            job_id: [
                e.attempt
                for e in rows
                if name_of(e.type) == "task.started" and e.task_id == outage.SIM
            ]
            for job_id, rows in self._events(job_ids).items()
        }

    def rerunning(self, job_ids: list[str]) -> list[str]:
        return [j for j, started in self._started(job_ids).items() if len(set(started)) > 1]

    def finished(self, job_ids: list[str]) -> Observation:
        states = {j: (self._status(j) or {}).get("status", "unread") for j in job_ids}
        ended = [j for j, s in states.items() if s in TERMINAL]
        return Observation(len(ended) == len(job_ids), f"{len(ended)} of {len(job_ids)} ended")

    def read(self, job_ids: list[str]) -> list[JobEvidence]:
        events = self._events(job_ids)
        with forwarded(INFRA, "svc/temporal-frontend", 7233) as address:
            client = self.loop.run_until_complete(temporal.connect(address))
            found = self.loop.run_until_complete(temporal.executions(client, job_ids))
        evidence = []
        for job_id, rows in events.items():
            status = self._status(job_id) or {}
            sims = [r for r in status.get("results", []) if r["producer"]["task"] == outage.SIM]
            starts = [
                e for e in rows if name_of(e.type) == "task.started" and e.task_id == outage.SIM
            ]
            evidence.append(
                JobEvidence(
                    job_id=job_id,
                    status=status.get("status", "unread"),
                    started=[e.attempt for e in starts],
                    started_at=[e.event_time for e in starts],
                    succeeded_events=sum(1 for e in rows if name_of(e.type) == "job.succeeded"),
                    executions=found[job_id],
                    result_attempt=sims[-1]["producer"]["attempt"] if sims else None,
                    result_uri=sims[-1]["uri"] if sims else None,
                )
            )
        return evidence

    def heartbeat_timeouts(self) -> float:
        with forwarded("dsy-obs", "svc/prometheus", 9090) as address:
            found = observability.prom(f"http://{address}", HEARTBEAT_TIMEOUTS)
        return sum(float(item["value"][1]) for item in found)


def perform(
    scenario_id: str, directory: Path | None = None, clock: Callable[[], float] = time.monotonic
) -> Path:
    """Runs one engine outage on the cluster and writes its record, which is returned."""
    entry = next(e for e in catalogue() if e.id == scenario_id)
    engine, length = outage.parse(scenario_id)
    started = clock()
    cluster = EngineCluster()
    live = Live(cluster)
    try:
        run = outage.run_outage(entry, live, cluster, engine, length, JOBS)
    finally:
        # A run that stopped mid-outage must not leave the engine down for the next scenario.
        cluster.scale_workload(engine, 1)
        cluster.wait_for(
            State("the platform is ready", lambda: live.engine_ready(engine)), RESTORE_S
        )
    sentences, as_expected = outage.observed(engine, length, run)
    if cluster.alert_cause:
        sentences.append(f"the alerts could not be read: {cluster.alert_cause}")
    record = records.build(
        entry,
        observed=sentences,
        outcome="pass" if as_expected else "fail",
        invariants=outage.invariants(entry, run),
        recovery_s=run.recovery_s,
        total_s=clock() - started,
    )
    return records.write(record, directory or run_dir())


__all__ = ["RUN_DIR_ENV", "UNITS", "perform"]
