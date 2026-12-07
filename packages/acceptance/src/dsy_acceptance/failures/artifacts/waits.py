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


def submit_batch(client: api.Api, document: dict, count: int, batch_key: str) -> list[str]:
    """The ids of the jobs of one batch of `count` jobs of a template, all submitted together."""
    lines = api.batch(batch_key, document, count)
    answers = api.stream(client.url(client.dispatch, "batches"), lines, 300)
    accepted = [a["job_id"] for a in answers if a.get("outcome") == "accepted"]
    if len(accepted) != count:
        raise api.Failed(f"{len(accepted)} of {count} jobs were accepted: {answers[:3]}")
    return accepted


def until_all_terminal(client: api.Api, job_ids: Sequence[str], timeout_s: float) -> dict[str, str]:
    """The status of every job once all are terminal, by job id."""
    states: dict[str, str] = {}

    def ended() -> dict[str, str] | None:
        for job_id in job_ids:
            if states.get(job_id) not in TERMINAL:
                states[job_id] = client.status(job_id)["status"]
        return states if all(s in TERMINAL for s in states.values()) else None

    return wait(ended, timeout_s, f"{len(job_ids)} jobs to end")


def until_gone(listing: Callable[[], Sequence], timeout_s: float, what: str) -> None:
    """Blocks until the listing is empty."""
    wait(lambda: not listing(), timeout_s, f"{what} to be gone")


def until_task_state(client: api.Api, job_id: str, task: str, state: str, timeout_s: float) -> None:
    """Blocks until the workflow reports the task in `state`. The status reads the workflow, which
    leads the event rows by seconds, so an injection that must land inside a short attempt waits
    on this and not on an event."""

    def reached() -> bool:
        detail = client.status(job_id).get("detail") or {}
        return any(t["id"] == task and t["state"] == state for t in detail.get("tasks", []))

    wait(reached, timeout_s, f"{task} of {job_id} to be {state}", every_s=0.25)
