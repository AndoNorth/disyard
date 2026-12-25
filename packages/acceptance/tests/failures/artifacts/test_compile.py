"""What the compile pool does when its own build is killed for memory, its worker is deleted,
its package mirror is gone, a cached component is damaged, and a hundred jobs share one new bundle.
Each test writes one record of the catalogue; `just failures -k <id>` runs one."""

import time

from dsy_acceptance.clients import api
from dsy_acceptance.failures.artifacts import cluster_reads as reads
from dsy_acceptance.failures.artifacts import events as ev
from dsy_acceptance.failures.artifacts import heavy_compile, store, waits
from dsy_acceptance.failures.artifacts.scenario import Run
from dsy_acceptance.fixtures import jobs
from dsy_workflow.harness import REAL_ENTRY, echo_params

ROOM = 3
COMPILE_POD = "app.kubernetes.io/name=compile-worker"
COMPILE = "compile-worker"
MIRROR = "dsy-infra/mirror"
MIRROR_POD = "app=mirror"
# More than the 1 GiB of a compile slot, so the build child is killed and not the worker.
OOM_MIB = 1536
# Time for a chain that does not fail to run its simulate and aggregate; no contract value.
DRAIN_S = 240.0
JOBS = 100


def test_compile_oom(client: api.Api, events, batches):
    with Run("compile_oom") as run:
        before = reads.worker_pods(COMPILE_POD)
        good, _ = waits.fresh_source(client, "oom-good")
        bad = client.upload_source(heavy_compile.oom_bundle(f"oom-{time.time_ns()}", OOM_MIB))
        document = jobs.two_chains(
            (good, bad), (echo_params(), echo_params()), (REAL_ENTRY, heavy_compile.OOM_MODULE)
        )
        job_id = client.submit_one(document, batches())
        waits.until_started(events, job_id, "b-build", DRAIN_S)
        # Submitted once the heavy build runs, so this compile shares the pod with it.
        sibling_source, _ = waits.fresh_source(client, "oom-sibling")
        sibling_id = client.submit_one(api.template(sibling_source, echo_params()), batches())
        status = waits.until_terminal(client, job_id, DRAIN_S)
        sibling = waits.until_terminal(client, sibling_id, DRAIN_S)
        rows, sibling_rows = events(job_id), events(sibling_id)
        killed = ev.failed_attempts(rows, "b-build")
        reason = ev.job_reason(rows)
        run.observe(f"job {job_id}: ended {status['status']}: {reason}")
        run.observe(
            f"b-build failed {len(killed)} time(s): {[a.reason[:70] for a in killed]}; the first "
            f"attempt ran {_first_attempt_s(rows, 'b-build')} s from start to the typed failure"
        )
        after = reads.worker_pods(COMPILE_POD)
        run.observe(
            f"compile worker pods before {[(p.name, p.restarts) for p in before]}, "
            f"after {[(p.name, p.restarts) for p in after]}"
        )
        run.observe(
            f"sibling job {sibling_id} ended {sibling['status']}, its build failed "
            f"{len(ev.failed_attempts(sibling_rows, 'build'))} time(s)"
        )
        run.observe(f"chain a: a-sim succeeded {len(ev.finished(rows, 'a-sim'))} time(s)")
        run.observe(f"attempts counted by exit class: {reads.exit_classes('compile')}")
        if not killed:
            run.observe("the build was not killed: the allocation did not exhaust the slot")
        typed = bool(killed) and all(a.reason.startswith("compile_oom:") for a in killed)
        survived = [(p.uid, p.restarts) for p in before] == [(p.uid, p.restarts) for p in after]
        run.conclude(
            "pass"
            if typed and survived and sibling["status"] == "succeeded"
            else ("not_reachable" if not killed else "fail"),
            {
                "no_job_lost": status["status"] == "failed" and bool(reason),
                "no_job_doubled": not ev.succeeded_twice(rows)
                and not ev.succeeded_twice(sibling_rows),
            },
            recovery_s=_first_attempt_s(rows, "b-build"),
        )


