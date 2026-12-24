"""The cluster side of the intake scenarios: the reads and injections that `broker` and the other
scenario modules take as arguments, bound to the running cluster dsy.

Every injection goes through `KubeCluster`, which refuses to run without the cluster lock.
"""

import asyncio
import contextlib
import json
import re
import subprocess
import time
import urllib.request
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dsy_broker.client import connect
from dsy_broker.contract import topology
from dsy_broker.models import Outcome
from dsy_broker.suite import credentials
from dsy_clusterkit import CONTROL, INFRA, kubectl, ready, state_dir
from dsy_faults.docker import require_lock, require_started
from dsy_faults.kube import KubeCluster
from dsy_keys import job_id as job_id_of
from dsy_workflow.harness import echo_params
from dsy_workflow.harness.cluster import make_deployed_current
from temporalio.api.enums.v1 import PendingActivityState
from temporalio.service import RPCError

from ...clients import api, observability, postgres, temporal
from ...e2e import CONTEXT, CONTROL_API, DISPATCH, TENANT, batch_key
from ...e2e import intake as intake_logic
from ...e2e.negatives import name_of
from ...fixtures import bundles
from ...smoke import forwarded
from . import dispatch_pause
from .crash import Call

BROKER_SELECTOR = "app=rabbitmq"
ADMISSION_SELECTOR = "app.kubernetes.io/name=admission"
ADMISSION = "deployment/admission"
CALL_S = 30.0
OBS = "dsy-obs"
QUEUE = re.compile(
    r'^rabbitmq_detailed_queue_messages_(ready|unacked)\{[^}]*queue="intake\.(?!dlq")'
)


def echo_document(client: api.Api, variant: str, simulate: dict | None = None) -> dict:
    """The echo template over the workload library bundle of `variant`, or the template whose
    simulate task runs `simulate`."""
    return api.template(client.upload_source(bundles.variant(variant)), simulate or echo_params())


@dataclass
class Intake:
    """The reads and the submits of one scenario on the e2e tenant."""

    client: api.Api
    document: dict
    appdb: str
    temporal_at: str

    def submit(self, count: int) -> list[str]:
        """A fresh batch of `count` jobs, and the ids of the entries that were accepted."""
        lines = api.batch(batch_key(), self.document, count)
        answers = api.stream(self.client.url(DISPATCH, "batches"), lines, self.client.timeout_s)
        return [a["job_id"] for a in answers if a.get("outcome") == "accepted"]

    def status(self, job_id: str) -> str:
        return self.client.status(job_id)["status"]

    def report(self, job_id: str) -> dict:
        return self.client.status(job_id)

    def events(self, job_id: str) -> list:
        with postgres.connect(self.appdb) as conn:
            return postgres.events(conn, job_id)

    def published(self, ids: list[str]) -> dict[str, bool]:
        """Whether each row holds the receipt of a confirmed publish."""
        with postgres.connect(self.appdb) as conn:
            rows = conn.execute(
                "SELECT job_id::text, published_at IS NOT NULL FROM accepted_job "
                "WHERE job_id = ANY(%s::uuid[])",
                (ids,),
            ).fetchall()
        return {job_id: done for job_id, done in rows}

    def workflows(self, ids: list[str]) -> Counter:
        async def count() -> Counter:
            return await temporal.executions(await temporal.connect(self.temporal_at), ids)

        return asyncio.run(count())

    def accepted_event(self, job_id: str) -> tuple[bytes, str]:
        """The stored `job.accepted` event of the job, which is the canonical bytes that went to
        the intake queue, and the priority class of its queue."""
        with postgres.connect(self.appdb) as conn:
            row = postgres.job(conn, job_id)
            stored = [e for e in postgres.events(conn, job_id) if name_of(e.type) == "job.accepted"]
        return stored[0].body.encode(), row.priority_class

    def accepted_since(self, moment_s: float) -> list[str]:
        """The jobs of the e2e tenant accepted at or after the Unix time."""
        with postgres.connect(self.appdb) as conn:
            rows = conn.execute(
                "SELECT job_id::text FROM accepted_job "
                "WHERE tenant = %s AND created_at >= to_timestamp(%s)",
                (TENANT, moment_s),
            ).fetchall()
        return [row[0] for row in rows]

    def started(self, ids: list[str]) -> int:
        """How many of the jobs have a workflow, read by workflow id so that the search index
        cannot lag behind a start."""

        async def count() -> int:
            conn = await temporal.connect(self.temporal_at)
            found = 0
            for job_id in ids:
                found += await intake_logic.workflow_exists(
                    lambda j: temporal.describe(conn, j), job_id
                )
            return found

        return asyncio.run(count())


