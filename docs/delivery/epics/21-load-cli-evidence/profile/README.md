# Profile of the slow submit call and the simulate pool

One cluster session on 2026-12-02 (`DSY_OBS=on`, preset `ci`, commit `f868b116` of `main`) measured where the time goes in the three open findings of the load CLI exit test: #944 (the 100,000-entry call), #945 (the presets drain slowly) and #939 (the read rate of an aggregate-only job).
The session changed no product code.
It ran copies of the dispatch and simulate-worker deployments with wall and CPU timers added around the stages (the code is in [tools/](tools/), formatted for the repository lint after the session with no change of behaviour), at the same image, environment and resource limits as the stock pods, and the stock deployments were scaled to 0 while a copy ran.
Every figure below is a measurement of that session, on a host shared with other agent sessions (AMD Ryzen 5 7500F, 8 logical CPUs in WSL2).

## Result in short

| Finding | Where the time goes | Cause | Recommendation |
| --- | --- | --- | --- |
| #944: 100,000 entries accepted in about 1,120 s, not about 175 s | 6.7 of the 11.2 ms per entry are the publish of the accepted event: a broker confirm per event (4.2 ms) and its serialisation (2.1 ms, mostly waiting for CPU). The rest is the object link (1.5 ms), the row and event insert (2.3 ms) and the answer write (0.6 ms) | the intake queue is at its length limit, so the broker rejects nearly every publish, and the submit still tries every event of the call, one confirm each, while the dispatch pod is limited to 0.5 core and CFS throttles it in 92 percent of its periods | stop publishing for the rest of the call after the first rejected publish, as the reconciler already does; then raise the dispatch CPU limit |
| #945: `burst-2k` drains at 0.86 jobs per second, `mixed` takes 75 to 100 min | one level 0 task takes 0.87 s in the simulate pod, of which 0.15 s is staging and 0.61 s is the guest process | the simulate pool is one pod of 250m that runs one task at a time (`max_concurrent_activities=1`), and the pod is throttled in 92 percent of its periods, so the pool does at most 1.15 jobs per second; the estimate of 10.6 jobs per second was the rate of admission, not of the pool | size the estimates to the pool: 2,000 level 0 jobs take about 32 min, and `mixed` about 68 min of work |
| #939: 100,000 job reads take about 31 min | one read costs 18.7 ms of CPU in the database pod, which is limited to 1 core | each read opens a new database connection (connect 9.5 ms against 4.4 ms for the events read), and the database is CPU-bound at about 53 reads per second whatever the concurrency | keep the estimate above 30 min and ask for result references on the batch page, or pool the reader connections of the dispatch API |

## 1. The submit call (#944)

### Method

The dispatch copy wraps the stages of one call (`_template`, `_check`, `_link`, `_insert`, `_write`, `_chunk` and the publisher) and writes one JSON record per call with the wall time and the thread CPU of each stage.
A sampler records the CPU of every thread of the process every 5 s, and `/sys/fs/cgroup/cpu.stat` of the pod is read before and after each call.
Admission was scaled to 0 for these calls, so the jobs stay at `accepted`.
That is the condition of the exit test too: its call of 100,000 entries is far above the 1,000 jobs that admission lets run, and the intake queue of the tenant is at its limit of about 1,000 messages after the first chunk (`rabbitmqctl list_queues` read `intake.acme.standard 1001` after the first call of the session).

### Per stage, at several sizes

Wall seconds of each stage in one call, at the stock limit of 500m, with the queue full:

| Entries | Call | Template | Entry check | Object link | Row and event insert | Answer write | Publish (confirm, serialise) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2,000 | 15.8 s, 127 entries/s | 0.02 | 0.2 | 2.7 | 3.1 | 0.6 | 9.1 (5.7, 3.1) |
| 5,000 | 54.1 s, 92 entries/s | 0.01 | 0.7 | 7.3 | 11.4 | 2.7 | 31.7 (19.8, 10.1) |
| 10,000 | 106.9 s, 94 entries/s | 0.02 | 1.7 | 14.2 | 20.8 | 5.5 | 63.4 (40.7, 20.2) |
| 100,000 | 1,123.9 s, 89 entries/s | 0.0 | 15 | 147 | 226 | 56 | 670 (416, 208) |

