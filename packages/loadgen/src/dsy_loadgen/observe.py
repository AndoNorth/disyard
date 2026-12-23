"""What the tool reads from the API after it acts, written to the ledger as `observation` lines."""

import base64
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Any

from .ledger import LedgerWriter
from .models import NoteLine, ObservationLine, Observers
from .ports import Clock
from .reconcile import Reads, SystemClock


def observe_batch(
    reads: Reads, writer: LedgerWriter, run_id: str, ts: datetime, tenant: str, batch_key: str
) -> ObservationLine | None:
    """Reads the counts per status of a batch and appends them. None when the batch is unknown."""
    batch = reads.batch(tenant, batch_key)
    if batch is None:
        return None
    line = ObservationLine(
        kind="observation", ts=ts, run_id=run_id, name="batch", tenant=tenant,
        batch_key=batch_key, value=batch["counts"],
    )  # fmt: skip
    writer.append(line)
    return line


# The optional observers. Each one that is missing or fails prints one warning line and writes a
# `note`, and the run goes on; nothing here can end a run.

GRAFANA = "http://127.0.0.1:13000"
KUBE_CONTEXT = "kind-dsy"
OBS_NAMESPACE = "dsy-obs"
UNPUBLISHED = "dsy_dispatch_unpublished_jobs"
LIVE = "dsy_admission_live_jobs"
OPEN = "dsy_admission_open_jobs"
FORWARD_TIMEOUT_S = 10.0
GRAFANA_TIMEOUT_S = 5.0
# Under the 30 s scrape interval, so the time read is accurate to the scrape and not to the poll.
POLL_S = 5.0

Connect = Callable[[], AbstractContextManager[str]]


class Unavailable(Exception):
    """An observer's backend cannot be reached or answered with an error."""


def _kube_forward() -> AbstractContextManager[str]:
    from contextlib import contextmanager

    from dsy_clusterkit import Forward

    @contextmanager
    def forwarded() -> Iterator[str]:
        # `before_run` opens it on the thread that runs the whole run, so it may die with it.
        forward = Forward(
            KUBE_CONTEXT, OBS_NAMESPACE, "svc/prometheus", 9090, dies_with_opener=True
        )
        try:
            forward.open(timeout_s=FORWARD_TIMEOUT_S)
        except (OSError, TimeoutError) as error:
            raise Unavailable(f"no forward to prometheus: {error}") from error
        try:
            yield f"http://127.0.0.1:{forward.port}"
        finally:
            forward.close()

    return forwarded()


class PrometheusSource:
    """Reads the platform gauges through `dsy_obs.query.prom` on a loopback forward, opened by
    `open` and held until `close`."""

    def __init__(self, connect: Connect = _kube_forward):
        self._connect = connect
        self._open: AbstractContextManager[str] | None = None
        self.address = ""

    def open(self) -> None:
        context = self._connect()
        self.address = context.__enter__()
        self._open = context

    def close(self) -> None:
        context, self._open = self._open, None
        if context is not None:
            context.__exit__(None, None, None)

    def _value(self, expr: str) -> tuple[float, float] | None:
        from dsy_obs.query import QueryError, prom

        try:
            result = prom(self.address, expr)
        except QueryError as error:
            raise Unavailable(str(error)) from error
        if not result:
            return None
        stamp, value = result[0]["value"]
        return float(stamp), float(value)

    def gauge(self, name: str) -> float | None:
        """The sum of the gauge over its series, None while it has no series."""
        read = self._value(f"sum({name})")
        return None if read is None else read[1]

    def unpublished(self) -> tuple[float, float] | None:
        """The summed gauge and the timestamp of its oldest sample, from the scrape and not from
        the time of the query."""
        value = self.gauge(UNPUBLISHED)
        stamp = self._value(f"min(timestamp({UNPUBLISHED}))")
        return None if value is None or stamp is None else (value, stamp[1])


