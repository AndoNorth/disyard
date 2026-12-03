# Re-measurement after the module cache cap and the reader pool budget

One cluster session on 2026-12-02 and 2026-12-03 (`DSY_OBS=on`, preset `ci`, commit `6de77d43` of `main`) measured again what [the previous re-measurement](../rerun/README.md) measured at `197b51cb`.
The new commit holds the two changes that came out of that session: the simulate module cache capped at 512 MiB (#960, for #958) and the reader pool of the dispatch API with 4 idle connections and `max_connections=100` on `appdb` (#961, for #957).
The session changed no product code and ran no instrumented copy of a pod.
It is the same host class as before (AMD Ryzen 5 7500F, 8 logical CPUs in WSL2, MemTotal 20,002 MiB), shared with other agent sessions, and the same driver ([tools/driver.sh](tools/driver.sh)) plus two samplers that are new: the connections of `appdb` by login every 10 s, and the pod evictions and the scratch volume of the simulate pod every 20 s.
Every figure is one measurement of that one session.
Three later changes on `main` are not in the measurement: #962 (a compile that lost the cache race takes the winner's component), #963 (the `burst-2k` and `mixed` presets resized) and #964 (one statement per object when a chunk links its objects).
The figures here are therefore the baseline for them.
They were measured in [rerun-962-970/](../rerun-962-970/README.md).

## Result in short

| Finding | Before (`197b51cb`) | After (`6de77d43`) | The target | Verdict |
| --- | --- | --- | --- | --- |
| #957: steps 4, 10 and 13 on `appdb` connection slots | all three failed, 580 refusals | all three passed, 0 refusals, peak of 15 of 100 connections | pass, no refusal | met |
| #958: pod eviction at 1 Gi of scratch | the simulate pod was evicted at about 13:38 | no eviction, scratch peak 541 MiB of 1 GiB, emptied 3 times | no eviction | met |
| #958: `burst-2k` drain | 6,577 s (110 min) | 6,470 s (108 min) | about 32 min (1,920 s) | not met, 3.4 times the estimate |
| #945: `mixed` | 2,806 s (46.8 min) | 2,279 s (38.0 min) | about 30 min | better, 27 percent above the estimate, not met |
| #944: the 100,000-entry call | accepted in 267.4 s (374 entries per second) | accepted in 306.5 s (326 entries per second) | about 175 s | 15 percent slower than before, target not met |
| #939: 100,000 reads | 183.9 s (543.7 reads per second) | 193.7 s (516.2 reads per second), every answer 200 | under 30 min | gain held, but see [the cost of the reads](#the-reads) |
| The 13 steps of the cluster module | 3 failed, 10 passed in 4,738 s | 13 passed in 5,786 s | 13 passed | met |

One new finding came out of the module: the admission pod crashed once, see [the admission crash](#the-admission-crash), filed as #965.
One cost of the fix for #957 is filed as #966: the database pod spends about five times the CPU on the reads.

## The thirteen steps of the cluster module

One pytest run of the whole module, `13 passed in 5786.05s (1:36:26)` ([pytest.txt](data/pytest.txt), [junit.xml](data/junit.xml)):

| Step | Before | Time before | After | Time after | Note |
| --- | --- | --- | --- | --- | --- |
| 1 | pass | 1.6 s | pass | 1.6 s | |
| 2 | pass | 22.6 s | pass | 22.8 s | |
| 3 | pass | 3.5 s | pass | 3.6 s | |
| 4 | fail | 85.9 s | pass | 264.0 s | `unpublished jobs reached 0 131 s after the last answer` |
| 5 | pass | 33.6 s | pass | 32.8 s | |
| 6 | pass | 2,806 s | pass | 2,279 s | the resized `mixed` of 40 jobs |
| 7 | pass | 342.8 s | pass | 343.2 s | the ledger shows `paused` |
| 8 | pass | 10.9 s | pass | 10.8 s | |
| 9 | pass | 116.0 s | pass | 108.5 s | |
| 10 | fail | 16.0 s | pass | 450.4 s | the depth held for two minutes |
| 11 | pass | 0.2 s | pass | 0.07 s | |
| 12 | pass | 1,292 s | pass | 2,019 s | `accepted 100000 in 306.523881 s` |
| 13 | fail | 5.4 s | pass | 249.4 s | the resume resolved the unknown entries |

The ten steps that passed both times took 4,822 s now and 4,630 s before.
The module as a whole is not comparable with the one before, because the three failed steps ended early there.
The three steps that failed now run to their end: 264.0 s, 450.4 s and 249.4 s, against 193 s, 435 s and 478 s in the single run that passed all 13 before the fixes.

The reconcile of each run is in [reconcile/](data/reconcile/): every class but the expected ones is 0, with `lost: 0`, `duplicated: 0` and `unknown: 0` after the resume of step 13.
The `mixed` run ended with `completed: 28`, `failed_expected: 7` and `stopped_expected: 5`, where the run before had `completed: 33`, `failed_expected: 7`.
The 28 and the 5 add up to the 33 that ended `completed` before, so 5 jobs that finished before a cancel arrived now end `stopped`; this session did not find out why.

## The connection slots (#957)

`appdb` started with `max_connections=100` ([pg-max-connections.txt](data/pg-max-connections.txt)), where it had 25 before.
Its log holds no line `remaining connection slots are reserved for roles with the SUPERUSER attribute`, where it held 580 before ([appdb-refusal-count.txt](data/appdb-refusal-count.txt), [appdb-connection-slot-refusals-by-minute.txt](data/appdb-connection-slot-refusals-by-minute.txt), which is empty).
The dispatch API logged no `not ready`.

`pg_stat_activity` was read every 10 s from before `burst-2k` to the end of the 100,000 reads, 1,275 samples ([pg-connections.tsv](data/pg-connections.tsv), [pg-connections-total.tsv](data/pg-connections-total.tsv), [obs/appdb-connections.svg](obs/appdb-connections.svg)).
One of the connections is the sampler's own query.

| Window | Peak of client connections | Mean |
| --- | --- | --- |
| `burst-2k` drain | 12 | 4.4 |
| Step 4 | 10 | 6.6 |
| Step 10 | 12 | 6.1 |
| Step 12 | 14 | 5.8 |
| Step 13 | 14 | 10.3 |
| The 100,000 reads, 12 in flight | 15 | 10.1 |
| The whole session | 15 | |

| Login | Peak |
| --- | --- |
| `dispatch_reader` | 8 |
| `workflow_worker_workflow` | 7 |
| `workflow_worker_artifacts` | 6 |
| `dispatch_dispatch` | 3 |
| `admission`, `dispatch_artifacts`, `dispatch_control` | 2 each |
| `postgres` (the sampler), `state_inputs`, `workflow_worker_reaper` | 1 each |

The previous session left 12 idle connections of `dispatch_reader` after its run, out of 25.
The peak of 8 now is with 12 reads in flight, so the pool no longer holds one connection per request in flight.
A peak of 15 would have fit in 25 slots as well, so this session cannot tell the raise of the slots from the smaller pool, because it ran neither change alone.
The headroom at the peak is 85 connections.

## The simulate pool (#958)

### `burst-2k`

The call of 2,000 entries was accepted in 21.8 s.
`reconcile --wait` then ended 6,470 s after the call, with `completed: 2000` and every other class 0 ([reconcile/r2k.json](data/reconcile/r2k.json)).
The estimate of the runbook is about 32 min, so the drain took 3.4 times as long, and 6,577 s before is 3.4 times as well.
As before, this was the first run on a fresh cluster.

No pod was evicted: [pods-final.txt](data/pods-final.txt) and [events-final.txt](data/events-final.txt) hold no `Evicted` pod and no eviction event, and the sampler counted 0 evicted pods in all 583 samples.
The scratch volume of the simulate pod ([samples.tsv](data/samples.tsv), column `simulate_scratch_mib`) rose in steps to 541 MiB at 23:10:38 UTC and then fell, 3 times by more than 100 MiB, which is the cache being emptied at its budget of 512 MiB; the limit is 1 GiB.
Before, the volume filled to 1 GiB and the pod was evicted at about 13:38 UTC after 100 minutes.

The cap did not shorten the drain.
The simulate log ([simulate-task-ended.tsv](data/simulate-task-ended.tsv), [simulate-task-stats.txt](data/simulate-task-stats.txt)) holds the 2,000 task ends of the drain, with a median of 1.0 s, and 120 tasks of 34.6 s or more, 4,404 s of the 6,470 s in all, which is 68 percent:

| | Tasks of 34.6 s or more | Time in them |
| --- | --- | --- |
| Before, two pods (the first pod's log went with the eviction at 12:53) | 59 and 13 | 2,110 s and 454 s |
| After, one pod, the whole drain | 120 of 2,000 | 4,404 s |

The two rows are not comparable in count, because the log before is partial, but the pattern is the same: the pool does 1 task per second when it is busy ([prometheus/burst2k_pool_tasks_per_s.json](data/prometheus/burst2k_pool_tasks_per_s.json), 0.99 at most) and loses most of its time to tasks of about 35 s, the size of the warm-up of a component that is new to the pod.
The simulate pod was CFS throttled in 92 percent of its periods on average, at its limit of 250m.
This session did not find why a component is new to the pod 120 times for 2,000 jobs, and the cap, which empties the cache and with it the markers of the components that were warm, may add some of them back.
Both are open for #958.

### `mixed`

Step 6 ran the preset of 40 jobs and passed in 2,279 s (38.0 min), against 2,806 s before.
The estimate is about 30 min (1,800 s), so the step took 27 percent more, where it took 56 percent more before.
The simulate pod was throttled in 96 percent of its periods during the step.
The simulate log holds 30 task ends in the window, with a median of 65 s and a longest of 194 s, so the step runs real long tasks and not only warm-ups.
The limit of the step, 3,600 s, held with 1,321 s to spare.

## The 100,000-entry call (#944)

| | Before | After |
| --- | --- | --- |
| Call | 267.4 s | 306.5 s |
| Entries per second | 374 | 326 |
| Step 12 as a whole | 1,292 s | 2,019 s |
| Cancel and `reconcile --wait` of the jobs, the rest of the step | 1,025 s | 1,713 s |
| Dispatch pod CPU during the call, mean (max) | 0.63 (0.78) cores, 0 percent throttled | 0.60 (0.71) cores, 0 percent throttled |
| Database pod CPU during the call, mean (max) | 0.66 (0.84) cores, 0.1 percent throttled | 0.68 (0.84) cores, 0 percent throttled |

The call took 15 percent longer than before, with the same CPU on the dispatch pod and the database pod and no throttling, so the extra time was not spent on CPU of those two pods.
The load average of the host peaked at 10.84 on 8 logical CPUs and the host is shared, so this session cannot say whether the 15 percent is the host or the commit; it did not repeat the call.
The target of about 175 s is not met.
Step 12 took 1.6 times as long, and the rest of it, the cancel and the reconcile of 100,000 jobs, took 1.7 times as long; the admission pod crashed 664 s into the step, inside that part, see below.
The series are in [prometheus/call100k_*](data/prometheus/) and [prometheus/step12_*](data/prometheus/).

## The reads

2,000 `GET /v1/tenants/acme/jobs/<id>` reads on the control API over the 2,000 `succeeded` jobs of `burst-2k` ([read-rate-2000.txt](data/read-rate-2000.txt)):

| In flight | Reads per second before | Reads per second after | Database CPU per read before | After |
| --- | --- | --- | --- | --- |
| 1 | 542.1 | 551.1 | 0.36 ms | 0.40 ms |
| 2 | 829.2 | 839.3 | 0.35 ms | 0.39 ms |
| 4 | 755.0 | 771.8 | 0.40 ms | 0.39 ms |
| 8 | 684.1 | 567.4 | 0.37 ms | 1.49 ms |
| 12 | 602.2 | 574.7 | 0.37 ms | 1.57 ms |
| 16 | 520.6 | 540.1 | 0.37 ms | 1.50 ms |

The rows of 1 and 2 in flight are 600 reads, the others 2,000.
No read was refused at 16 in flight.
The CPU per read is the difference of `cpu.stat` of the `appdb` cgroup read before and after each run ([cs-appdb-before-8.txt](data/cs-appdb-before-8.txt), [cs-appdb-after-8.txt](data/cs-appdb-after-8.txt) and the others).

The 100,000 reads were made, not extrapolated: the 100,000 job pages of the step 12 run, 12 in flight, in 193.7 s, 516.2 reads per second, every answer 200 ([read-rate-100k.txt](data/read-rate-100k.txt)), against 183.9 s before.
The read speed gain of the earlier fixes survived, and the 100,000 reads are 3.2 minutes, against 28 to 37.5 minutes before them.

The cost is on the database pod.
During the 100,000 reads `appdb` used 1.05 cores on average (1.22 at most) of its 2, and 0.22 (0.34 at most) before, which is 2.0 ms of CPU per read against 0.4 ms, and it was throttled in 0.4 percent of its periods on average (1.5 percent at most).
The dispatch pod used 0.86 cores on average (1.40 at most), against 1.06 (1.65) before.
Up to 4 in flight, the number of idle connections of the pool, the CPU per read is as before, and above it is four times higher.
The cause is not tested: a read above the idle count may open and close a connection.
This is filed as #966.

## `aggregate` over 2,000 jobs (#946)

```text
$ just load-test aggregate r2k
read 2000 jobs in 3.77 s with at most 12 in flight: 530.1 reads/s, so 100000 results take about 3.1 min
aggregate job 6e6040ba-2b22-5fd9-a79f-97e71aee2574 accepted: 2000 jobs, index f331ba622fef70162ae93faffde8ae7125b9c0cfbc25ba42668950a10b113417
$ just load-test aggregate r2k
read 2000 jobs in 3.44 s with at most 12 in flight: 581.0 reads/s, so 100000 results take about 2.9 min
aggregate job 6e6040ba-2b22-5fd9-a79f-97e71aee2574 duplicate: 2000 jobs, index f331ba622fef70162ae93faffde8ae7125b9c0cfbc25ba42668950a10b113417
```

Both runs exit 0 ([aggregate_r2k_1.txt](data/aggregate_r2k_1.txt), [aggregate_r2k_2.txt](data/aggregate_r2k_2.txt)).
The index differs from the one before because the 2,000 jobs are another run's.

## The observation after a pause (#947)

The ledger of the step 7 run ([pause-resume-ledger.jsonl](data/pause-resume-ledger.jsonl)):

```text
00:17:42.28  control      pause   job 86201a8f-...  counts applied 0, requested 1, noop 0, refused 0
00:18:02.35  observation batch   {"paused": 1}
00:18:42.29  control      resume  job 86201a8f-...  counts applied 0, requested 1, noop 0, refused 0
00:18:42.29  observation batch   {"resume-pending": 1}
00:22:54.79  observation job     status succeeded
```

The observation reads `paused` 20 s after the pause, as before.
The Grafana panel and the Temporal timeline of the job agree ([obs/paused-jobs-step-7.png](obs/paused-jobs-step-7.png), [obs/temporal-pause-resume-job.png](obs/temporal-pause-resume-job.png)).

## The admission crash

The admission pod restarted once, at 00:43:27 UTC, 664 s into step 12 and about 64 min after the pod started at the end of step 5:

```text
$ kubectl -n dsy-control get pod admission-779d67dd6d-bvt8v -o jsonpath='{.status.containerStatuses[0].lastState}'
{"terminated":{"exitCode":139,"finishedAt":"2026-12-03T00:43:27Z","reason":"Error","startedAt":"2026-12-02T23:39:05Z"}}
```

The kernel log of the host has the crash in the AMQP client extension:

```text
python[3587234]: segfault at 278 ip 00007ab5768795d4 sp 00007ffc3503dc60 error 4 in cproton_ffi.abi3.so[7ab576867000+71000] likely on CPU 4 (core 2, socket 0)
```

([admission-segfault-dmesg.txt](data/admission-segfault-dmesg.txt), [admission-previous.log.tail](data/admission-previous.log.tail), [pods-final.txt](data/pods-final.txt)).
The last log line of the dead container is a normal `claimed job`, and the pod came back at once.
The run lost no job: every step passed and the Temporal list at the end holds 11,376 workflows, all `COMPLETED`, with 0 failures and 0 running ([obs/temporal-workflows-after-session.png](obs/temporal-workflows-after-session.png)), where the session before ended with 1,000 running.
The previous session did not record the restart counts of its pods, so this is not known to be new since `197b51cb`.
It is filed as #965.

## Phase timings

Epochs and the driver are in [phases.txt](data/phases.txt), [timings.txt](data/timings.txt) and [tools/driver.sh](tools/driver.sh).

| Phase | Before | After |
| --- | --- | --- |
| `just up` | 54 s | 56 s |
| `scripts/tilt/run.sh ci`, images cached | 237 s | 227 s |
| `just cluster-verify` and `just smoke` | 19 s and 75 s | 17 s and 75 s |
| `burst-2k`: the call, then `reconcile --wait` | 20 s and 6,577 s | 22 s and 6,471 s (1 h 47 min 51 s) |
| `aggregate` twice over the 2,000 jobs | 4.8 s and 4.7 s | 5.1 s and 4.5 s |
| Reads at 1, 2, 4, 8, 12 and 16 in flight | 17 s in all | 18 s in all |
| The cluster module, 13 steps | 4,738 s (3 failed) | 5,787 s (1 h 36 min 27 s, all passed) |
| 100,000 reads of the job pages | 184 s | 194 s |
| Cluster left up for the evidence export and the screenshots | 796 s | 460 s |
| `just nuke` | 12 s | 13 s |
| Cluster lock held, `flock` taken to released | 12,741 s (3 h 32 min) | 13,353 s (3 h 43 min) |

## Peak memory, CPU and disk

583 samples, every 20 s from before `just up` to after `just nuke` ([samples.tsv](data/samples.tsv)).

| Resource | Before | After |
| --- | --- | --- |
| `MemAvailable` before `just up` | 17,725,208 kB | 17,629,508 kB |
| `MemAvailable` minimum | 11,720,192 kB, so at most 6.0 GB taken | 11,326,696 kB at 23:07:55 UTC (the `burst-2k` drain), so at most 6.3 GB taken |
| Node container memory (`docker stats`, sum of the `dsy-*` containers), peak | 7,563 MiB | 8,217 MiB at 01:07:24 UTC (step 13) |
| Node container CPU, sum, peak | 466 percent of one core | 461 percent at 21:49:53 UTC, during the first deploy |
| Load average over one minute | maximum 12.95, mean 2.46 | maximum 10.84, mean 3.14 |
| Local Docker volumes, `docker system df` | 6.00 GB, peak 21.12 GB, 6.00 GB after `just nuke` | 6.00 GB, peak 20.85 GB, 6.00 GB after `just nuke` |
| Images and build cache | images 101.4 GB to 103.3 GB, build cache 85.66 GB to 84.77 GB | images 103.3 GB to 105.2 GB, build cache 84.77 GB to 86.65 GB |
| Host disk used (`df /`) | 375.08 GB before, 392.91 GB at the peak, 374.29 GB after | 375.22 GB before, 397.53 GB at the peak (01:18:58 UTC), 378.05 GB after |

The host disk is 2.8 GB higher after `just nuke` than before, while the images grew by 1.9 GB and the build cache by 1.9 GB over the session; the local volumes (14.85 GB at the peak) went back to 6.00 GB.
Pod evictions: 0 in every sample.
The pod limits of the session are in [limits-deploy.txt](data/limits-deploy.txt) and are the same as before: dispatch 2 cores, `appdb` 2 cores, simulate worker 250m.
`kubectl top` is not available, because the cluster has no metrics API.

## Screenshots

Taken with `chrome-devtools-axi` on an isolated debug browser from `browser-cdp`, at 1600 px wide, with the time range of each run set in the URL ([tools/shots.sh](tools/shots.sh)).
Dashboards taller than 3,600 px are cut at that height.

| File | Shows |
| --- | --- |
| [characterization-whole-session.png](obs/characterization-whole-session.png) | the `characterization` dashboard over the whole session |
| [characterization-burst-2k.png](obs/characterization-burst-2k.png) | the same dashboard over the `burst-2k` drain |
| [workers-burst-2k.png](obs/workers-burst-2k.png) | the `workers` dashboard over the same range: the attempt duration by pool |
| [characterization-step-6-mixed.png](obs/characterization-step-6-mixed.png) | the `characterization` dashboard over step 6, the `mixed` run |
| [paused-jobs-step-7.png](obs/paused-jobs-step-7.png) | the `paused-jobs` dashboard over step 7 |
| [characterization-step-12-call-100k.png](obs/characterization-step-12-call-100k.png) | the `characterization` dashboard over step 12 |
| [intake-admission-step-12-call-100k.png](obs/intake-admission-step-12-call-100k.png) | the `intake-admission` dashboard over step 12 |
| [cluster-health-whole-session.png](obs/cluster-health-whole-session.png) | the `cluster-health` dashboard over the whole session |
| [stack-health-reads-100k.png](obs/stack-health-reads-100k.png) | the `stack-health` dashboard over the 100,000 reads |
| [temporal-pause-resume-job.png](obs/temporal-pause-resume-job.png) | the Temporal timeline of the step 7 job: `COMPLETED`, result `succeeded`, the `pause` and `resume` signals between the two `run_task` activities |
| [temporal-workflows-after-session.png](obs/temporal-workflows-after-session.png) | the Temporal workflow list after the module: 11,376 workflows, all `COMPLETED`, 0 failures |
| [appdb-connections.svg](obs/appdb-connections.svg) | the client connections of `appdb` over the session, with `max_connections` |

## What was not done

- No fix was made, so the 35 s tasks of the simulate pool, the 307 s of the 100,000-entry call and the CPU of the reads are measured and not explained.
- `burst-2k` ran once, on a fresh cluster, so it does not say what a warm run takes now.
- The module ran once, and the call of 100,000 entries was not repeated, so the 15 percent against the session before is one pair of measurements on a shared host.
- The aggregate-only job over 100,000 finished jobs was not run, because the `ci` simulate pool finishes about one job per second.
- The Pyroscope flame graph of the dispatch API was not repeated, and the compile pool's task count for the 2,000 jobs was not read.

## Data

| Path | Holds |
| --- | --- |
| [data/](data/) | the timings, the pytest log and JUnit file, the read rates, the CPU counters of the database pod, the samples, the `appdb` connections by login, `docker system df` and `df` before, at the peak and after the teardown, the pod limits and the pods and events at the end, the simulate task ends, the admission crash evidence and the `reconcile.json` of the runs |
| [data/prometheus/](data/prometheus/) | the range queries of the session, `<window>_<series>.json`, with the PromQL, the range and the step in each file |
| [data/pytest.txt](data/pytest.txt) | the pytest log, with the line `api:` of `calibrate --api` read as `cluster:`, because the secret scanner takes it for a key, and the local paths replaced by placeholders |
| [tools/](tools/) | the driver of the session, the query script (`prom.py.txt`), the connection chart script (`pgchart.py.txt`) and the screenshot script, with the local paths replaced by placeholders; the two Python scripts carry a `.txt` suffix so that pytest does not collect them |
| [obs/](obs/) | the screenshots and the connection chart |