The rate holds from 17,000 entries to the end (one chunk of 1,000 about every 11 s, [data/stages-100k.jsonl](data/stages-100k.jsonl)), so the cost is linear in the entries and there is no growth with the size of the table.
The template check is 0.02 s whatever the size, and the check of one entry is 0.15 ms: the `jsonschema` time that the Pyroscope export of the earlier session showed is a small share of the wall time.
The 100,000-entry call used 227 s of CPU in the submit thread, 170 s in the reconciler thread and 43 s in the other threads of the process, 555.5 s of CPU in the pod against a limit of 0.5 core over 1,125 s, and the pod was throttled in 10,349 of 11,257 periods, for 583 s ([data/submit100k_dispatch_throttled_ratio.json](data/submit100k_dispatch_throttled_ratio.json)).

### The publish of a rejected event

The submit publishes each accepted event after the answer lines of its chunk, one broker confirm at a time.
A rejected publish records no receipt and leaves the row to the reconciler, but the submit does not remember the rejection, so the next event of the call tries again.
The same code path with an empty queue (900 entries to the tenant `e2e`) costs more per entry, not less: 8.5 ms for the confirm of an accepted message and 5.8 ms for its receipt transaction, 19.4 ms per entry in all.
The rejected path costs 4.2 ms for the confirm.

Two variants of the copy show what each part is worth, 5,000 entries each, queue full:

| Variant | Call | Entries per second | CPU of the pod | Periods throttled |
| --- | --- | --- | --- | --- |
| as shipped, limit 500m | 54.1 s | 92 | 27.1 s | 503 of 560 |
| stop publishing after the first rejection, limit 500m | 24.1 s | 207 | 12.0 s | 199 of 260 |
| as shipped, limit 2 cores | 21.7 s (client) | 230 | 18.9 s | 0 of 218 |
| stop publishing after the first rejection, limit 2 cores | 13.2 s (client) | 379 | 9.3 s | 0 of 134 |

At 207 entries per second the call of 100,000 entries takes about 480 s, which is an extrapolation and not a measurement.
The remaining 4.8 ms per entry are the link (1.7 ms: one `link_use` statement per object of the call, for each entry), the insert (2.3 ms, of which the event insert is 1.8 ms) and the write.
S7 measured 560 entries per second with no broker, no CPU limit and the database in a container on the same host as the client, so its figure bounds the stages without the publish at a higher CPU allowance and does not carry over to a 0.5 core pod.

## 2. The simulate pool (#945)

### One task

The copy of the simulate worker wraps `stage_inputs`, the guest process, `collect_outputs` and `upload_tail`, and records the CPU of the worker and of its children.

| Level 0 task, warm component | 250m (stock) | 450m |
| --- | --- | --- |
| whole task, wall | 0.87 s | 0.54 s |
| stage the component | 0.15 s | 0.16 s |
| guest process (`wasmtime`) | 0.61 s | 0.33 s |
| collect outputs and upload the log tail | 0.02 s | 0.02 s |
| CPU of the task (worker and children) | 0.22 s | 0.21 s |
| pod throttled, periods | 98 percent | not recorded |

The CPU of a task does not change with the limit, and the wall time follows it, so the pod is CPU-bound: 0.22 CPU-s at 250m is 0.87 s.
A component that the pod has not run before first goes through a warm-up of the module cache, which took 34 s at 250m and 18.5 s at 450m ([data/sim-stages-level0.jsonl](data/sim-stages-level0.jsonl), [data/sim-stages-level0-450m.jsonl](data/sim-stages-level0-450m.jsonl)).
The cache lives in the scratch volume, and the burst below saw no warm-up after two restarts of the pod.

### `burst-2k`

2,000 level 0 jobs drained in 1,890 s on a warm cache, 1.06 jobs per second ([the first 300 of its 2,000 task records](data/sim-stages-burst2k.jsonl); the 0.87 s of the task table is the mean of all 2,000).
The simulate tasks account for 2,000 times 0.87 s = 1,740 s of that, 92 percent: the pod ran one task at a time, throttled in 92 percent of its periods ([data/burst2k_simulate_throttled_ratio.json](data/burst2k_simulate_throttled_ratio.json)).
The earlier session measured 2,333 s, which is 440 s more.
That difference is about 13 warm-ups of 34 s on a cold cache, and the contention of a busier host, and this session did not separate the two.
The pool is the limit and not admission: a pod of 250m cannot pass 1.15 jobs per second at 0.87 s per task, against the 10.6 per second of admission that the estimate of the preset used.

