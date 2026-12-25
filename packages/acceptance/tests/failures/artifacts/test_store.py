"""The object store taken away under a running job, and an input object damaged before a
task reads it. Each test writes one record of the catalogue; `just failures -k store_` runs both."""

import time

from dsy_acceptance.clients import api
from dsy_acceptance.failures.artifacts import events as ev
from dsy_acceptance.failures.artifacts import store, waits
from dsy_acceptance.failures.artifacts.scenario import Run
from dsy_acceptance.fixtures import jobs
from dsy_workflow.harness import echo_params

# The bound is the typical recovery; a run that recovers later is flagged `over`, so the waits
# allow that run to finish and be seen rather than ending it.
ROOM = 3
# Longer than the status poll, the read of the result and the forward to the store take.
SLOW = {"mode": "slow_start", "seconds": 60}
# Chain a's simulate result, which lands 47-62 s in when a-sim runs first. The ci simulate worker
# has one slot, so a result that waits behind chain b's first component load and slow start
# lands past 3 times the bound; the job places one task at a time so a-sim never does.
RESULT_WAIT_S = 180.0


def test_store_down(client: api.Api, events, batches, cluster):
    with Run("store_down") as run:
        deadline_s = ROOM * run.bound_s
        source, _ = waits.fresh_source(client, "store-down")
        job_id = client.submit_one(api.template(source, echo_params()), batches())
        waits.until_started(events, job_id, "build", deadline_s)
        run.observe(f"job {job_id}: the compile attempt is running")
        down_at = time.time()
        stopped = False
        try:
            run.observe(store.outage("stop"))
            stopped = True
            cluster.annotate(f"store_down: {job_id} the store is gone")
            waits.until_failed_attempts(events, job_id, 2, down_at, deadline_s)
            failed = [a for a in ev.failed_attempts(events(job_id)) if a.at.timestamp() >= down_at]
            run.observe(
                f"{len(failed)} attempts failed while the store was down: "
                + "; ".join(f"{a.task}#{a.attempt} {a.reason[:60]}" for a in failed)
            )
            run.observe(f"seconds between failed attempts: {ev.backoffs_s(failed)}")
            firing = [alert.name for alert in cluster.alerts()]
            run.observe(
                f"alerts firing with the store down: {firing or 'none'}"
                + (f" (read failed: {cluster.alert_cause})" if cluster.alert_cause else "")
            )
        finally:
            if stopped:
                run.observe(f"cleanup: {store.outage('start')}")
        back_at = time.time()
        status = waits.until_terminal(client, job_id, deadline_s)
        recovery_s = time.time() - back_at
        rows = events(job_id)
        reason = ev.job_reason(rows)
        run.observe(f"job ended {status['status']}" + (f": {reason}" if reason else ""))
        rerun = [a for a in ev.failed_attempts(rows) if a.at.timestamp() >= down_at]
        run.conclude(
            "pass",
            {
                "no_job_lost": status["status"] in ("succeeded", "failed")
                and (status["status"] == "succeeded" or bool(reason)),
                "no_job_doubled": not ev.succeeded_twice(rows),
                "outputs_per_attempt": not ev.shared_result_keys(status),
            },
            recovery_s=recovery_s,
        )
        assert rerun, "no attempt failed while the store was down"


def test_store_corrupt(client: api.Api, events, batches):
    with Run("store_corrupt") as run:
        deadline_s = ROOM * run.bound_s
        source, _ = waits.fresh_source(client, "store-corrupt")
        # Chain b holds the aggregate back for SLOW_S, so the result of chain a is an input
        # that no task has read yet when its byte is flipped.
        document = jobs.two_chains(
            (source, source),
            (echo_params(), {"workload": "fault", "seed": 7, "args": SLOW}),
        )
        # Both chains share one source, so the first compile to ask builds it and that chain
        # simulates first. One task at a time orders them a-build, a-sim, b-build, b-sim, agg.
        document["max_parallel"] = 1
        job_id = client.submit_one(document, batches())
        reference = waits.until_result(client, job_id, "a-sim", RESULT_WAIT_S)
        damaged = store.damage(reference["uri"], "aggregate")
        restored = False
        try:
            run.observe(
                f"job {job_id}: flipped byte {damaged.byte} of {damaged.uri} after a-sim wrote "
                f"it and before the aggregate read it, sha256 was {damaged.sha256_before[:12]}"
            )
            status = waits.until_terminal(client, job_id, deadline_s)
        finally:
            restored = store.restore(damaged, "aggregate")
            run.observe(f"cleanup: the object is restored and its hash matches again: {restored}")
        rows = events(job_id)
        attempts = ev.failed_attempts(rows, "agg")
        started = ev.started_attempts(rows, "agg")
        reason = ev.job_reason(rows)
        run.observe(
            f"job ended {status['status']}: {reason}; the aggregate started {started} time(s) "
            f"and failed {len(attempts)}: {[a.reason[:110] for a in attempts]}"
        )
        corrupt = len(attempts) == 1 and attempts[0].reason.startswith("aggregate_input_corrupt:")
        run.conclude(
            "pass" if corrupt and started == 1 and status["status"] == "failed" else "fail",
            {
                "no_job_lost": status["status"] == "failed" and bool(reason),
                "no_job_doubled": not ev.succeeded_twice(rows),
                "outputs_per_attempt": not ev.shared_result_keys(status),
            },
        )
        assert restored