async def _current_build(address: str) -> None:
    await make_deployed_current(await temporal.connect(address), CONTEXT)


@contextlib.contextmanager
def intake(client: api.Api, variant: str, simulate: dict | None = None) -> Iterator[Intake]:
    document = echo_document(client, variant, simulate)
    with (
        forwarded(INFRA, "pod/appdb-0", 5432) as appdb,
        forwarded(INFRA, "svc/temporal-frontend", 7233) as at,
    ):
        # A first deploy has no current build, and a job then goes to no worker.
        asyncio.run(_current_build(at))
        yield Intake(client, document, appdb, at)


def intake_queue(priority_class: str) -> str:
    return (
        topology()
        .intake_queue.template.replace("<tenant>", TENANT)
        .replace("<class>", priority_class)
    )


@contextlib.contextmanager
def publisher() -> Iterator[Callable[[str, bytes], bool]]:
    """Publishes a body on an intake queue as the dispatch API's own broker user does, through a
    forward held for the block. The call says whether the broker accepted the body."""
    with forwarded(INFRA, "svc/rabbitmq", 5672) as address:
        connection = connect(address, credentials(state_dir() / "rabbitmq")["dispatch"])
        try:
            yield lambda queue, body: connection.publish(queue, body) is Outcome.ACCEPTED
        finally:
            connection.close()


@contextlib.contextmanager
def broker_address() -> Iterator[str]:
    with forwarded(INFRA, "svc/rabbitmq", 5672) as address:
        yield address


@contextlib.contextmanager
def alert_reader() -> Iterator[Callable[[str], bool]]:
    """Whether the dead-letter alert of admission is firing for a reason, read from Prometheus
    through a forward held for the block."""
    with forwarded(OBS, "svc/prometheus", 9090) as address:

        def firing(reason: str) -> bool:
            labels = f'alertname="DsyAdmissionDeadLettered",alertstate="firing",reason="{reason}"'
            expr = f"ALERTS{{{labels}}}"
            return bool(observability.prom(f"http://{address}", expr))

        yield firing


def pods(namespace: str, selector: str) -> list[dict]:
    listed = kubectl(
        CONTEXT, f"--namespace={namespace}", "get", "pods", "-l", selector, "-o", "json"
    )
    return json.loads(listed)["items"]


def replacement_ready(namespace: str, selector: str, gone: set[str]) -> Callable[[], bool]:
    """True once every pod the selector names is ready and none of them is one of `gone`."""

    def check() -> bool:
        found = pods(namespace, selector)
        return bool(found) and all(ready(p) and p["metadata"]["uid"] not in gone for p in found)

    return check


def delete(cluster: KubeCluster, selector: str) -> set[str]:
    """Force deletes the pods of the selector, and returns the uids they had."""
    return {p.uid for p in cluster.delete_pod(selector, 0)}


def scrape(namespace: str, resource: str, port: int, path: str = "/metrics") -> str:
    with forwarded(namespace, resource, port) as address:
        with urllib.request.urlopen(f"http://{address}{path}", timeout=CALL_S) as answer:
            return answer.read().decode()


def queue_held() -> int:
    """The messages the intake queues hold, ready or delivered and not yet acknowledged."""
    text = scrape(INFRA, "svc/rabbitmq", 15692, "/metrics/detailed?family=queue_coarse_metrics")
    return sum(
        int(float(line.rsplit(" ", 1)[1])) for line in text.splitlines() if QUEUE.match(line)
    )