class Annotator:
    """Writes Grafana annotations with the credential of the state directory."""

    def __init__(self, base: str = GRAFANA):
        self.base = base

    def annotate(self, text: str, tags: list[str], at: float) -> None:
        from dsy_clusterkit import state_dir

        try:
            credential = (state_dir() / "grafana.credential").read_text().strip()
        except OSError as error:
            raise Unavailable(f"no grafana credential: {error}") from error
        login = base64.b64encode(f"admin:{credential}".encode()).decode()
        call = urllib.request.Request(
            f"{self.base}/api/annotations",
            data=json.dumps({"time": int(at * 1000), "tags": tags, "text": text}).encode(),
            headers={"Authorization": f"Basic {login}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(call, timeout=GRAFANA_TIMEOUT_S):
                pass
        except (urllib.error.URLError, OSError) as error:
            raise Unavailable(f"grafana {self.base}: {error}") from error


class RunObserver:
    """The `Observer` of a run: annotations at the start, the end and each control action, the
    admission gauges before and after, and the wait for the reconciler to publish.

    `run` carries `run_id`, `points` and, for `after_run`, `last_entry_at` in epoch seconds; a
    `control` is the dump of its `control` line. An annotation holds the run id and the points
    and never a job id.
    """

    def __init__(
        self,
        observers: Observers,
        writer: LedgerWriter,
        *,
        prometheus: PrometheusSource | None = None,
        annotator: Annotator | None = None,
        clock: Clock | None = None,
        warn: Callable[[str], None] = lambda text: print(text, file=sys.stderr),
    ):
        self.config = observers
        self.writer = writer
        self.prometheus = prometheus or PrometheusSource()
        self.annotator = annotator or Annotator()
        self.clock = clock or SystemClock()
        self._warn = warn
        self._prometheus_up = False
        self._grafana_up = observers.grafana.mode == "auto"
        self._points = ""
        self._run_id = ""

    def _note(self, text: str, warning: bool = True) -> None:
        if warning:
            self._warn(f"warning: {text}")
        self.writer.append(
            NoteLine(
                kind="note",
                ts=datetime.fromtimestamp(self.clock.now(), UTC),
                run_id=self._run_id,
                text=text,
            )  # fmt: skip
        )

    def _observation(self, name: str, value) -> None:
        self.writer.append(
            ObservationLine(
                kind="observation",
                ts=datetime.fromtimestamp(self.clock.now(), UTC),
                run_id=self._run_id,
                name=name,
                value=value,
            )  # fmt: skip
        )

    def _annotate(self, what: str, tag: str) -> None:
        if not self._grafana_up:
            return
        text = f"load {self._run_id} {self._points} {what}".replace("  ", " ")
        try:
            self.annotator.annotate(text, ["load", tag], self.clock.now())
        except Unavailable as error:
            self._grafana_up = False
            self._note(f"grafana: {error}; no annotations for this run")

    def _caps(self) -> None:
        try:
            self._observation(
                "caps",
                {
                    "live_jobs": self.prometheus.gauge(LIVE),
                    "open_jobs": self.prometheus.gauge(OPEN),
                },
            )
        except Unavailable as error:
            self._prometheus_up = False
            self._note(f"prometheus: {error}; no gauge reads for this run")

    def attach(self, run: Mapping[str, Any]) -> None:
        """Names the run that later annotations and notes belong to."""
        self._run_id = run["run_id"]
        self._points = ",".join(run.get("points", ()))

    def before_run(self, run: Mapping[str, Any]) -> None:
        self.attach(run)
        if self.config.prometheus.mode == "auto":
            try:
                self.prometheus.open()
                self._prometheus_up = True
            except Unavailable as error:
                wait = self.config.prometheus.wait_published
                skipped = "; wait_published skipped" if wait else ""
                self._note(f"prometheus: {error}{skipped}")
        if self._prometheus_up:
            self._caps()
        self._annotate("start", "start")

    def on_control(self, control: Mapping[str, Any]) -> None:
        self._annotate(f"control {control['action']}", "control")

    def after_run(self, run: Mapping[str, Any]) -> None:
        if self._prometheus_up:
            self._caps()
        if self._prometheus_up and self.config.prometheus.wait_published:
            self._wait_published(run.get("last_entry_at", self.clock.now()))
        self._annotate("end", "end")

    def close(self) -> None:
        self.prometheus.close()

    def _wait_published(self, last_entry_at: float) -> None:
        deadline = self.clock.now() + self.config.prometheus.wait_timeout_s
        try:
            while True:
                read = self.prometheus.unpublished()
                if read is not None and read[1] > last_entry_at:
                    self._observation("unpublished", read[0])
                    if read[0] == 0:
                        seconds = read[1] - last_entry_at
                        done = f"unpublished jobs reached 0 {seconds:.0f} s after the last answer"
                        self._note(done, warning=False)
                        print(done, file=sys.stderr)
                        return
                if self.clock.now() >= deadline:
                    break
                self.clock.sleep(POLL_S)
        except Unavailable as error:
            self._prometheus_up = False
            self._note(f"prometheus: {error}; wait_published ended")
            return
        timeout = self.config.prometheus.wait_timeout_s
        self._note(f"prometheus: {UNPUBLISHED} not 0 within wait_timeout_s {timeout:g}; run ends")
