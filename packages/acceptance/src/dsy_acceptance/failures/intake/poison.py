"""The logic of N.2: poison on the intake path. Two intake events that admission cannot admit, the
replay of the event of a job that already ended, a task that always fails, and the existing N4
test wrapped as a catalogue entry.

Every function takes the reads and the injections it makes as arguments, so the verdicts run
against fakes in the unit tests, and the test module wires them to the cluster.
"""

import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ...e2e.intake import Letter, parse_letters
from ...e2e.negatives import failed_job, of
from .broker import TERMINAL, Verdict, poll, settle
from .harness import Run

ALERT = "DsyAdmissionDeadLettered"
N4 = (
    "packages/acceptance/tests/e2e/test_negative_intake.py"
    "::test_malformed_and_unsupported_major_events_dead_letter"
)
# Slots of the vectors under contracts/events/vectors/poison: the first is an event of another
# major, the second parses as JSON and breaks the schema of its data.
PREVIOUS_MAJOR = "wrong-major"
SCHEMA_INVALID = "schema-invalid-data"

NEEDED = {"MALFORMED", "UNSUPPORTED_VERSION"}

DeadLetters = Callable[..., str]


@dataclass(frozen=True)
class Case:
    """One intake poison event, and the dead letter reason it must end with."""

    vector: str
    reason: str


def poison_intake(
    run: Run,
    case: Case,
    *,
    body: bytes,
    dlq: DeadLetters,
    publish: Callable[[bytes], bool],
    submit: Callable[[int], list[str]],
    status: Callable[[str], str],
    workflows: Callable[[list[str]], Counter],
    alert: Callable[[str], bool],
    bound_s: float,
    ended_s: float,
) -> Verdict:
    """Publishes `body` on the intake queue beside a job, and answers that the broker holds one
    dead letter with the reason of `case` and the body as sent, that the alert for the reason
    fired, and that the job beside it ended `succeeded` on one workflow.

    The dead-letter queue must be empty to begin with, because the purge at the end must not
    remove a letter this run did not cause. The purge runs in a `finally`."""
    held = parse_letters(dlq("list"))
    if held:
        run.observe(f"the dead-letter queue held {len(held)} letters before the run, none purged")
        return Verdict("not_reachable", {"no_job_lost": True, "no_job_doubled": True}, None)
    try:
        ids = submit(1)
        run.disrupt()
        if not publish(body):
            run.observe(f"the intake queue did not accept the {case.vector} event")
            return Verdict("fail", {"no_job_lost": True, "no_job_doubled": True}, None)
        try:
            letters = poll(
                lambda: parse_letters(dlq("list")), bound_s, f"the {case.reason} dead letter"
            )
        except TimeoutError as error:
            run.observe(str(error))
            return Verdict("fail", {"no_job_lost": True, "no_job_doubled": True}, None)
        recovered = time.time()
        reasons = [letter.reason for letter in letters]
        run.observe(f"dead letters: {reasons}, the event published was {case.vector}")
        shown = dlq("show", "--reason", case.reason)
        kept = f"body: {body.decode()}" in shown
        run.observe(
            f"the {case.reason} dead letter {'holds' if kept else 'does not hold'} the body"
        )
        fired = _fired(alert, case.reason, bound_s)
        run.observe(
            f"alert {ALERT} for reason {case.reason} "
            f"{'fired' if fired else 'did not fire within the bound'}"
        )
        invariants, said = settle(ids, status, workflows, ended_s)
        for sentence in said:
            run.observe(sentence)
        correct = reasons == [case.reason] and kept and all(invariants.values())
        return Verdict("pass" if correct else "fail", invariants, recovered)
    finally:
        dlq("purge", "--yes")


def _fired(alert: Callable[[str], bool], reason: str, bound_s: float) -> bool:
    """Whether the alert of the reason is firing. A missing alert is a finding of the run and does
    not fail it."""
    try:
        poll(lambda: alert(reason), bound_s, "the alert", every_s=5.0)
    except TimeoutError:
        return False
    return True


def replay_terminal(
    run: Run,
    *,
    submit: Callable[[int], list[str]],
    status: Callable[[str], str],
    workflows: Callable[[list[str]], Counter],
    events: Callable[[str], int],
    replay: Callable[[str], bool],
    repeats: Callable[[], float],
    queue_held: Callable[[], int],
    dlq: DeadLetters,
    bound_s: float,
    ended_s: float,
) -> Verdict:
    """A job runs to its end and its stored `job.accepted` event is published on the intake queue
    again. The replay is a no-op when admission acknowledges it as a repeat (its counters rise),
    the job keeps its status, its event count and its one workflow, and no dead letter appears.
    The counters of a skip count as a repeat, which is the only sign the message was delivered."""
    ids = submit(1)
    invariants, said = settle(ids, status, workflows, ended_s)
    for sentence in said:
        run.observe(sentence)
    job = ids[0]
    final, written = status(job), events(job)
    run.observe(f"job {job} ended {final} with {written} events before the replay")
    before = repeats()
    run.disrupt()
    if not replay(job):
        run.observe("the intake queue did not accept the replay")
        return Verdict("fail", invariants, None)
    try:
        poll(lambda: repeats() > before, bound_s, "admission settling the replay as a repeat")
        poll(lambda: queue_held() == 0, bound_s, "the intake queue empty after the replay")
    except TimeoutError as error:
        run.observe(str(error))
        return Verdict("fail", invariants, None)
    recovered = time.time()
    letters = parse_letters(dlq("list"))
    after = (status(job), events(job), workflows(ids)[job])
    run.observe(
        f"after the replay the job is {after[0]} with {after[1]} events on {after[2]} workflow, "
        f"{len(letters)} dead letters, {repeats() - before:g} repeats settled"
    )
    unchanged = after == (final, written, 1) and not letters
    return Verdict(
        "pass" if unchanged and all(invariants.values()) else "fail", invariants, recovered
    )