def admission_repeats() -> float:
    """The messages the running admission pod acknowledged for a job whose workflow was already
    started: a start that found the workflow, or a row already running or ended. The pod is new
    after a kill, so each is a redelivery."""
    text = scrape(CONTROL, ADMISSION, 9464)
    return sum(
        float(line.rsplit(" ", 1)[1])
        for line in text.splitlines()
        if line.startswith("dsy_admission_duplicates_total")
        or re.match(r'dsy_admission_skipped_total\{[^}]*reason="(started|ended)"', line)
    )


def admission_replicas() -> int:
    got = kubectl(
        CONTEXT, f"--namespace={CONTROL}", "get", ADMISSION, "-o", "jsonpath={.spec.replicas}"
    )
    return max(int(got or 1), 1)


def scale_admission(replicas: int) -> None:
    kubectl(CONTEXT, f"--namespace={CONTROL}", "scale", ADMISSION, f"--replicas={replicas}")


def _pod_ip(namespace: str, selector: str) -> tuple[str, str]:
    """The node and address of the one pod the selector names."""
    found = pods(namespace, selector)
    if len(found) != 1:
        raise RuntimeError(f"{selector} names {len(found)} pods, not one")
    return found[0]["spec"]["nodeName"], found[0]["status"]["podIP"]


def drop_acks(cluster: KubeCluster) -> Callable[[], None]:
    """Adds a rule on the admission pod's node that drops what the pod sends to the broker, so an
    acknowledgement it writes never arrives while the pod keeps running. Returns the call that
    takes the rule away. Needs the cluster lock and a cluster `just up` started, as every
    injection does."""
    require_lock()
    require_started(cluster.cluster)
    node, admission = _pod_ip(CONTROL, ADMISSION_SELECTOR)
    _, broker_ip = _pod_ip(INFRA, BROKER_SELECTOR)
    rule = [
        "FORWARD",
        "-s",
        admission,
        "-d",
        broker_ip,
        "-p",
        "tcp",
        "--dport",
        "5672",
        "-j",
        "DROP",
    ]

    def run(flag: str) -> None:
        done = subprocess.run(
            ["docker", "exec", node, "iptables", flag, *rule], capture_output=True, text=True
        )
        if done.returncode != 0:
            raise RuntimeError(f"iptables {flag} failed on {node}: {done.stderr.strip()}")

    run("-I")
    return lambda: run("-D")


DISPATCH_SELECTOR = "app.kubernetes.io/name=dispatch"
DISPATCH_DEPLOYMENT = "deployment/dispatch"
PAUSE_MAP = "dispatch-crash-window-pause"
PAUSE_DIR = "/etc/dsy/pause"
PAUSE_ROLLOUT_S = 300


def _dispatch_kubectl(*args: str) -> str:
    return kubectl(CONTEXT, f"--namespace={CONTROL}", *args)


def pause_held(step: str) -> bool:
    """Whether the dispatch pod has logged that its wrapper holds `step`. A replacement pod never
    logs it, since its resent call has no new rows in its first chunk."""
    logs = _dispatch_kubectl("logs", "-l", DISPATCH_SELECTOR, "--tail=-1")
    return dispatch_pause.line(step) in logs


def _dispatch_answers(patience_s: float = 60.0) -> None:
    """Waits until the host port of the dispatch API serves `/readyz`, which a finished rollout
    does not promise: the node port can still reach the pod that is gone."""
    end = time.monotonic() + patience_s
    while True:
        try:
            if api.request(f"{DISPATCH}/readyz", timeout_s=5.0)[0] == 200:
                return
        except OSError:
            pass
        if time.monotonic() > end:
            raise RuntimeError("the dispatch API does not answer /readyz after the rollout")
        time.sleep(1.0)


