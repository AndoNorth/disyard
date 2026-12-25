"""The cluster side of E.2: the reads and injections that `control` takes as arguments, bound to the
running cluster dsy."""

import asyncio
import contextlib
import json
import time
import urllib.error
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

from dsy_clusterkit import INFRA, kubectl

from ...clients import Failed, api, postgres, temporal
from ...e2e import CONTEXT, DISPATCH, TENANT, batch_key
from ...smoke import forwarded
from ..intake import wiring
from ..intake.crash import Call
from . import outage
from .live import READY_PORTS, EngineCluster, _ready

TEMPORAL = outage.ENGINES["temporal"]
# A task that ends by itself well inside the outage scenario's waits.
SHORT = {"workload": "fault", "seed": 1, "args": {"mode": "slow_start", "seconds": 45}}


@dataclass
class Sent:
    """A submit call that is under way: the answers read so far, and whether it still runs."""

    call: Call

    @property
    def answers(self) -> list[dict]:
        return self.call.answers

    def join(self, timeout_s: float | None = None) -> None:
        self.call.join(timeout_s)

    def is_running(self) -> bool:
        return self.call._thread.is_alive()


class Engine:
    """Temporal's frontend, taken down and brought back."""

    def __init__(self) -> None:
        self.cluster = EngineCluster()

    def take_down(self) -> None:
        self.cluster.scale_workload(TEMPORAL, 0)

    def bring_back(self) -> None:
        self.cluster.scale_workload(TEMPORAL, 1)

    def _replicas(self) -> dict:
        out = kubectl(
            CONTEXT,
            f"--namespace={TEMPORAL.namespace}",
            "get",
            f"{TEMPORAL.kind}/{TEMPORAL.workload}",
            "-o",
            "json",
        )
        return json.loads(out)["status"]

    def unreachable(self) -> bool:
        return self._replicas().get("replicas", 0) == 0

    def ready(self) -> bool:
        pods = self._replicas().get("readyReplicas", 0)
        return pods >= 1 and all(_ready(base) for base in READY_PORTS)


class Outage:
    """The reads of `control_in_outage` over the jobs of one batch."""

    def __init__(self, stops: wiring.Stops, short: wiring.Stops):
        self.stops, self.short = stops, short
        self.ids: list[str] = []

    def submit(self, count: int) -> list[str]:
        """The first job holds its worker, so a task is still running when the requests come. The
        others run a task that ends by itself, since a pause only stops a job once its running
        tasks have ended."""
        self.ids += self.stops.submit(1) + self.short.submit(count - 1)
        return self.ids

    def running(self, ids: list[str]) -> list[str]:
        return self.stops.running(ids)

    def request(self, action: str, ids: list[str]) -> list[dict]:
        return self.stops.request(action, False)(ids)

    def status(self, job_id: str) -> str:
        try:
            return self.stops.status(job_id)
        except (Failed, urllib.error.URLError, json.JSONDecodeError) as error:
            raise OSError(str(error)) from error

    def undelivered(self, ids: list[str]) -> int:
        row = self.stops.conn.execute(
            "SELECT count(*) FROM accepted_job WHERE job_id = ANY(%s::uuid[]) "
            "AND requested_action IS NOT NULL AND control_delivered_at IS NULL "
            "AND status IN ('admitted', 'running', 'paused', 'resume-pending')",
            (ids,),
        ).fetchone()
        return row[0]

    def accepted(self) -> int:
        row = self.stops.conn.execute(
            "SELECT count(*) FROM accepted_job WHERE tenant = %s", (TENANT,)
        ).fetchone()
        return row[0]

    def events(self, job_id: str) -> Sequence:
        return self.stops.events(job_id)

    def workflows(self, ids: list[str]) -> Counter:
        """Read through a forward of its own, since the stops' one dies with the pod it reached."""

        async def count() -> Counter:
            with forwarded(INFRA, "svc/temporal-frontend", 7233) as address:
                return await temporal.executions(await temporal.connect(address), ids)

        return asyncio.run(count())

    def stopped(self, ids: list[str]) -> dict[str, float]:
        return self.stops.stopped(ids)

    def live(self) -> float:
        return self.stops.live()

    def cap(self) -> float:
        return self.stops.cap()

    def cancel_remaining(self, ready: Callable[[], bool], restore_s: float) -> None:
        """Cancels the jobs of the scenario once Temporal answers, so a paused job does not stay
        open on the cluster."""
        end = time.monotonic() + restore_s
        while not ready():
            if time.monotonic() > end:
                return
            time.sleep(2.0)
        for job_id in self.ids:
            with contextlib.suppress(RuntimeError, OSError):
                self.stops.request("cancel", False)([job_id])


@contextlib.contextmanager
def _stops(client: api.Api, variant: str, simulate: dict) -> Iterator[wiring.Stops]:
    loop = asyncio.new_event_loop()
    try:
        with (
            wiring.intake(client, f"e2-{variant}-{uuid.uuid4().hex[:8]}", simulate) as world,
            postgres.connect(world.appdb) as conn,
            forwarded(wiring.OBS, "svc/prometheus", 9090) as prometheus,
        ):
            connected = loop.run_until_complete(temporal.connect(world.temporal_at))
            yield wiring.Stops(world, conn, f"http://{prometheus}", batch_key(), 0, loop, connected)
    finally:
        loop.close()


@contextlib.contextmanager
def outage(client: api.Api) -> Iterator[Outage]:
    with (
        _stops(client, "hold", wiring.HOLD) as held,
        _stops(client, "short", SHORT) as short,
    ):
        yield Outage(held, short)


class Killed:
    """The 100,000-job call, and the reads of the rows it accepted."""

    def __init__(self, seen: wiring.Crashes):
        self.seen = seen
        self.prefix = ""

    def send(self, entries: int) -> Sent:
        self.seen.send(entries)
        self.prefix = f"{self.seen.key}/%"
        return Sent(self.seen.call)

    def rows(self) -> tuple[int, int]:
        """The accepted rows of the call, and how many distinct keys they hold."""
        return tuple(
            self.seen.conn.execute(
                "SELECT count(*), count(DISTINCT submission_key) FROM accepted_job "
                "WHERE tenant = %s AND submission_key LIKE %s",
                (TENANT, self.prefix),
            ).fetchone()
        )

    def published(self) -> int:
        return self.seen.conn.execute(
            "SELECT count(*) FROM accepted_job WHERE tenant = %s AND submission_key LIKE %s "
            "AND published_at IS NOT NULL",
            (TENANT, self.prefix),
        ).fetchone()[0]

    def resend(self, patience_s: float) -> list[dict]:
        """The whole call again, as a client does once its call broke, and again until one call
        answers every entry. Right after the replacement pod is ready, the host port can still drop
        a call before its status line, which ends it with no answer and no error."""
        entries = set(range(len(self.seen.ids)))
        end = time.monotonic() + patience_s
        while True:
            again = Call(self.seen.world.client.url(DISPATCH, "batches"), self.seen.lines, 600.0)
            again.join()
            answered = {a["index"] for a in again.answers if a.get("index") is not None}
            if answered == entries or time.monotonic() > end:
                return again.answers
            time.sleep(2.0)


@contextlib.contextmanager
def killed(client: api.Api) -> Iterator[Killed]:
    with wiring.crashes(client, "api_killed_100k") as seen:
        yield Killed(seen)


__all__ = ["Engine", "Killed", "Outage", "Sent", "killed", "outage"]