def test_compile_mirror_down(client: api.Api, events, batches, cluster):
    with Run("compile_mirror_down") as run:
        deadline_s = ROOM * run.bound_s + DRAIN_S
        warm, _ = waits.fresh_source(client, "mirror-warm")
        warmed = client.submit_one(api.template(warm, echo_params()), batches())
        waits.until_terminal(client, warmed, DRAIN_S)
        needs_mirror = client.upload_source(heavy_compile.mirror_bundle(f"mirror-{time.time_ns()}"))
        document = jobs.two_chains((warm, needs_mirror), (echo_params(), echo_params()))
        stopped = False
        try:
            cluster.scale(MIRROR, 0)
            stopped = True
            run.observe("the package mirror is scaled to 0")
            waits.until_gone(lambda: reads.worker_pods(MIRROR_POD), deadline_s, "the mirror pod")
            cluster.annotate("compile_mirror_down: the mirror is gone")
            down_at = time.time()
            job_id = client.submit_one(document, batches())
            waits.until_failed_attempts(events, job_id, 2, down_at, deadline_s)
            rows = events(job_id)
            failed = ev.failed_attempts(rows, "b-build")
            run.observe(
                f"job {job_id}: b-build failed {len(failed)} time(s) with the mirror down: "
                f"{[a.reason[:90] for a in failed]}; seconds between them {ev.backoffs_s(failed)}"
            )
            hits = ev.cache_hits(rows, "a-build")
            reference = waits.until_result(client, job_id, "a-sim", deadline_s)
            run.observe(
                f"chain a hit the compile cache {hits} time(s) and its a-sim result "
                f"{reference['uri']} was written while the mirror was down"
            )
            run.observe(f"attempts counted by exit class: {reads.exit_classes('compile')}")
            run.observe("alerts firing: " + str([a.name for a in cluster.alerts()] or "none"))
        finally:
            if stopped:
                cluster.scale(MIRROR, 1)
                run.observe("cleanup: the package mirror is scaled to 1")
        back_at = time.time()
        status = waits.until_terminal(client, job_id, deadline_s)
        rows = events(job_id)
        built = ev.finished(rows, "b-build")
        # The compile is what the outage stopped; the simulate after it is not part of recovering.
        recovery_s = built[-1].timestamp() - back_at if built else None
        reason = ev.job_reason(rows)
        run.observe(f"job ended {status['status']}" + (f": {reason}" if reason else ""))
        infra = [a for a in ev.failed_attempts(rows, "b-build")]
        retried = bool(infra) and all(
            a.reason.startswith("compile_dependency_unavailable") for a in infra
        )
        run.conclude(
            "pass" if retried and hits == 1 and status["status"] == "succeeded" else "fail",
            {
                "no_job_lost": status["status"] == "succeeded" or bool(reason),
                "no_job_doubled": not ev.succeeded_twice(rows),
            },
            recovery_s=recovery_s,
        )


def test_cached_wasm_corrupt(client: api.Api, events, database, batches):
    with Run("cached_wasm_corrupt") as run:
        source, _ = waits.fresh_source(client, "wasm-corrupt")
        document = api.template(source, echo_params())
        first = client.submit_one(document, batches())
        waits.until_terminal(client, first, DRAIN_S)
        since = events(first)[0].event_time
        entry = reads.newest_entry(database, since)
        assert entry is not None, "the first compile recorded no cache entry"
        damaged = store.damage(entry.wasm_uri, "compile", reader="workflow")
        restored = False
        try:
            run.observe(
                f"cache entry {entry.row_id} of key {entry.key[:12]}: flipped byte {damaged.byte} "
                f"of {damaged.uri}, sha256 was {damaged.sha256_before[:12]}"
            )
            second = client.submit_one(document, batches())
            status = waits.until_terminal(client, second, DRAIN_S)
        finally:
            restored = store.restore(damaged, "compile", reader="workflow")
            run.observe(f"cleanup: the damaged object is restored and intact: {restored}")
        rows = events(second)
        live = reads.live_entries(database, entry.key)
        failed = ev.failed_attempts(rows)
        rebuilt = len(ev.finished(rows, "build"))
        run.observe(
            f"job {second}: build skipped on {ev.cache_hits(rows, 'build')} cache hit(s), then "
            f"{[(a.task, a.attempt, a.reason[:100]) for a in failed]}; the build ran again "
            f"{rebuilt} time(s); job ended {status['status']}"
        )
        run.observe(f"live cache entries of the key: {[(e.row_id, e.wasm_uri) for e in live]}")
        intact = len(live) == 1 and store.holds_its_key(live[0].wasm_uri, "workflow")
        run.observe(f"the object of the live entry holds its key: {intact}")
        run.conclude(
            "pass"
            if status["status"] == "succeeded"
            and rebuilt == 1
            and intact
            and live[0].wasm_uri != damaged.uri
            else "fail",
            {
                "no_job_lost": status["status"] == "succeeded",
                "no_job_doubled": not ev.succeeded_twice(rows),
                "outputs_per_attempt": not ev.shared_result_keys(status),
            },
            recovery_s=_rebuild_s(rows),
        )