def poison_task(
    run: Run,
    *,
    submit: Callable[[], str],
    status: Callable[[str], dict],
    events: Callable[[str], Sequence],
    workflows: Callable[[list[str]], Counter],
    letters: Callable[[], list[Letter]],
    attempts: int,
    bound_s: float,
) -> Verdict:
    """A job whose simulate task always fails. It ends `failed` with a typed reason once its
    attempts are used, the task reports each attempt, and the dead-letter queue holds nothing,
    because a failing task is not an intake message."""
    before = len(letters())
    job = submit()
    run.disrupt()
    try:
        ended = poll(
            lambda: (s := status(job))["status"] in TERMINAL and s,
            bound_s,
            f"end of job {job}",
        )
    except TimeoutError as error:
        run.observe(str(error))
        return Verdict("fail", {"no_job_lost": False, "no_job_doubled": True}, None)
    recovered = time.time()
    written = events(job)
    held = {"no_job_lost": False, "no_job_doubled": workflows([job])[job] == 1}
    try:
        reason = failed_job(ended, written, f"job {job}")
    except AssertionError as error:
        run.observe(str(error))
        return Verdict("fail", held, recovered)
    held["no_job_lost"] = True
    tries = len(of(written, "task.attempt.failed", "sim"))
    gone = len(of(written, "task.failed", "sim"))
    left = len(letters()) - before
    run.observe(f"job {job} ended failed: {reason}")
    run.observe(
        f"sim ended after {tries} failed attempts and {gone} task.failed, {left} dead letters"
    )
    right = tries == attempts and gone == 1 and left == 0 and all(held.values())
    return Verdict("pass" if right else "fail", held, recovered)


def wrapped_n4(
    run: Run,
    *,
    accepted_since: Callable[[float], list[str]],
    workflows: Callable[[list[str]], Counter],
    letters: Callable[[], list[Letter]],
    node: str = N4,
    timeout_s: float = 600.0,
    every_s: float = 0.5,
) -> Verdict:
    """Runs the existing N4 test of the end-to-end suite as it is and records its verdict. The
    test asserts the dead letters, their reasons and bodies, and that a job beside them ends
    `succeeded`. It counts no workflows, so the run reads them for every job accepted since it
    began.

    Recovery is the moment both dead letters are seen in the queue while the test runs, because
    admission dead-letters them at once and the test then waits for the sibling job to end. The
    test's own pass stays the invariant check. When the test ends without the run having seen
    both letters, recovery is the end of the test."""
    began = time.time()
    run.disrupt()
    with tempfile.TemporaryFile("w+") as out:
        child = subprocess.Popen(
            [sys.executable, "-m", "pytest", node, "-q", "-p", "no:cacheprovider"],
            stdout=out,
            stderr=subprocess.STDOUT,
            text=True,
        )
        landed = None
        try:
            end = time.monotonic() + timeout_s
            while child.poll() is None:
                if time.monotonic() > end:
                    raise subprocess.TimeoutExpired(node, timeout_s)
                if landed is None and {x.reason for x in letters()} >= NEEDED:
                    landed = time.time()
                time.sleep(every_s)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        ended = time.time()
        out.seek(0)
        lines = out.read().strip().splitlines()
    tail = lines[-1:] or [f"pytest exited {child.returncode}"]
    run.observe(f"N4 ({node.rpartition('::')[2]}): {tail[0]}")
    if landed is None:
        run.observe("both dead letters were not seen while the test ran, recovery is its end")
    else:
        run.observe(
            f"both dead letters landed {landed - began:.1f} s in, "
            f"the test ended {ended - began:.1f} s in"
        )
    ids = accepted_since(began)
    twice = doubled(ids, workflows)
    run.observe(
        f"{len(ids)} jobs accepted during the test, {len(twice)} with more than one workflow"
    )
    ok = child.returncode == 0
    return Verdict(
        "pass" if ok and not twice else "fail",
        {"no_job_lost": ok, "no_job_doubled": not twice},
        landed or ended,
    )


def doubled(ids: list[str], workflows: Callable[[list[str]], Counter]) -> list[str]:
    """The jobs of `ids` that have more than one workflow."""
    found = workflows(ids)
    return [j for j in ids if found[j] > 1]
