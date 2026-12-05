"""Waits on the state of a job, each with the deadline its caller derives from a bound."""

import time
import uuid
from collections.abc import Callable, Sequence

from dsy_workflow.harness.cluster import TERMINAL

from ...clients import api
from ...e2e import wait
from ...fixtures import bundles
from .events import failed_attempts, started_attempts


def fresh_source(client: api.Api, prefix: str) -> tuple[dict, str]:
    """A source bundle no cache has seen, uploaded: its reference, and the variant name."""
    name = f"{prefix}-{uuid.uuid4().hex[:8]}"
    return client.upload_source(bundles.variant(name)), name


def until_started(
    events: Callable[[str], Sequence], job_id: str, task: str, timeout_s: float
) -> float:
    """Blocks until an attempt of the task has started, and returns the wall time it was seen."""
    wait(
        lambda: started_attempts(events(job_id), task) > 0,
        timeout_s,
        f"{task} of {job_id} to start",
    )
    return time.time()


def until_terminal(client: api.Api, job_id: str, timeout_s: float) -> dict:
    """The status of the job once terminal. A status call that fails is read as no answer yet,
    because the API is down while the store is, and the last failure is named on a timeout."""
    last: list[str] = ["no read"]

    def ended() -> dict | None:
        try:
            status = client.status(job_id)
        except Exception as error:
            last[0] = f"{type(error).__name__}: {error}"
            return None
        last[0] = status["status"]
        return status if status["status"] in TERMINAL else None

    try:
        return wait(ended, timeout_s, f"job {job_id} to end")
    except TimeoutError:
        raise TimeoutError(
            f"job {job_id} did not end in {timeout_s:.0f} s, last {last[0]}"
        ) from None


def until_failed_attempts(
    events: Callable[[str], Sequence], job_id: str, count: int, since: float, timeout_s: float
) -> None:
    """Blocks until `count` attempts of the job have failed since the wall time `since`."""
    wait(
        lambda: (
            sum(1 for a in failed_attempts(events(job_id)) if a.at.timestamp() >= since) >= count
        ),
        timeout_s,
        f"{count} failed attempts of {job_id}",
    )


def until_result(client: api.Api, job_id: str, task: str, timeout_s: float) -> dict:
    """The reference of the task's result once the status lists it, while the job still runs."""

    def listed() -> dict | None:
        found = [
            r for r in client.status(job_id).get("results", []) if r["producer"]["task"] == task
        ]
        return found[-1] if found else None

    return wait(listed, timeout_s, f"the result of {task} in the status of {job_id}")