@contextlib.contextmanager
def dispatch_paused(cluster: KubeCluster, step: str) -> Iterator[None]:
    """Runs the dispatch pod under `dispatch_pause` holding `step` for the block, and puts the
    deployment back as it was, with its ConfigMap deleted, however the block ends. The deployment
    keeps one replica and the Recreate strategy, so one pod serves throughout and the rollout
    waits for it. Needs the cluster lock and a cluster `just up` started, as an injection does."""
    require_lock()
    require_started(cluster.cluster)
    found = json.loads(_dispatch_kubectl("get", DISPATCH_DEPLOYMENT, "-o", "json"))
    spec = found["spec"]["template"]["spec"]
    index = next(i for i, c in enumerate(spec["containers"]) if c["name"] == "dispatch")
    container = spec["containers"][index]
    base = f"/spec/template/spec/containers/{index}"
    restore = [
        {"op": "replace", "path": "/spec/template/spec/volumes", "value": spec["volumes"]},
        {"op": "replace", "path": f"{base}/env", "value": container["env"]},
        {"op": "replace", "path": f"{base}/volumeMounts", "value": container["volumeMounts"]},
        {
            "op": "replace" if "command" in container else "remove",
            "path": f"{base}/command",
            **({"value": container["command"]} if "command" in container else {}),
        },
    ]
    script = Path(dispatch_pause.__file__)
    _dispatch_kubectl("delete", "configmap", PAUSE_MAP, "--ignore-not-found")
    _dispatch_kubectl("create", "configmap", PAUSE_MAP, f"--from-file={script}")
    try:
        try:
            patch = {
                "spec": {
                    "template": {
                        "spec": {
                            "containers": [
                                {
                                    "name": "dispatch",
                                    "command": ["python", f"{PAUSE_DIR}/{script.name}"],
                                    "env": [{"name": dispatch_pause.STEP_ENV, "value": step}],
                                    "volumeMounts": [
                                        {"name": "pause", "mountPath": PAUSE_DIR, "readOnly": True}
                                    ],
                                }
                            ],
                            "volumes": [{"name": "pause", "configMap": {"name": PAUSE_MAP}}],
                        }
                    }
                }
            }
            _dispatch_kubectl("patch", DISPATCH_DEPLOYMENT, "-p", json.dumps(patch))
            _dispatch_kubectl(
                "rollout", "status", DISPATCH_DEPLOYMENT, f"--timeout={PAUSE_ROLLOUT_S}s"
            )
            _dispatch_answers()
            yield
        finally:
            _dispatch_kubectl(
                "patch", DISPATCH_DEPLOYMENT, "--type=json", "-p", json.dumps(restore)
            )
            _dispatch_kubectl(
                "rollout", "status", DISPATCH_DEPLOYMENT, f"--timeout={PAUSE_ROLLOUT_S}s"
            )
            _dispatch_answers()
    finally:
        _dispatch_kubectl("delete", "configmap", PAUSE_MAP, "--ignore-not-found")


LIVE_JOBS = "dsy_admission_live_jobs"
GLOBAL_CAP = 'dsy_admission_cap_jobs{scope="global"}'


