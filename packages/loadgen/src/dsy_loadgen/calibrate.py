"""The client's own ceiling: calls of a fixed size at rising rates, one step of `STEP_S` for each
rate, until the achieved rate stops rising, then a plateau of `PLATEAU_STEPS` steps at the best
rate. The ceiling is the mean of that plateau, so it is never above what the run measured last."""

import math
import os
import time
from collections.abc import Callable
from pathlib import Path

from .arrival import PlannedCall
from .client import ClientError, Submitter
from .models import CALLS_IN_FLIGHT_MAX, Calibrate, Ceiling, Host, Sample, Scenario
from .runner import run_open_loop

STEP_S = 1.0
PLATEAU_STEPS = 10
GROWTH = 1.5
RISE = 1.05
TOP_PER_S = 5_000_000.0
MICROS = 1_000_000
BASE = {
    "schema": "urn:dsy:schema:load:1.0",
    "name": "calibrate",
    "seed": 0,
    "shapes": [{"name": "calibrate"}],
    "arrival": {"kind": "burst"},
    "jobs": 1,
}

Step = Callable[[float], Sample]


def ramp(step: Step, start: float, top: float = TOP_PER_S) -> list[Sample]:
    """The samples of a run: each offered rate is `GROWTH` times the one before until a step
    achieves no more than `RISE` times the best before it, or reaches `top`, then `PLATEAU_STEPS`
    steps at the best achieved rate."""
    series: list[Sample] = []
    best, offered = 0.0, start
    while True:
        sample = step(offered)
        series.append(sample)
        climbing = sample.entries_per_s > best * RISE
        best = max(best, sample.entries_per_s)
        if not climbing or offered >= top:
            break
        offered = min(offered * GROWTH, top)
    hold = max(best, start)
    series.extend(step(hold) for _ in range(PLATEAU_STEPS))
    return series


def ceiling(series: list[Sample], depth_read_s: float | None = None) -> Ceiling:
    """The mean entries and calls per second of the last `PLATEAU_STEPS` samples."""
    plateau = series[-PLATEAU_STEPS:]
    return Ceiling(
        entries_per_s=sum(s.entries_per_s for s in plateau) / len(plateau),
        calls_per_s=sum(s.calls_per_s for s in plateau) / len(plateau),
        samples=len(series),
        series=series,
        depth_read_s=depth_read_s,
    )


def host() -> Host:
    model = "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                model = line.partition(":")[2].strip()
                break
    except OSError:
        pass
    return Host(cpu_model=model, cpu_count=os.cpu_count() or 1)


def scenario(tenant: str) -> Scenario:
    return Scenario.model_validate({**BASE, "tenants": [{"name": tenant, "shape": "calibrate"}]})


class Stepper:
    """Offers one step of calls through the submitter, with call numbers and job numbers that
    never repeat, and reports what the client achieved."""

    def __init__(
        self,
        submitter: Submitter,
        tenant: str,
        entries_per_call: int,
    ):
        self.submitter, self.tenant, self.entries_per_call = submitter, tenant, entries_per_call
        self._call = self._job = 0

    def __call__(self, offered: float) -> Sample:
        wanted = max(1, round(offered * STEP_S))
        count = math.ceil(wanted / self.entries_per_call)
        size = math.ceil(wanted / count)
        calls = [
            PlannedCall(
                self._call + i, self.tenant, self.tenant, round(i * STEP_S * MICROS / count),
                size, self._job + i * size, 0,
            )
            for i in range(count)
        ]  # fmt: skip
        self._call += count
        self._job += count * size
        before = len(self.submitter.unresolved)
        started = time.monotonic()
        run_open_loop(calls, self.submitter.send, calls_in_flight=CALLS_IN_FLIGHT_MAX)
        seconds = max(time.monotonic() - started, STEP_S)
        if len(self.submitter.unresolved) > before:
            raise ClientError("a call of the calibration ended with no answer")
        return Sample(
            offered_per_s=count * size / STEP_S,
            entries_per_s=count * size / seconds,
            calls_per_s=count / seconds,
        )


def measure(submitter: Submitter, tenant: str, entries_per_call: int, start: float) -> Ceiling:
    submitter.upload(tenant, 0)
    return ceiling(ramp(Stepper(submitter, tenant, entries_per_call), start))


def result(run_id: str, null: Ceiling, api: Ceiling | None) -> Calibrate:
    return Calibrate(run_id=run_id, host=host(), null=null, api=api)
