# Re-measurement after the lost-race compile, the batched submit and the reader pool queue

One cluster session on 2026-12-03 (`DSY_OBS=on`, preset `ci`, commit `8ea4e18a` of `main`) measured again what [the previous re-measurement](../rerun-960-961/README.md) measured at `6de77d43`.
The new commit holds the fixes that came out of that session and its issues: a compile that lost the cache race takes the winner's component (#962), one statement per object when a chunk links its objects (#964), one insert for the rows of a chunk and one read of each event schema (#969), the admission pod releasing proton deliveries in the container thread with `faulthandler` armed (#968), and a reader pool that holds 4 connections in total and queues the reads above that (#970).
The session changed no product code and ran no instrumented copy of a pod.
It is the same host class as before (AMD Ryzen 5 7500F, 8 logical CPUs in WSL2, MemTotal 20,002 MiB), shared with other agent sessions, and the same driver as before ([tools/driver.sh](tools/driver.sh)) with three additions: a sampler of the restart count of every pod every 30 s, a scratch copy of the `burst-2k` preset at its original 2,000 jobs, and the pytest output stamped with the epoch of each line.
Every figure is one measurement of that one session.
The preset files in the repository were not changed: `burst-2k` is 500 jobs there and `mixed` is 20 jobs, and this session ran `burst-2k` from a scratch copy with `jobs: 2000` ([data/burst-2k-jobs.txt](data/burst-2k-jobs.txt)) so that the drain is comparable with the 6,470 s of the session before.

## Result in short

| Finding | Before (`6de77d43`) | After (`8ea4e18a`) | The target | Verdict |
| --- | --- | --- | --- | --- |
| #958: `burst-2k` drain, 2,000 jobs | 6,470 s (108 min) | 2,337 s (39 min) | about 1,920 s (32 min) | 2.8 times faster, 22 percent above the estimate, not met |
| #958: tasks of 34.6 s or more in the drain | 120 of 2,000, 4,404 s in them | 1 of 2,000, 45 s in it | none | met |
| #958: pod eviction, scratch volume | no eviction, scratch peak 541 MiB, emptied 3 times | no eviction, scratch peak 67 MiB, never emptied | no eviction | met |
| #944: the 100,000-entry call | 306.5 s (326 entries per second) | 162.4 s (616 entries per second) | about 175 s | met |
| #966: `appdb` CPU per read, 2,000 reads at 8, 12 and 16 in flight | 1.49, 1.57 and 1.50 ms | 0.42, 0.47 and 0.45 ms | about 0.4 ms | met |
| #966: `appdb` CPU per read, 100,000 reads | 2.03 ms | 0.43 ms in a repeat pass on a quiet cluster, 1.03 ms in the pass of the module | about 0.4 ms | met on the quiet pass, see [the reads](#the-reads) |
| #939: 100,000 reads | 193.7 s (516.2 reads per second) | 170.2 s (587.7 reads per second), every answer 200 | under 30 min | held |
| #945: `mixed` at its current 20 jobs | 2,279 s for 40 jobs | 1,045 s for 20 jobs (17.4 min) | about 30 min | met |
| #965: restarts of the admission pod | 1 restart (SIGSEGV) | 0 in the module and the reads, 1 caused by a probe of this session at the end | no restart | see [the admission pod](#the-admission-pod) |
| The 13 steps of the cluster module | 13 passed in 5,786 s | 13 passed in 4,413 s | 13 passed | met |

## The thirteen steps of the cluster module

One pytest run of the whole module, `13 passed in 4412.94s (1:13:32)` ([pytest.txt](data/pytest.txt), [pytest-stamped.txt](data/pytest-stamped.txt), [junit.xml](data/junit.xml)):

| Step | Time before | Time after | Note |
| --- | --- | --- | --- |
| 1 | 1.6 s | 2.1 s | |
| 2 | 22.8 s | 22.5 s | |
| 3 | 3.6 s | 3.7 s | |
| 4 | 264.0 s | 216.9 s | |
| 5 | 32.8 s | 19.2 s | |
| 6 | 2,279 s | 1,045 s | the `mixed` preset, 20 jobs now and 40 jobs before |
| 7 | 343.2 s | 373.5 s | the ledger shows `paused` |
| 8 | 10.8 s | 11.0 s | |
| 9 | 108.5 s | 110.8 s | |
| 10 | 450.4 s | 441.5 s | |
| 11 | 0.07 s | 0.2 s | |
| 12 | 2,019 s | 1,946.5 s | `accepted 100000 in 162.430394 s` |
| 13 | 249.4 s | 219.6 s | |