def test_compile_killed(client: api.Api, events, database, batches, cluster):
    with Run("compile_killed") as run:
        deadline_s = ROOM * run.bound_s
        source, _ = waits.fresh_source(client, "killed")
        job_id = client.submit_one(api.template(source, echo_params()), batches())
        running_on = waits.until_attempt_on(job_id, COMPILE, deadline_s)
        killed_at = time.time()
        deleted = cluster.delete_pod(COMPILE_POD, 0)
        cluster.annotate(f"compile_killed: {job_id} the compile worker is force deleted")
        run.observe(
            f"job {job_id}: force deleted {[p.name for p in deleted]} while Temporal showed the "
            f"build attempt running on {running_on}"
        )
        status = waits.until_terminal(client, job_id, deadline_s)
        rows = events(job_id)
        after = reads.worker_pods(COMPILE_POD)
        failed = ev.failed_attempts(rows, "build")
        done = ev.finished(rows, "build")
        run.observe(
            f"build started {ev.started_attempts(rows, 'build')} time(s), failed "
            f"{[(a.attempt, a.reason[:80]) for a in failed]}, succeeded {len(done)} time(s); "
            f"pods now {[p.name for p in after]}; job ended {status['status']}"
        )
        entry = reads.newest_entry(database, rows[0].event_time)
        live = reads.live_entries(database, entry.key) if entry else []
        intact = len(live) == 1 and store.holds_its_key(live[0].wasm_uri, "workflow")
        run.observe(f"the live cache entry names one component that holds its hash: {intact}")
        recovery_s = (done[-1].timestamp() - killed_at) if done else None
        run.conclude(
            "pass"
            if status["status"] == "succeeded"
            and len(done) == 1
            and ev.started_attempts(rows, "build") >= 2
            and intact
            else "fail",
            {
                "no_job_lost": status["status"] == "succeeded",
                "no_job_doubled": not ev.succeeded_twice(rows),
                "outputs_per_attempt": not ev.shared_result_keys(status),
            },
            recovery_s=recovery_s,
        )


def test_compile_stampede(client: api.Api, events, batches):
    with Run("compile_stampede") as run:
        deadline_s = ROOM * run.bound_s
        slots = _slots(run)
        source, _ = waits.fresh_source(client, "stampede")
        document = api.template(source, echo_params())
        # The compile alone is what a stampede is about, so the jobs hold no later task.
        document["tasks"] = {"build": document["tasks"]["build"]}
        submitted = time.time()
        ids = waits.submit_batch(client, document, JOBS, batches())
        run.observe(
            f"{len(ids)} jobs of one new bundle accepted in {time.time() - submitted:.1f} s"
        )
        states = waits.until_all_terminal(client, ids, deadline_s)
        rows = {job_id: events(job_id) for job_id in ids}
        executions = sum(len(ev.finished(r, "build")) for r in rows.values())
        hits = sum(ev.cache_hits(r, "build") for r in rows.values())
        run.observe(
            f"jobs ended {dict((s, list(states.values()).count(s)) for s in set(states.values()))}"
            f"; compile executions {executions}, cache hits {hits}, compile slots {slots}"
        )
        run.conclude(
            "pass"
            if executions <= slots
            and executions + hits == JOBS
            and set(states.values()) == {"succeeded"}
            else "fail",
            {
                "no_job_lost": all(s == "succeeded" for s in states.values()),
                "no_job_doubled": not any(ev.succeeded_twice(r) for r in rows.values()),
                "every_admitted_task_ran": executions + hits == JOBS,
            },
            recovery_s=time.time() - submitted,
        )


def _first_attempt_s(rows, task: str) -> float | None:
    started = ev.started_at(rows, task, 1)
    failed = [a for a in ev.failed_attempts(rows, task) if a.attempt == 1]
    return (
        None
        if started is None or not failed
        else round((failed[0].at - started).total_seconds(), 1)
    )


def _rebuild_s(rows) -> float | None:
    failed = ev.failed_attempts(rows)
    done = ev.finished(rows, "build")
    return None if not failed or not done else round((done[-1] - failed[0].at).total_seconds(), 1)


def _slots(run: Run) -> int:
    """The compile slot count the bound of the entry was derived from."""
    return int(run.bound_inputs["slots"])