@dataclass
class Crashes:
    """The call a crash window kills and the reads that say where it stood, on the e2e tenant over
    one open connection to the database, so a read is quick enough to catch a short window."""

    world: Intake
    conn: object
    prometheus: str
    ids: list[str] | None = None
    key: str = ""
    call: Call | None = None
    since: float = 0.0
    lines: list[bytes] | None = None

    def send(self, count: int) -> list[str]:
        """Starts a batch call of `count` jobs without waiting for it, and returns the ids the call
        gives its jobs, which its key fixes before any of them is accepted."""
        key = self.key = batch_key()
        self.since = time.time()
        self.ids = [job_id_of(TENANT, f"{key}/{n}") for n in range(count)]
        self.lines = api.batch(key, self.world.document, count)
        self.call = Call(self.world.client.url(DISPATCH, "batches"), self.lines, 600.0)
        return self.ids

    def resend(self, patience_s: float = 300.0) -> None:
        """The whole call again, as a client does once its call broke, and again while the pod that
        takes it is not yet answering or the call ends before every job is published."""
        end = time.monotonic() + patience_s
        while True:
            call = Call(self.world.client.url(DISPATCH, "batches"), self.lines, 600.0)
            call.join()
            if self.published() == len(self.ids) or time.monotonic() > end:
                return
            time.sleep(2.0)

    def _count(self, sql: str) -> int:
        return self.conn.execute(sql, (self.ids,)).fetchone()[0]

    def rows(self) -> int:
        return self._count("SELECT count(*) FROM accepted_job WHERE job_id = ANY(%s::uuid[])")

    def published(self) -> int:
        return self._count(
            "SELECT count(*) FROM accepted_job WHERE job_id = ANY(%s::uuid[])"
            " AND published_at IS NOT NULL"
        )

    def links(self) -> int:
        return self._count("SELECT count(*) FROM artifact_use WHERE job_id = ANY(%s::uuid[])")

    def manifests(self) -> int:
        """The manifests indexed since the call began, of which the call's own is the only one a
        template of a name no earlier run used can add."""
        return self.conn.execute(
            "SELECT count(*) FROM artifact WHERE kind = 'manifest'"
            " AND created_at >= to_timestamp(%s)",
            (self.since,),
        ).fetchone()[0]

    def admitted_unstarted(self) -> int:
        """The latest claimed jobs of the call whose workflow does not exist. Only the three rows
        claimed last are asked of Temporal, since the one a claim has just moved is among them and
        a read of every claimed job is slower than the window it looks for."""
        claimed = [
            row[0]
            for row in self.conn.execute(
                "SELECT job_id::text FROM accepted_job WHERE job_id = ANY(%s::uuid[])"
                " AND status = 'admitted' ORDER BY updated_at DESC LIMIT 3",
                (self.ids,),
            ).fetchall()
        ]
        return len(claimed) - self.world.started(claimed) if claimed else 0

    def granted_unapplied(self) -> int:
        """The jobs of the call with a cancel recorded and not yet delivered to the workflow."""
        return self._count(
            "SELECT count(*) FROM accepted_job WHERE job_id = ANY(%s::uuid[])"
            " AND requested_action = 'cancel' AND control_delivered_at IS NULL"
        )

    def delivered(self) -> int:
        return self._count(
            "SELECT count(*) FROM accepted_job WHERE job_id = ANY(%s::uuid[])"
            " AND control_delivered_at IS NOT NULL"
        )

    def running(self) -> int:
        return self._count(
            "SELECT count(*) FROM accepted_job WHERE job_id = ANY(%s::uuid[])"
            " AND status = 'running'"
        )

    def live(self) -> float:
        return sum(float(i["value"][1]) for i in observability.prom(self.prometheus, LIVE_JOBS))

    def cap(self) -> float:
        return sum(float(i["value"][1]) for i in observability.prom(self.prometheus, GLOBAL_CAP))


@contextlib.contextmanager
def crashes(client: api.Api, scenario_id: str, simulate: dict | None = None) -> Iterator[Crashes]:
    """A fresh template for the scenario, so its manifest is new to the cluster, with the reads of
    `Crashes` open for the block."""
    variant = f"n3-{scenario_id.removeprefix('crash_window_')}-{uuid.uuid4().hex[:8]}"
    with (
        intake(client, variant, simulate) as world,
        postgres.connect(world.appdb) as conn,
        forwarded(OBS, "svc/prometheus", 9090) as prometheus,
    ):
        yield Crashes(world, conn, f"http://{prometheus}")


SIMULATE = "app.kubernetes.io/name=simulate-worker"
RUN_TASK = "run_task"
# A task that holds its worker for longer than any scenario of the lane waits.
HOLD = {"workload": "fault", "seed": 1, "args": {"mode": "slow_start", "seconds": 900}}


