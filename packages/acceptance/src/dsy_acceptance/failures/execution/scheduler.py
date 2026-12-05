"""The scheduler scenarios: the placement service is deleted while a job runs, and a flood of jobs
queues behind one simulate slot."""

import time

from dsy_faults.bounds import bound_s, resolve
from dsy_faults.cluster import Observation, State
from dsy_faults.errors import DeadlineExceeded

from .surfaces import Job, Surfaces, live
from .worker import WAIT_FACTOR, Outcome, ended, entry_of, finish, running, schedule_to_start_s

PLACEMENT = "app.kubernetes.io/name=placement"
# The simulate task of the placement scenario holds this long, shorter than the placement pod takes
# to come back, so the aggregate's placement call falls in the outage.
RESTART_HOLD_S = 2
RESTART_TRIES = 6
# How long one flood task runs, and how far the cap sampler reads between two polls.
FLOOD_TASK_S = 20
CAP = "dsy_admission_cap_jobs"
LIVE = "dsy_admission_live_jobs"
# Prometheus reads the services at this interval, kept on the window so the last samples count.
SCRAPE_S = 30


def scheduler_restart() -> None:
    """Force deletes the placement pod once the simulate task runs, so the placement call for the
    aggregate that follows it falls in the outage and is retried. The pod is back within seconds,
    so the scenario tries on up to `RESTART_TRIES` jobs and records not_reachable when no call
    fell in the outage."""
    began = time.monotonic()
    entry = entry_of("scheduler_restart")
    value_s, _ = bound_s(entry)
    out = Outcome()
    with live() as surfaces:
        for tried in range(1, RESTART_TRIES + 1):
            job = surfaces.submit(RESTART_HOLD_S, seed=tried)
            surfaces.cluster.wait_for(running(surfaces, job), schedule_to_start_s())
            decided_before = surfaces.place_attempts(job)
            injected = time.monotonic()
            deleted = surfaces.cluster.delete_pod(PLACEMENT, 0)
            out.see(
                f"try {tried}: placement pod {deleted[0].name} deleted; decisions in the history: "
                f"{decided_before}"
            )
            try:
                surfaces.cluster.wait_for(
                    ended(surfaces, job), RESTART_HOLD_S + WAIT_FACTOR * value_s
                )
            except DeadlineExceeded as late:
                out.failed.append(f"the job did not end: {late}")
            places = surfaces.place_attempts(job)
            retried = [(task, n) for task, n in places if n > 1]
            if not retried and not out.failed:
                out.see(f"try {tried}: no placement call fell in the outage, calls {places}")
                continue
            out.recovery_s = time.monotonic() - injected
            asked_again = [t for t, _ in decided_before if [x for x, _ in places].count(t) > 1]
            out.expect(
                bool(retried),
                "one retried placement call",
                f"place calls (task, attempt): {places}; retried: {retried}",
            )
            out.expect(
                not asked_again,
                "decisions already in the workflow history are not asked again",
                f"decisions made before the delete: {decided_before}; asked again: {asked_again}",
            )
            status = surfaces.status(job)["status"]
            succeeded = [e for e in surfaces.events(job) if e.type.endswith(".job.succeeded.v1")]
            out.held["no_job_lost"] = status == "succeeded"
            out.held["no_job_doubled"] = len(succeeded) == 1 and surfaces.executions(job) == 1
            out.see(f"job {status}, {len(succeeded)} job.succeeded event")
            break
        else:
            out.reachable = False
            out.held = {name: True for name in entry.invariants}
            out.see(f"no placement call fell in the outage on any of {RESTART_TRIES} tries")
    finish(entry, out, began)


def mean(total: float, count: float) -> str:
    return f"{total / count:.3f} s over {count:.0f} calls" if count else "no sample"


def queue_order(surfaces: Surfaces, jobs: list[Job]) -> tuple[list[str], list[str]]:
    """The job ids in the order their simulate tasks were scheduled to the pool's queue, and in the
    order a worker started them: first-in first-out holds when the two are equal."""
    times = {j.job_id: surfaces.sim_queue_times(j) for j in jobs}
    known = {job_id: t for job_id, t in times.items() if t}
    return (
        sorted(known, key=lambda i: known[i][0]),
        sorted(known, key=lambda i: known[i][1]),
    )


def flood() -> None:
    """Submits slots * waves jobs, one simulate task each, to the dispatch API in one batch and
    reads the caps, the admission wait and the placement time while they drain through the one
    simulate slot of the preset."""
    began = time.monotonic()
    entry = entry_of("flood")
    value_s, _ = bound_s(entry)
    inputs = resolve(entry)
    size = int(inputs["slots"].value * inputs["waves"].value)
    out = Outcome()
    with live() as surfaces:
        opened = time.time()
        cap = surfaces.prom_sum(f'{CAP}{{scope="global"}}')
        out.see(
            f"flood of {size} jobs = {inputs['slots'].value:.0f} simulate slots "
            f"x {inputs['waves'].value:.0f} waves, one task of {FLOOD_TASK_S} s each"
        )
        jobs = surfaces.submit_many(FLOOD_TASK_S, size)
        out.see(f"admitted {len(jobs)} of {size} jobs")
        largest = 0.0

        def drained() -> Observation:
            nonlocal largest
            largest = max(largest, surfaces.prom_sum(LIVE))
            left = [j for j in jobs if not surfaces.ended(j)]
            return Observation(not left, f"{len(left)} of {len(jobs)} jobs still open")

        try:
            surfaces.cluster.wait_for(
                State("every flood job ended", drained), value_s * WAIT_FACTOR
            )
        except DeadlineExceeded as late:
            out.failed.append(f"the flood did not drain: {late}")
        window = int(time.time() - opened) + SCRAPE_S
        statuses = [surfaces.status(j)["status"] for j in jobs]
        scheduled, started = queue_order(surfaces, jobs)
        submitted = [j.job_id for j in jobs]
        ran = len(started)
        out.recovery_s = None
        out.held["no_job_lost"] = statuses.count("succeeded") == len(jobs) == size
        out.held["no_job_doubled"] = all(surfaces.executions(j) == 1 for j in jobs)
        out.held["caps_hold"] = cap > 0 and largest <= cap
        out.held["outputs_per_attempt"] = all(len(surfaces.objects_of(j)) >= 1 for j in jobs)
        out.held["every_admitted_task_ran"] = ran == len(jobs)
        out.see(f"live-job cap {cap:.0f}, largest live jobs sampled {largest:.0f}")
        out.see(f"admitted tasks {len(jobs)}, tasks that ran {ran}")
        # Temporal spreads a task queue over partitions and orders only within one, which no
        # history event names, so the order is measured and not asserted.
        inversions = sum(
            1
            for n, a in enumerate(started)
            for b in started[n + 1 :]
            if scheduled.index(a) > scheduled.index(b)
        )
        out.see(
            f"simulate tasks of {ran} jobs: {inversions} pairs started against the order they "
            f"were scheduled; scheduled {[submitted.index(i) for i in scheduled]}, "
            f"started {[submitted.index(i) for i in started]} by submit index"
        )
        for label, name in (
            ("admission wait", "dsy_admission_wait_seconds"),
            ("placement time", "dsy_placement_place_seconds"),
        ):
            total = surfaces.prom_sum(f"increase({name}_sum[{window}s])")
            count = surfaces.prom_sum(f"increase({name}_count[{window}s])")
            out.see(f"{label}: {mean(total, count)}")
        out.see("task-level wait: absent, no metric or event reports it")
    finish(entry, out, began)
