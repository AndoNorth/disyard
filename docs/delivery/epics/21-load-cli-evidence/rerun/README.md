# Re-measurement after the six speed fixes

The three failed steps and the evicted simulate pod of this session were measured again after #960 and #961 in [rerun-960-961/](../rerun-960-961/README.md): all 13 steps pass and no pod is evicted.

One cluster session on 2026-12-02 (`DSY_OBS=on`, preset `ci`, commit `197b51cb` of `main`, which holds the six changes #951 to #956) measured again what [the profile](../profile/README.md) measured before: the 100,000-entry call (#944), the drain of the simulate pool and the `mixed` preset (#945) and the reads of an aggregate-only job (#939), and it added the aggregate over 2,000 jobs (#946) and the observation after a pause (#947).
The session changed no product code and ran no instrumented copy of a pod, so it has the wall times and the pod counters of the stock deployments, and not the per-stage split of the profile.
The host is the same class as before (AMD Ryzen 5 7500F, 8 logical CPUs in WSL2, MemTotal 20,002 MiB) and is shared with other agent sessions.
Every figure is one measurement of that one session.

## Result in short

| Finding | Before | After | The issue's own target | Verdict |
| --- | --- | --- | --- | --- |
| #944: the 100,000-entry call | accepted in 1,121.8 s to 1,219.2 s (82 to 89 entries per second) | accepted in 267.4 s (374 entries per second) | about 175 s (spike S7, about 570 entries per second) | better by a factor of 4.3, target not met |
| #945: `burst-2k` drain | 1,890 s (profile) and 2,333 s (exit test) | 6,577 s (110 min) | about 32 min (the runbook, after the fix) | worse, target not met |
| #945: `mixed` | 4,502 s (75 min) for 100 jobs, about 100 min in the issue | 2,806 s (46.8 min) for the 40 jobs of the resized preset | about 30 min of simulate work (the runbook, after the fix) | better, 56 percent above the estimate, target not met |
| #939: 100,000 aggregate-only reads | 28 to 37.5 min (issue), 31 min (profile) | 100,000 reads in 183.9 s (3.1 min) | under 30 min | met |
| #946: `aggregate` over 2,000 jobs | exit 4 on the first `TOO_MANY_CALLS` | exit 0 twice, 2,000 jobs read in 3.6 s | exit 0 | met |
| #947: the observation after a pause | `{"running": 1}` | `{"paused": 1}` 20 s after the pause | the ledger shows a count at `paused` | met |

Three steps of the exit test failed, and the cause is new: the application database ran out of connection slots, see [the failures](#the-three-failed-steps).
The slow `burst-2k` drain has a second finding of its own, see [the simulate pool](#the-simulate-pool-945).

## The 100,000-entry call (#944)

| | Before (profile and exit test) | After |
| --- | --- | --- |
| Call | 1,123.9 s (profile), 1,157.7 s (exit test), 1,219.2 s (issue) | 267.4 s |
| Entries per second | 82 to 89 | 374 |
| Step 12 of the exit test, with the cancel and `reconcile --wait` of 100,000 jobs | 3,085 s | 1,292 s |
| Dispatch pod CPU limit | 500m | 2 cores |
| Dispatch pod CPU during the call | 0.46 cores, throttled in 86 to 92 percent of its periods | 0.63 cores on average (0.78 at most), throttled in 0 percent |
| Database pod CPU during the call | not recorded | 0.66 cores on average (0.84 at most) of its 2 cores, throttled in 0.1 percent |

The call is 4.3 times faster and still 1.5 times over the 175 s that S7 expected.
The dispatch pod no longer waits for CPU, so the rest is its own work and the database: 0.63 cores of dispatch and 0.66 of the database during 267 s.
This session did not split the 267 s by stage, so it cannot say which stage is next; the stages of the profile (the object link, the row and event insert, the answer write) are the places to look.
The cancel and `reconcile --wait` of the 100,000 jobs fit in the rest of step 12, which is 1,025 s against about 1,930 s before.
The series are in [prometheus/call100k_*](data/prometheus/), and the run's own counts in [reconcile/e2e-call100k-0072cc.json](data/reconcile/e2e-call100k-0072cc.json): `stopped_expected: 100000`, every other class 0.

## The simulate pool (#945)

### `burst-2k`

The call of 2,000 entries was accepted in 19.8 s.
`reconcile --wait` then ended 6,577 s after the call, with `completed: 2000` and every other class 0 ([reconcile/r2k.json](data/reconcile/r2k.json)).
The profile measured 1,890 s on a warm module cache after the pod had run the same component before, and the exit test 2,333 s.
This session ran `burst-2k` first on a fresh cluster.

The pool is as fast as before when it is busy: the simulate log shows `task ended: ok after 0.9 s` to `1.0 s` between the slow stretches, and the pod was CFS throttled in 93 percent of its periods at its limit of 250m (the limit did not change).
The time went to tasks of about 35 s, the size of the warm-up of a new component that the profile measured:

| Pod | Tasks logged | Tasks of 34.6 s or more |
| --- | --- | --- |
| `simulate-worker-79dc989c74-926c7`, from 11:58 to 12:53 UTC | 1,278 | 59, 2,110 s in all |
| `simulate-worker-79dc989c74-crr2p`, from 13:39 to 13:48 UTC | 121 | 13, 454 s in all |

From 12:34 to 12:48 the pool passed 0.04 to 0.09 tasks per second, against 1.0 in the first minutes ([prometheus/burst2k_pool_tasks_per_s.json](data/prometheus/burst2k_pool_tasks_per_s.json)).
The first pod was then evicted at about 13:38:

```text
Status:   Failed
Reason:   Evicted
Message:  Usage of EmptyDir volume "scratch" exceeds the limit "1Gi".
```

([simulate-evicted-pod.txt](data/simulate-evicted-pod.txt), [dsy-workers-events.txt](data/dsy-workers-events.txt)).
Its log went with it, so the counts of the first pod stop at 12:53, when they were read.
The compile pool ran 132 tasks for these 2,000 jobs of one shape.
This session did not find why a component is new to the pod at least 72 times, or what fills the scratch volume to 1 Gi; that is #958.

### `mixed`

Step 6 ran the resized preset of 40 jobs and passed in 2,806 s (46.8 min): `completed: 33`, `failed_expected: 7` (the jobs of the faulty calls), every other class 0 ([reconcile/e2e-mixed-8e92ae.json](data/reconcile/e2e-mixed-8e92ae.json)).
The old preset of 100 jobs took 4,502 s in the exit test and about 100 min in the issue.
The runbook estimates about 30 min of simulate work for the new preset, so the measured time is 56 percent above it.
The simulate pod was throttled in 98 percent of its periods during the step, and the preset uses 4 bundle variants, each a new component for a fresh pod, so warm-ups are part of the difference; this session did not separate them.
The limit of the step, 3,600 s, held with 794 s to spare.

## The reads of an aggregate-only job (#939)

2,000 `GET /v1/tenants/acme/jobs/<id>` reads on the control API, over the 2,000 `succeeded` jobs of `burst-2k` ([read-rate-2000.txt](data/read-rate-2000.txt)):

| In flight | Reads per second before | Reads per second after | Database CPU per read after |
| --- | --- | --- | --- |
| 1 | 43.5 | 542.1 | 0.36 ms |
| 2 | 57.5 | 829.2 | 0.35 ms |
| 4 | 55.0 | 755.0 | 0.40 ms |
| 8 | 53.5 | 684.1 | 0.37 ms |
| 12 | not measured | 602.2 | 0.37 ms |
| 16 | 53.3 (18 answered 429) | 520.6 (no 429) | 0.37 ms |

The rows of 1 and 2 in flight are 600 reads, the others 2,000, as before.
The database pod used 18.7 ms of CPU per read before and 0.37 ms now, and it was throttled in 373 of 376 periods before and in none of the 13 to 40 periods of a run now ([cs-appdb-before-8.txt](data/cs-appdb-before-8.txt), [cs-appdb-after-8.txt](data/cs-appdb-after-8.txt) and the others).
The dispatch pod used 1.06 cores on average and 1.65 at most during the 100,000 reads, under its limit of 2 cores.

The 100,000 reads were made, not extrapolated: the 100,000 job pages of the step 12 run, 12 in flight (the number `dsy-load aggregate` uses), in 183.9 s, 543.7 reads per second, every answer 200 ([read-rate-100k.txt](data/read-rate-100k.txt)).
Those jobs were cancelled and not `succeeded`, so a read returns fewer events than the page of a finished job; the reads of the `succeeded` jobs run at the same rate in the table above.
An aggregate-only job over 100,000 finished jobs was not run, because the `ci` simulate pool finishes about one job per second and 100,000 finished jobs would take more than a day.
The estimate that `dsy-load aggregate` prints agrees: `100000 results take about 3.0 min`.

## `aggregate` over 2,000 jobs (#946)

```text
$ just load-test aggregate r2k
read 2000 jobs in 3.60 s with at most 12 in flight: 555.8 reads/s, so 100000 results take about 3.0 min
aggregate job 6e6040ba-2b22-5fd9-a79f-97e71aee2574 accepted: 2000 jobs, index d41f332c5d1c76e250473ceef4962bb5fe6e48870b25df9a7aa26f67a5a3b128
$ just load-test aggregate r2k
read 2000 jobs in 3.56 s with at most 12 in flight: 562.1 reads/s, so 100000 results take about 3.0 min
aggregate job 6e6040ba-2b22-5fd9-a79f-97e71aee2574 duplicate: 2000 jobs, index d41f332c5d1c76e250473ceef4962bb5fe6e48870b25df9a7aa26f67a5a3b128
```

Both runs exit 0 ([aggregate_r2k_1.txt](data/aggregate_r2k_1.txt), [aggregate_r2k_2.txt](data/aggregate_r2k_2.txt), [timings.txt](data/timings.txt)), and the same 2,000 jobs read directly at 16 in flight gave no refusal, where the issue saw 23 and the profile 18.

## The observation after a pause (#947)

The ledger of the step 7 run ([pause-resume-ledger.jsonl](data/pause-resume-ledger.jsonl)):

```text
14:38:24.26  control      pause   job 99551007-...  counts applied 0, requested 1, noop 0, refused 0
14:38:44.33  observation batch   {"paused": 1}
14:39:24.28  control      resume  job 99551007-...  counts applied 0, requested 1, noop 0, refused 0
14:39:24.28  observation batch   {"resume-pending": 1}
14:43:36.43  observation job     status succeeded
```

The observation after the pause now holds a count at `paused`, 20 s after the request, where it read `{"running": 1}` at the same instant before.
The control lines still read `applied: 0`, because a pause and a resume are signals; that is unchanged and was not part of #947.
The Grafana panel and the Temporal timeline of the job agree ([obs/paused-jobs-step-7.png](obs/paused-jobs-step-7.png), [obs/temporal-pause-resume-job.png](obs/temporal-pause-resume-job.png)).

## The thirteen steps of the cluster module

One pytest run of the whole module, `3 failed, 10 passed in 4737.54s` ([pytest.txt](data/pytest.txt), [junit.xml](data/junit.xml)):

| Step | Result | Time | Time in the single run before | Note |
| --- | --- | --- | --- | --- |
| 1 | pass | 1.6 s | 1 s | |
| 2 | pass | 22.6 s | 21 s | |
| 3 | pass | 3.5 s | 4 s | |
| 4 | fail | 85.9 s | 193 s | `reconcile --wait` refused: `127.0.0.1:18081 is not ready` |
| 5 | pass | 33.6 s | 42 s | |
| 6 | pass | 2,806 s | 4,502 s | the resized `mixed` of 40 jobs |
| 7 | pass | 342.8 s | 355 s | the ledger shows `paused` |
| 8 | pass | 10.9 s | 11 s | |
| 9 | pass | 116.0 s | 145 s | |
| 10 | fail | 16.0 s | 435 s | the depth never reached 1,500, it fell from 940 to 741 |
| 11 | pass | 0.2 s | 0.3 s | |
| 12 | pass | 1,292 s | 3,085 s | `accepted 100000 in 267.41525 s` |
| 13 | fail | 5.4 s | 478 s | `reconcile` refused: `127.0.0.1:18081 is not ready` |

The ten steps that passed both times took 4,630 s now and 8,166 s before.
The module as a whole is not comparable, because the three failed steps ended early.

### The three failed steps

Each failure started at a burst of one refusal of the application database, and `appdb` logged 580 of them ([appdb-connection-slot-refusals-by-minute.txt](data/appdb-connection-slot-refusals-by-minute.txt)):

```text
FATAL:  remaining connection slots are reserved for roles with the SUPERUSER attribute
```

| Step | Minutes with refusals | Count |
| --- | --- | --- |
| 4 | 13:49 and 13:50 | 41 and 20 |
| 10 | 14:44 to 14:48 | 72, 15, 128, 145 and 151 |
| 13 | 15:07 | 4, and the dispatch API logged `not ready: connection failed ... remaining connection slots` ([dispatch-not-ready.txt](data/dispatch-not-ready.txt)) |

The database starts with `max_connections=25`, and `pg_stat_activity` after the run held 12 idle connections of `dispatch_reader`, 2 of `admission` and 1 of `dispatch_dispatch` ([pg-connections.txt](data/pg-connections.txt)).
The pool of idle reader connections is new with #955 and was not there when all 13 steps passed, so it is the likely cause, but this session did not run the module on the commit before #955 to prove it.
It is filed as #957, with the failing steps left as they ended and not patched.
The three steps leave their jobs behind when they fail, so the cluster held 1,000 running workflows and 3,869 completed ones at the end ([obs/temporal-workflows-after-session.png](obs/temporal-workflows-after-session.png)), and `just nuke` removed them.

## Phase timings

Epochs and the driver are in [phases.txt](data/phases.txt), [timings.txt](data/timings.txt) and [tools/driver.sh](tools/driver.sh).

| Phase | Time |
| --- | --- |
| `just up` | 54 s |
| `scripts/tilt/run.sh ci`, images cached | 237 s |
| `just cluster-verify` and `just smoke` | 19 s and 75 s |
| `burst-2k`: the call, then `reconcile --wait` | 20 s and 6,577 s (1 h 49 min 37 s) |
| `aggregate` twice over the 2,000 jobs | 4.8 s and 4.7 s |
| Reads at 1, 2, 4, 8, 12 and 16 in flight | 17 s in all |
| The cluster module, 13 steps | 4,738 s (1 h 18 min 58 s) |
| 100,000 reads of the job pages | 184 s |
| Cluster left up for the evidence export and the screenshots | 796 s |
| `just nuke` | 12 s |
| Cluster lock held, `flock` taken to released | 12,741 s (3 h 32 min) |

## Peak memory, CPU and disk

570 samples, every 20 s from before `just up` to after `just nuke` ([samples.tsv](data/samples.tsv)).

| Resource | Figure |
| --- | --- |
| `MemAvailable` before `just up` | 17,725,208 kB |
| `MemAvailable` minimum | 11,720,192 kB at 14:54:19 UTC (the cancel of the 100,000 jobs), so the cluster and the other sessions of the host took at most 6.0 GB beyond the start |
| Node container memory (`docker stats`, sum of the `dsy-*` containers), peak | 7,563 MiB at 15:16:21 UTC, during the browser checks after the runs |
| Node container CPU, sum, peak | 466 percent of one core at 12:00:07 UTC, during the first deploy |
| Load average over one minute | maximum 12.95, mean 2.46 |
| Local Docker volumes, `docker system df` | 6.00 GB at the start, 21.12 GB at the peak (13:37 UTC), 6.00 GB after `just nuke` |
| Images and build cache | images 101.4 GB to 103.3 GB, build cache 85.66 GB to 84.77 GB |
| Host disk used (`df /`) | 375.08 GB before, 392.91 GB at the peak, 374.29 GB after `just nuke`, which is 0.8 GB less than before |

The pod limits of the session are in [limits-deploy.txt](data/limits-deploy.txt): dispatch 2 cores (500m before), `appdb` 2 cores, simulate worker 250m (unchanged).
`kubectl top` is not available, because the cluster has no metrics API.

## Screenshots

Taken with `chrome-devtools-axi` on an isolated debug browser, at 1600 px wide, with the time range of each run set in the URL ([tools/shots.sh](tools/shots.sh)).
Dashboards taller than 3,600 px are cut at that height.

| File | Shows |
| --- | --- |
| [characterization-whole-session.png](obs/characterization-whole-session.png) | the `characterization` dashboard from 13:48 UTC to the end of the session: the cluster module and the reads |
| [characterization-burst-2k.png](obs/characterization-burst-2k.png) | the same dashboard from 11:58 to 13:48, the `burst-2k` drain |
| [workers-burst-2k.png](obs/workers-burst-2k.png) | the `workers` dashboard over the same range: the attempt duration by pool, with the stretches of tasks of 35 s |
| [characterization-step-6-mixed.png](obs/characterization-step-6-mixed.png) | the `characterization` dashboard from 13:51 to 14:38, the `mixed` run |
| [paused-jobs-step-7.png](obs/paused-jobs-step-7.png) | the `paused-jobs` dashboard from 14:37:54 to 14:44, the pause of step 7 |
| [characterization-step-12-call-100k.png](obs/characterization-step-12-call-100k.png) | the `characterization` dashboard from 14:46 to 15:07:30, step 12 |
| [intake-admission-step-12-call-100k.png](obs/intake-admission-step-12-call-100k.png) | the `intake-admission` dashboard over the same range |
| [cluster-health-whole-session.png](obs/cluster-health-whole-session.png) | the `cluster-health` dashboard over the whole session |
| [temporal-pause-resume-job.png](obs/temporal-pause-resume-job.png) | the Temporal timeline of the step 7 job: `COMPLETED`, result `succeeded`, the `pause` and `resume` signals between the two `run_task` activities |
| [temporal-workflows-after-session.png](obs/temporal-workflows-after-session.png) | the Temporal workflow list after the module: 4,869 workflows, 1,000 running and 3,869 completed |

## What was not done

- No fix was made and no instrumented copy of a pod was run, so the per-stage split of the submit call is not re-measured, and what is next in the 267 s is not known.
- `burst-2k` ran once, on a fresh cluster, so its 6,577 s holds a cold cache and an eviction and does not say what a warm run takes now; #958 holds the open question.
- The module ran once.
  The three failed steps were not run again, because a second run on the same cluster would start from the 1,000 workflows they left.
- The aggregate-only job over 100,000 finished jobs was not run, see [the reads](#the-reads-of-an-aggregate-only-job-939).
- The Pyroscope flame graph of the dispatch API was not repeated.

## Data

| Path | Holds |
| --- | --- |
| [data/](data/) | the timings, the pytest log and JUnit file, the read rates, the CPU counters of the database pod, the samples, `docker system df` and `df` before, at the peak and after the teardown, the pod limits, the database and dispatch logs that show the refusals, and the `reconcile.json` of the runs |
| [data/prometheus/](data/prometheus/) | the range queries of the session, `<window>_<series>.json`, with the PromQL, the range and the step in each file: CPU and CFS throttling of the dispatch, simulate and database pods, and the tasks per second of each pool |
| [data/pytest.txt](data/pytest.txt) | the pytest log, with the line `api:` of `calibrate --api` read as `cluster:`, because the secret scanner takes it for a key; nothing else of the output is changed |
| [tools/](tools/) | the driver of the session, the query script and the screenshot script, with the local paths replaced by placeholders |
| [obs/](obs/) | the screenshots |