@dataclass
class Stops:
    """The jobs of one cancel or terminate scenario under one batch key, and the reads that say
    which of their tasks a worker is running and when a worker ended one."""

    world: Intake
    conn: object
    prometheus: str
    key: str
    sent: int = 0
    loop: asyncio.AbstractEventLoop | None = None
    temporal: object | None = None

    def submit(self, count: int) -> list[str]:
        """Accepts `count` more jobs under the batch key, indexed after the ones already sent."""
        first, self.sent = self.sent, self.sent + count
        header = {"batch_key": self.key, "template": self.world.document}
        entries = ({"index": n, "seed": n, "parameters": {}} for n in range(first, first + count))
        lines = [json.dumps(line).encode() + b"\n" for line in (header, *entries)]
        answers = api.stream(self.world.client.url(DISPATCH, "batches"), lines, CALL_S)
        refused = [a for a in answers if a.get("outcome") not in ("accepted", None)]
        if refused or len([a for a in answers if a.get("outcome") == "accepted"]) != count:
            raise RuntimeError(f"the batch of {count} jobs was not accepted: {answers}")
        return [job_id_of(TENANT, f"{self.key}/{n}") for n in range(first, first + count)]

    def running(self, ids: list[str]) -> list[str]:
        """The jobs of `ids` with a task activity that a simulate worker started and has not
        ended, read from Temporal's pending activities by workflow id."""

        async def read() -> list[str]:
            found = []
            for job_id in ids:
                try:
                    described = await temporal.describe(self.temporal, job_id)
                except RPCError:
                    continue
                for pending in described.raw_description.pending_activities:
                    started = pending.state == PendingActivityState.PENDING_ACTIVITY_STATE_STARTED
                    pod = pending.last_worker_identity.partition("@")[2]
                    if started and pod.startswith("simulate-worker"):
                        found.append(job_id)
                        break
            return found

        return self.loop.run_until_complete(read())

    def request(self, action: str, batch: bool) -> Callable[[list[str]], list[dict]]:
        """The control call of the scenario: the batch key for a batch, and one job at a time."""
        client = self.world.client
        body = json.dumps({"reason": "failures"}).encode()

        def send(ids: list[str]) -> list[dict]:
            if batch:
                url = client.url(CONTROL_API, f"batches/{self.key}/{action}")
                return api.stream(url, [body], CALL_S)
            answers = []
            for job_id in ids:
                url = client.url(CONTROL_API, f"jobs/{job_id}/{action}")
                code, answer = api.request(url, "POST", body, CALL_S)
                if code != 200:
                    raise RuntimeError(f"the {action} of {job_id} answered {code}: {answer}")
                answers.append(answer)
            return answers

        return send

    def status(self, job_id: str) -> str:
        # A busy cluster resets a connection now and then: the read is taken again.
        for attempt in range(3):
            try:
                return self.world.status(job_id)
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(1.0)
        raise AssertionError("unreachable")

    def events(self, job_id: str) -> list:
        return postgres.events(self.conn, job_id)

    def stopped(self, ids: list[str]) -> dict[str, float]:
        """When a simulate worker logged that it ended the job's task as cancelled, in Unix
        seconds, for each job that has such a line."""
        cluster = KubeCluster()
        found: dict[str, float] = {}
        for pod in cluster.pods(SIMULATE):
            text = kubectl(CONTEXT, f"--namespace={pod.namespace}", "logs", pod.name, "--since=30m")
            for line in text.splitlines():
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("job_id") in ids and entry.get("exit_class") == "cancelled":
                    stamp = datetime.fromisoformat(entry["ts"].replace("Z", "+00:00"))
                    found[entry["job_id"]] = stamp.timestamp()
        return found

    def live(self) -> float:
        return sum(float(i["value"][1]) for i in observability.prom(self.prometheus, LIVE_JOBS))

    def cap(self) -> float:
        return sum(float(i["value"][1]) for i in observability.prom(self.prometheus, GLOBAL_CAP))


def admission_held() -> contextlib.AbstractContextManager:
    """Admission at no replica for a block, as the N5 scenario of the end-to-end suite holds it."""

    def run(*args: str) -> str:
        return kubectl(CONTEXT, f"--namespace={CONTROL}", *args)

    return intake_logic.admission_held(run, lambda: pods(CONTROL, ADMISSION_SELECTOR))


@contextlib.contextmanager
def stops(client: api.Api, scenario_id: str) -> Iterator[Stops]:
    """A fresh template for the scenario whose simulate task holds its worker, and the reads of
    `Stops` open for the block."""
    variant = f"n4-{scenario_id}-{uuid.uuid4().hex[:8]}"
    loop = asyncio.new_event_loop()
    try:
        with (
            intake(client, variant, HOLD) as world,
            postgres.connect(world.appdb) as conn,
            forwarded(OBS, "svc/prometheus", 9090) as prometheus,
        ):
            connected = loop.run_until_complete(temporal.connect(world.temporal_at))
            yield Stops(world, conn, f"http://{prometheus}", batch_key(), 0, loop, connected)
    finally:
        loop.close()