### A job of 30 s

Eight jobs of 30 s of `cpu_burn` (level 1, nominal duration 30 s) ran one at a time ([data/sim-stages-level1-30s.jsonl](data/sim-stages-level1-30s.jsonl)):

| Task | Wall | CPU |
| --- | --- | --- |
| first, with the warm-up of 34 s | 64.9 s | 16.2 s |
| the next five | 31.1 to 31.7 s | 7.8 s |
| the other two | 33.9 s and 30.8 s | 8.5 s and 7.7 s |

A job of nominal 30 s is 7.8 CPU-s, which is 31 s at a quarter of a core, so a warm task runs 30.5 to 33.9 s and the 33 s of the earlier session is the expected figure.
A task that has to warm its component takes 65 s, which is the stretch of 68 s that the earlier session saw, since `mixed` uses 4 bundle variants and each is a new component for the pod.
The spread above 31 s follows the load of the host: a CPU limit is a cap and not a guarantee, and the load average was up to 7.6 in this session.

### `mixed`

The run holds 57 short tasks that reach the pool (18 of the 75 use the faulty bundle and end at compile), 12 long tasks of 180 s that run, and 13 that are cancelled:
57 times 31 s plus 12 times 181 s plus 4 warm-ups of 34 s is 4,075 s, 68 minutes of work for the one task at a time of the pool, against 75 minutes from the first call to the end of `reconcile --wait` in the exit test.
The 100 minutes of the second run of the exit test had the same work on a cold cache and a busier host.
The runbook figure should therefore say about 70 minutes of simulate work, and `short` and `long` follow from the same arithmetic: the pool runs 1 s of task per second.

## 3. The read rate of an aggregate-only job (#939)

2,000 `GET /v1/tenants/acme/jobs/<id>` reads on the control API, over the 2,000 jobs of the `burst2k` run, all `succeeded` ([data/read-rate-2000.txt](data/read-rate-2000.txt)):

| In flight | Reads per second | 100,000 reads |
| --- | --- | --- |
| 1 | 43.5 | 38.3 min |
| 2 | 57.5 | 29.0 min |
| 4 | 55.0 | 30.3 min |
| 8 | 53.5, 52.8, 53.6 | 31.1 min, 31.6 min, 31.1 min |
| 16 | 53.3 (18 answered 429) | 31.3 min |

The rate stops growing at two reads in flight (the rows of 1 and 2 in flight are 600 reads each, the others 2,000).
The dispatch pod is not the limit: it used 0.29 core during the reads and was not throttled.
The database pod `appdb-0`, limited to 1 core, used 37.3 CPU-s in the 37.3 s of one run, 1.0 core, and was throttled in 373 of 376 periods, which is 18.7 ms of Postgres CPU per read, three quarters of it system time ([data/cs-appdb-before.txt](data/cs-appdb-before.txt), [data/cs-appdb-after.txt](data/cs-appdb-after.txt)).
A read of the dispatch API opens a connection of the `reader` login for each request: measured in the dispatch pod over 200 jobs, the connect is 9.5 ms, the job row 7.3 ms and the 14 events of the job 4.4 ms.
The 100,000 reads of the largest aggregate-only job therefore take 30 to 32 minutes, above the line of 30 minutes of the #911 criterion, and it is a property of one database core.
This agrees with the 50 to 53 reads per second of the earlier session.

## After the fixes

[The re-measurement](../rerun/README.md) ran the same measurements on `main` with the fixes for #944, #945, #939, #946 and #947.

## Cost of the session

Phase timings, peak memory, CPU and disk are in [the operator runbook](../../../../runbooks/operator.md#measured-cost-of-the-profiling-session).

## What was not done

- No fix was made: the stop-after-rejection change and the connection pool are in the dispatch API, and the CPU limits are in the deployment of the pods, which belong to the dispatch API and cluster epics and not to the load CLI, and result references on the batch page would change the API contract.
- The Grafana and Pyroscope screenshots of the earlier session were not repeated, because the browser helper was not available in this session; the raw Prometheus series of the windows are in [data/](data/).
- The 100,000-entry call was measured once, with admission held, so its jobs were not admitted and the call did not compete with the workflow for the node.
- A job of 30 s was measured on eight jobs and `mixed` was computed from those figures, not run again.