The module took 1,373 s less than before, of which 1,234 s are step 6, which has half the jobs now.
The ten steps other than 6, 12 and 13 took 1,201 s now and 1,238 s before.

The reconcile of each run is in [data/reconcile/](data/reconcile/): `lost: 0`, `duplicated: 0` and `unknown: 0` in all nine, and every class but the expected ones is 0.
The `mixed` run ended with `completed: 14`, `failed_expected: 3` and `stopped_expected: 3` of 20 jobs.
The 100,000-entry run ended with `completed: 569` and `stopped_expected: 99431`.
The file of the step 13 run was written while its jobs were still `in_progress` (19,968), with `lost`, `duplicated` and `unknown` at 0; this session did not read it again after the module ended, and the Temporal list after the session holds 10,604 workflows, all `COMPLETED`, 0 failures and none running ([obs/temporal-workflows-after-session.png](obs/temporal-workflows-after-session.png)).

## The simulate pool (#958)

### `burst-2k` at 2,000 jobs

The call of 2,000 entries was accepted in 16.4 s ([burst_run.txt](data/burst_run.txt)).
`reconcile --wait` then ended 2,337 s after the call, with `completed: 2000` and every other class 0 ([reconcile/r2k.json](data/reconcile/r2k.json)).
That is 1.17 s per job, 2.8 times faster than the 6,470 s before and 22 percent above the estimate of the runbook, about 32 min (1,920 s).
As before, this was the first run on a fresh cluster.

No pod was evicted: [pods-final.txt](data/pods-final.txt) and [events-final.txt](data/events-final.txt) hold no `Evicted` pod and no eviction event, and the sampler counted 0 evicted pods in all 337 samples.
The scratch volume of the simulate pod ([samples.tsv](data/samples.tsv), column `simulate_scratch_mib`) peaked at 67 MiB and never fell by more than 100 MiB, so the module cache never reached its budget of 512 MiB, where the session before peaked at 541 MiB and emptied the cache 3 times.

The components behind the 2,000 jobs, read from `appdb` right after the drain ([components-after-burst.txt](data/components-after-burst.txt)) and from the simulate pod ([simulate-scratch-after-burst.txt](data/simulate-scratch-after-burst.txt)):

| | Count |
| --- | --- |
| Sources and compile cache entries (smoke plus `burst-2k`) | 2 and 2 |
| Component objects and build-infos in the store | 135 and 135 |
| Warm markers in the module cache of the simulate pod (smoke plus `burst-2k`) | 2 |
| Tasks of 34.6 s or more in the drain | 1, of 45.0 s |
| Tasks of 34.6 s or more in all of the simulate log of the burst, the smoke task included | 2 |

So the simulate pod ran one component for the 2,000 jobs and warmed it once, where it warmed a component 120 times before ([simulate-task-ended.tsv](data/simulate-task-ended.tsv), [simulate-task-stats.txt](data/simulate-task-stats.txt)).
The compile pool still built 135 components in all, because jobs of one bundle that compile at once each build one; the lost ones are not run any more, which is the fix of #962, and each is a compile that the pool did not need.
The simulate pool does 0.83 tasks per second on average in the drain and 0.96 at most ([prometheus/burst2k_pool_tasks_per_s.json](data/prometheus/burst2k_pool_tasks_per_s.json)), and the pod was CFS throttled in 75 percent of its periods on average, at its limit of 250m, where it was 92 percent before.
The median task is 1.1 s, so the 2,337 s are the pool at its limit with one warm-up, and not the warm-ups of before.

### `mixed` at its current size

Step 6 ran the preset of 20 jobs and passed in 1,045 s (17.4 min), 52 s per job, against 57 s per job before.
The estimate of the runbook for the preset is about 30 min, so the step took 42 percent less.
The simulate pod was throttled in 86 percent of its periods during the step ([prometheus/mixed_simulate_throttled_ratio.json](data/prometheus/mixed_simulate_throttled_ratio.json)).
The simulate log holds 15 task ends in the window, with a median of 34.2 s and a longest of 197.5 s, so the step runs real long tasks.

