"""The logic of N.1: the broker restart and the admission kill between workflow start and ack.

Every function takes the reads and the injections it makes as arguments, so the verdicts run
against fakes in the unit tests, and the test module wires them to the cluster.
"""

import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from dsy_faults.record import Outcome

from .harness import Run

TERMINAL = ("succeeded", "failed", "cancelled")


class Unreached(Exception):
    """The injection could not be made in the state the catalogue names."""


@dataclass(frozen=True)
class Verdict:
    outcome: Outcome
    invariants: dict[str, bool]
    recovered_s: float | None


def poll(check: Callable[[], object], timeout_s: float, what: str, every_s: float = 1.0):
    """The first truthy value of `check`; raises TimeoutError that names `what`."""
    end = time.monotonic() + timeout_s
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > end:
            raise TimeoutError(f"no {what} within {timeout_s:.0f} s")
        time.sleep(every_s)


def settle(
    ids: list[str],
    status: Callable[[str], str],
    workflows: Callable[[list[str]], Counter],
    ended_s: float,
) -> tuple[dict[str, bool], list[str]]:
    """Waits for every job to end, then the two invariants every N.1 scenario answers: none of the
    jobs is lost (all of them ended `succeeded`) and none is doubled (one id each, one workflow
    each). Returns them with the sentences that say what was read."""
    final = {}
    for job_id in ids:
        final[job_id] = poll(
            lambda j=job_id: status(j) if status(j) in TERMINAL else None,
            ended_s,
            f"end of job {job_id}",
        )
    found = workflows(ids)
    lost = [j for j, s in final.items() if s != "succeeded"]
    doubled = [j for j in ids if found[j] != 1] + [j for j, n in Counter(ids).items() if n > 1]
    sentences = [
        f"{len(ids)} jobs, {len(ids) - len(lost)} ended succeeded",
        f"workflows per job: {sorted(set(found[j] for j in ids))}",
    ]
    return {"no_job_lost": not lost, "no_job_doubled": not doubled}, sentences


def broker_restart(
    run: Run,
    *,
    submit: Callable[[int], list[str]],
    in_flight: Callable[[list[str]], bool],
    delete_broker: Callable[[], None],
    broker_ready: Callable[[], bool],
    published: Callable[[list[str]], dict[str, bool]],
    status: Callable[[str], str],
    workflows: Callable[[list[str]], Counter],
    bound_s: float,
    ended_s: float,
    jobs: int = 4,
) -> Verdict:
    """Jobs run, the broker pod is force deleted, and more jobs are submitted into the outage.
    The scenario answers the republished count: the rows that held no receipt after the
    submit and held one after the broker came back, with no job lost or doubled."""
    first = submit(jobs)
    poll(lambda: in_flight(first), bound_s, "a job of the first batch in flight")
    run.observe(f"{len(first)} jobs were in flight when the broker pod was deleted")
    run.disrupt()
    delete_broker()
    second = submit(jobs)
    ids = first + second
    held = [j for j, done in published(second).items() if not done]
    run.observe(f"{len(held)} of {len(second)} jobs submitted into the outage held no receipt")
    try:
        poll(broker_ready, bound_s, "the broker pod ready")
        poll(lambda: all(published(ids).values()), bound_s, "every row published")
    except TimeoutError as error:
        run.observe(str(error))
        return Verdict("fail", {"no_job_lost": False, "no_job_doubled": True}, None)
    recovered = time.time()
    republished = [j for j in held if published([j])[j]]
    run.observe(f"the reconciler republished {len(republished)} rows")
    invariants, said = settle(ids, status, workflows, ended_s)
    for sentence in said:
        run.observe(sentence)
    if not held:
        run.observe("no publish was unconfirmed, so the republish path was not exercised")
        return Verdict("not_reachable", invariants, recovered)
    return Verdict("pass", invariants, recovered)


def intake_redelivery(
    run: Run,
    *,
    hold: Callable[[], None],
    submit: Callable[[int], list[str]],
    release: Callable[[], None],
    started: Callable[[list[str]], int],
    drop_acks: Callable[[], Callable[[], None]],
    delete_admission: Callable[[], None],
    admission_ready: Callable[[], bool],
    repeats: Callable[[], float],
    queue_held: Callable[[], int],
    status: Callable[[str], str],
    workflows: Callable[[list[str]], Counter],
    bound_s: float,
    ended_s: float,
    attempts: int = 3,
    jobs: int = 40,
) -> Verdict:
    """Admission is held at no replica while a batch is submitted, then released. Once it is
    admitting, what it sends to the broker is dropped so that no acknowledgement arrives. A workflow
    that then starts has a message the broker still holds, which is the window between start and
    ack, and the admission pod is force deleted in it. The drop is lifted once the new pod is
    ready, because the killed pod's socket can still retransmit an acknowledgement until its
    network namespace is gone.
    The scenario passes when the restarted admission settled a redelivered message whose workflow
    already existed (its repeat counters above 0) and exactly one workflow exists per job."""
    for attempt in range(1, attempts + 1):
        hold()
        ids = submit(jobs)
        release()
        restore = None
        try:
            poll(
                lambda ids=ids: started(ids) >= 1,
                bound_s,
                "admission starting a workflow",
                every_s=0.2,
            )
            at_drop = started(ids)
            restore = drop_acks()
            poll(
                lambda ids=ids, at=at_drop: started(ids) > at,
                bound_s,
                "a workflow started while acknowledgements were dropped",
                every_s=0.1,
            )
            run.observe(
                f"attempt {attempt}: a workflow started after the acknowledgements were dropped, "
                f"{started(ids)} of {len(ids)} jobs had one, so its message was still held"
            )
            run.disrupt()
            delete_admission()
            poll(admission_ready, bound_s, "the admission pod ready")
        except TimeoutError as error:
            run.observe(f"attempt {attempt}: {error}")
            continue
        finally:
            if restore:
                restore()
        recovered = time.time()
        invariants, said = settle(ids, status, workflows, ended_s)
        for sentence in said:
            run.observe(sentence)
        poll(lambda: queue_held() == 0, bound_s, "the queue empty after the acks")
        run.observe("the intake queue is empty after the acks")
        seen = repeats()
        run.observe(
            f"the restarted admission settled {seen:g} redelivered messages of started jobs"
        )
        if not all(invariants.values()):
            return Verdict("fail", invariants, recovered)
        if seen > 0:
            return Verdict("pass", invariants, recovered)
        run.observe(f"attempt {attempt}: no redelivered message met an existing workflow")
    return Verdict("not_reachable", {"no_job_lost": True, "no_job_doubled": True}, None)