### Sizes that the measured time per job suggests

The presets were not changed by this session.
The times below are the measured time per job plus the margin of a quarter that [the runbook](../../../../runbooks/load-test.md#the-presets) uses.

| Preset | Measured | Now | Size for about 30 min | Size for the original 2,000 jobs |
| --- | --- | --- | --- | --- |
| `burst-2k` | 1.17 s per job, 1.46 s with the margin | 500 jobs, 10 min measured, 12 min with the margin | 1,230 jobs | 2,000 jobs, 39 min measured, 49 min with the margin |
| `mixed` | 52 s per job, 65 s with the margin | 20 jobs, 17.4 min measured, 22 min with the margin | 27 jobs | not applicable |

The `mixed` time per job depends on the share of the 3-minute jobs of the `long` tenant, which is 1 in 4, so a different job count moves the split between short and long jobs and with it the time.

## The 100,000-entry call (#944)

| | Before | After |
| --- | --- | --- |
| Call | 306.5 s | 162.4 s |
| Entries per second | 326 | 616 |
| Step 12 as a whole | 2,019 s | 1,946.5 s |
| Cancel and `reconcile --wait` of the jobs, the rest of the step | 1,713 s | 1,784 s |
| Dispatch pod CPU during the call, mean (max) | 0.60 (0.71) cores, 0 percent throttled | 0.52 (0.80) cores, 0 percent throttled |
| Database pod CPU during the call, mean (max) | 0.68 (0.84) cores, 0 percent throttled | 0.57 (0.74) cores, 0.1 percent throttled at most |

The call is 1.9 times faster than before and 7 percent under the target of about 175 s.
The cancel and the reconcile of 100,000 jobs, the rest of the step, took 4 percent longer, so the step as a whole gained 4 percent.
The load average of the host peaked at 11.88 on 8 logical CPUs, and the host is shared, so this is one measurement.
The series are in [prometheus/call100k_*](data/prometheus/) and [prometheus/step12_*](data/prometheus/).

## The reads

2,000 `GET /v1/tenants/acme/jobs/<id>` reads on the control API over the 2,000 `succeeded` jobs of `burst-2k` ([read-rate-2000.txt](data/read-rate-2000.txt)):

| In flight | Reads per second before | Reads per second after | Database CPU per read before | After |
| --- | --- | --- | --- | --- |
| 1 | 551.1 | 481.9 | 0.40 ms | 0.45 ms |
| 2 | 839.3 | 717.9 | 0.39 ms | 0.42 ms |
| 4 | 771.8 | 718.0 | 0.39 ms | 0.45 ms |
| 8 | 567.4 | 630.5 | 1.49 ms | 0.42 ms |
| 12 | 574.7 | 502.9 | 1.57 ms | 0.47 ms |
| 16 | 540.1 | 462.5 | 1.50 ms | 0.45 ms |

The rows of 1 and 2 in flight are 600 reads, the others 2,000, and every answer was 200.
The CPU per read is the difference of `cpu.stat` of the `appdb` cgroup read before and after each run ([cs-appdb-before-8.txt](data/cs-appdb-before-8.txt), [cs-appdb-after-8.txt](data/cs-appdb-after-8.txt) and the others).
Above 4 in flight the CPU per read is now the same as at 1 to 4, where it was four times higher before: a read above the size of the pool queues and does not open a connection.
The reads per second are lower than before at 1, 2, 4, 12 and 16 in flight by 7 to 15 percent and higher at 8; the host is shared and this session did not repeat the rows.

The 100,000 reads were made twice, 12 in flight, over the 100,000 job pages of the step 12 run, every answer 200:

| Pass | Time | Reads per second | `appdb` CPU | CPU per read |
| --- | --- | --- | --- | --- |
| Right after the module, the driver's pass ([read-rate-100k.txt](data/read-rate-100k.txt)) | 170.2 s | 587.7 | 0.75 cores while the reads ran (Prometheus, 0.61 mean over the window) | 1.03 ms from the Prometheus mean |
| A repeat on the idle cluster, with `cpu.stat` before and after ([read-rate-100k-second.txt](data/read-rate-100k-second.txt), [cs-appdb-before-100k.txt](data/cs-appdb-before-100k.txt), [cs-appdb-after-100k.txt](data/cs-appdb-after-100k.txt)) | 146.3 s | 683.6 | 0.29 cores (42.76 s of CPU) | 0.43 ms, 1 throttled period of 1,466 |

The session before measured 193.7 s and 2.03 ms by the Prometheus mean, so the speed gain held and the first pass is half the CPU per read of the session before.
The first pass ran while the cluster was still busy with the jobs of step 13 (the simulate pod used 0.055 cores and was throttled in 16 percent of its periods, against 0.011 cores and 0 percent in the repeat), so its `appdb` CPU holds more than the reads.
This session cannot split the two, and the repeat is the one whose method is the same as the 2,000 reads.
The first repeat, 143.3 s ([read-rate-100k-second-nocpu.txt](data/read-rate-100k-second-nocpu.txt)), was made without the counters, because the shell function that reads them failed; it is kept because it is a third pass of the same reads.
The Grafana panel of each pass is in [obs/stack-health-reads-100k.png](obs/stack-health-reads-100k.png) and [obs/stack-health-reads-100k-repeat.png](obs/stack-health-reads-100k-repeat.png).

## The connection slots

`appdb` started with `max_connections=100` ([pg-max-connections.txt](data/pg-max-connections.txt)).
Its log holds no line `remaining connection slots are reserved for roles with the SUPERUSER attribute` ([appdb-refusal-count.txt](data/appdb-refusal-count.txt) is 0), and the dispatch API logged no `not ready`.

`pg_stat_activity` was read every 10 s from before `just up` to the end of the session, about 760 samples ([pg-connections.tsv](data/pg-connections.tsv), [pg-connections-total.tsv](data/pg-connections-total.tsv), [obs/appdb-connections.svg](obs/appdb-connections.svg)).
One of the connections is the sampler's own query.

| Window | Peak of client connections | Mean |
| --- | --- | --- |
| `burst-2k` drain | 13 | 4.8 |
| Step 4 | 12 | 6.6 |
| Step 10 | 12 | 6.3 |
| Step 12 | 14 | 5.5 |
| Step 13 | 14 | 8.7 |
| The 100,000 reads of the module, 12 in flight | 11 | 8.5 |
| The 100,000 reads of the repeat, 12 in flight | 8 | 6.6 |
| The whole session | 14 | 5.1 |

| Login | Peak |
| --- | --- |
| `workflow_worker_workflow`, `workflow_worker_artifacts` | 5 each |
| `dispatch_reader` | 4 |
| `dispatch_dispatch` | 3 |
| `admission`, `dispatch_artifacts`, `dispatch_control` | 2 each |
| `postgres` (the sampler), `state_inputs` | 1 each |

The peak of `dispatch_reader` is 4 with 12 reads in flight, where it was 8 before, so the pool holds 4 connections in total and the reads above that wait.
The headroom at the peak is 86 connections.

## `aggregate` over 2,000 jobs

```text
$ just load-test aggregate r2k
read 2000 jobs in 3.61 s with at most 12 in flight: 554.4 reads/s, so 100000 results take about 3.0 min
aggregate job 6e6040ba-2b22-5fd9-a79f-97e71aee2574 accepted: 2000 jobs, index 27dd17ed86f96d0a77465cea08a3523cbd698788bd0d0602109bd40beeb9e6b3
$ just load-test aggregate r2k
read 2000 jobs in 4.04 s with at most 12 in flight: 495.6 reads/s, so 100000 results take about 2.9 min
aggregate job 6e6040ba-2b22-5fd9-a79f-97e71aee2574 duplicate: 2000 jobs, index 27dd17ed86f96d0a77465cea08a3523cbd698788bd0d0602109bd40beeb9e6b3
```

Both runs exit 0 ([aggregate_r2k_1.txt](data/aggregate_r2k_1.txt), [aggregate_r2k_2.txt](data/aggregate_r2k_2.txt)).
The index differs from the one before because the 2,000 jobs are another run's.

## The observation after a pause

The ledger of the step 7 run ([pause-resume-ledger.jsonl](data/pause-resume-ledger.jsonl)):

```text
14:59:03.93  control      pause   job 4ca576ec-...  counts applied 0, requested 1, noop 0, refused 0
14:59:24.01  observation batch   {"paused": 1}
15:00:03.94  control      resume  job 4ca576ec-...  counts applied 0, requested 1, noop 0, refused 0
15:00:03.94  observation batch   {"resume-pending": 1}
15:04:46.65  observation job     status succeeded
```

The observation reads `paused` 20 s after the pause, as before.
The Grafana panel and the Temporal timeline of the job agree ([obs/paused-jobs-step-7.png](obs/paused-jobs-step-7.png), [obs/temporal-pause-resume-job.png](obs/temporal-pause-resume-job.png)).

## The admission pod

The restart count of every pod was sampled every 30 s from the start of `just up` to the end, 166 samples of the admission pod ([restarts-max-by-pod.tsv](data/restarts-max-by-pod.tsv)).
Every pod of the 49 stayed at 0 restarts through the whole module and both passes of the reads: [pods-after-burst.txt](data/pods-after-burst.txt), [pods-after-pytest.txt](data/pods-after-pytest.txt) and [pods-final.txt](data/pods-final.txt), the last taken at 15:53:17 UTC with the admission pod 72 minutes old, show `RESTARTS 0` everywhere.
The 100,000-entry call, which the admission pod claimed jobs for when it crashed before, ran in step 12 without a restart, and the kernel log of the host holds no new `segfault` line: its only line is the crash of the session before, at 00:43 on 2026-12-03 ([admission-crash-search.txt](data/admission-crash-search.txt)).
No pod log of the 21 saved holds a `Fatal Python error`, a `Current thread`, a `Thread 0x` or a `Segmentation` line, so `faulthandler` printed nothing; this session did not check that it is armed in the running process.

One restart did happen in the session, and it was caused by this session's own check.
At 15:53:49 UTC, after every measurement and the driver had finished, the author ran `kubectl exec` with a Python one-liner in the admission pod to read the source of the entry point.
The pod has a memory limit of 128 Mi, the second interpreter went over it, and the container was `OOMKilled` with exit code 137 and restarted ([pods-after-probe.txt](data/pods-after-probe.txt)).
The first sample of the restart sampler with a restart is at 15:53:53 UTC, and the last sample without one is at 15:53:23 UTC.
That restart is not the crash of #965, which exits 139, and it is not in any measurement of this README, but a restart did occur in the session, so this README does not claim "no restart in the whole session".
One session cannot prove that a rare crash is gone: the crash before came once in 64 minutes of a pod, and this admission pod ran 72 minutes under the same load without one.

## Phase timings

Epochs and the driver are in [phases.txt](data/phases.txt), [timings.txt](data/timings.txt) and [tools/driver.sh](tools/driver.sh).

| Phase | Before | After |
| --- | --- | --- |
| `just up` | 56 s | 54 s |
| `scripts/tilt/run.sh ci`, images cached | 227 s | 224 s |
| `just cluster-verify` and `just smoke` | 17 s and 75 s | 18 s and 77 s |
| `burst-2k`: the call, then `reconcile --wait` | 22 s and 6,471 s | 16 s and 2,337 s (39 min) |
| `aggregate` twice over the 2,000 jobs | 5.1 s and 4.5 s | 6.0 s and 5.4 s |
| Reads at 1, 2, 4, 8, 12 and 16 in flight | 18 s in all | 19 s in all |
| The cluster module, 13 steps | 5,787 s (1 h 36 min) | 4,415 s (1 h 13 min 35 s) |
| 100,000 reads of the job pages | 194 s | 171 s |
| Cluster left up for the evidence export, the repeat of the reads and the screenshots | 460 s | 680 s |
| `just nuke` | 13 s | 16 s |
| Cluster lock held, `flock` taken to released | 13,353 s (3 h 43 min) | 8,053 s (2 h 14 min) |

## Peak memory, CPU and disk

337 samples, every 20 s from before `just up` to the `just nuke` ([samples.tsv](data/samples.tsv)).

| Resource | Before | After |
| --- | --- | --- |
| `MemAvailable` before `just up` | 17,629,508 kB | 17,646,436 kB |
| `MemAvailable` minimum | 11,326,696 kB, so at most 6.3 GB taken | 10,747,704 kB at 15:18:51 UTC (step 12, the cancel of the 100,000 jobs), so at most 6.9 GB taken |
| Node container memory (`docker stats`, sum of the `dsy-*` containers), peak | 8,217 MiB (step 13) | 7,164 MiB at 15:16:55 UTC (the end of the call of step 12) |
| Node container CPU, sum, peak | 461 percent | 472 percent at 13:57:35 UTC, 22 s after the `burst-2k` call was accepted |
| Load average over one minute | maximum 10.84, mean 3.14 | maximum 11.88, mean 4.51 |
| Local Docker volumes, `docker system df` | 6.00 GB, peak 20.85 GB, 6.00 GB after `just nuke` | 6.11 GB, peak 20.47 GB, 6.11 GB after `just nuke` |
| Images and build cache | images 103.3 GB to 105.2 GB, build cache 84.77 GB to 86.65 GB | images 105.2 GB to 107.1 GB, build cache 86.65 GB to 88.54 GB |
| Host disk used (`df /`) | 375.22 GB before, 397.53 GB at the peak, 378.05 GB after | 380.26 GB before, 401.66 GB at the peak (15:59:23 UTC), 382.61 GB after |

The host disk is 2.4 GB higher after `just nuke` than before, while the images grew by 1.9 GB and the build cache by 1.9 GB over the session; the local volumes went back to 6.11 GB.
Pod evictions: 0 in every sample.
The pod limits of the session are in [limits-deploy.txt](data/limits-deploy.txt) and are the same as before: dispatch 2 cores, `appdb` 2 cores, simulate worker 250m, admission 128 Mi.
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
| [stack-health-reads-100k.png](obs/stack-health-reads-100k.png) | the `stack-health` dashboard over the 100,000 reads of the module |
| [stack-health-reads-100k-repeat.png](obs/stack-health-reads-100k-repeat.png) | the same dashboard over the repeat of the 100,000 reads |
| [temporal-pause-resume-job.png](obs/temporal-pause-resume-job.png) | the Temporal timeline of the step 7 job: `COMPLETED`, result `succeeded`, the `pause` and `resume` signals between the two `run_task` activities |
| [temporal-workflows-after-session.png](obs/temporal-workflows-after-session.png) | the Temporal workflow list after the module and the reads: 10,604 workflows, all `COMPLETED`, 0 failures |
| [appdb-connections.svg](obs/appdb-connections.svg) | the client connections of `appdb` over the session, with `max_connections` |

## What was not done

- `burst-2k` ran once, on a fresh cluster, so it does not say what a warm run takes now, and its drain is 22 percent above the estimate of the runbook.
- The module ran once and the call of 100,000 entries was not repeated, so the 47 percent cut of the call against the session before is one pair of measurements on a shared host.
- The first pass of the 100,000 reads ran while the jobs of step 13 were still busy, so its `appdb` CPU is not a clean measurement of the reads; the clean one is the repeat.
- The compile pool's 135 builds for the 2,000 jobs are counted and not explained or timed.
- The aggregate-only job over 100,000 finished jobs was not run, because the `ci` simulate pool finishes about one job per second.
- The Pyroscope flame graph of the dispatch API was not repeated.
- The reconcile file of step 13 was not read again after the session, see [the module](#the-thirteen-steps-of-the-cluster-module).

## Data

| Path | Holds |
| --- | --- |
| [data/](data/) | the timings, the pytest log (and the same log with the epoch of each line) and JUnit file, the read rates, the CPU counters of the database pod, the samples, the `appdb` connections by login, the restart count of every pod, `docker system df` and `df` before, at the peak and after the teardown, the pod limits and the pods and events at the end, the simulate task ends, the component counts after the drain and the `reconcile.json` of every run |
| [data/prometheus/](data/prometheus/) | the range queries of the session, `<window>_<series>.json`, with the PromQL, the range and the step in each file |
| [data/pytest.txt](data/pytest.txt) | the pytest log, with the line `api:` of `calibrate --api` read as `cluster:`, because the secret scanner takes it for a key, and the local paths replaced by placeholders |
| [tools/](tools/) | the driver of the session, the query script (`prom.py.txt`), the connection chart script (`pgchart.py.txt`) and the screenshot script, with the windows of this session; the two Python scripts carry a `.txt` suffix so that pytest does not collect them |
| [obs/](obs/) | the screenshots and the connection chart |
