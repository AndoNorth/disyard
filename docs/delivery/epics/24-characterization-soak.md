# Epic #16: System characterization and soak tests - breakdown

Status: approved by the captain with the answers of section 0.3 settled; the lane issues are filed and lane 0 is built
Epic: https://github.com/AndoNorth/disyard/issues/16
Architecture note: none yet; lane 0 adds the baseline contract to `docs/contracts.md` and to `docs/architecture/15-contracts.drawio`, and the closing worker refines `docs/architecture/01-system-context.drawio` only if a measured limit changes its picture (section 9)
Verifier: none, per `docs/delivery/method.md` (the verifier convention is retired).
Depends on (closed epics): #1, #2, #3, #4, #5, #6, #7, #8, #9, #10, #11, #12, #24, #17 (both passes), #14 and #13 (its close-out is still running, section 2).
Not closed dependencies: #15 and #18 are open. #16 builds its contracts and its characterization lanes before they close and waits for them where section 3 says.

Evidence marks: `[read]` means read on `main` at `1d5c2cc0` on 2026-12-04 while preparing this spec, and nothing was executed beyond read-only commands.
`[proposal]` marks a figure, a name or a shape that this spec chooses and a lane pins, and that a measurement or the captain can change.
`[estimate]` marks a figure that the first measured run replaces.
`[plan]` marks a fact the plan tasks of #15 and #16 recorded from their own reading of `main`, which this spec carries and the lane issues re-read before they build on it.
`[unverified]` marks a fact this spec could not settle by reading, with the issue that settles it.
The epic issue body was read on 2026-12-04 and has no comments.
It was written before #2, #3, #6, #8, #9, #10, #12 and #24 were built, so where the body and the landed code or a pinned contract disagree, the landed code and the contract win, and section 1.2 lists each case.
Method: [docs/delivery/method.md](../method.md).
Models: [docs/delivery/epics/23-failure-scenarios.md](23-failure-scenarios.md), [docs/delivery/epics/22-checkpoint-resume.md](22-checkpoint-resume.md) and [docs/delivery/epics/21-load-cli.md](21-load-cli.md).
Numbering: file 21 is the load CLI, 22 is checkpoint and resume, 23 is failure scenarios and this file is 24.
The number is a position and not the epic number, as in the sibling specs.
Tiers as in the sibling specs: T0 host Python with no runtime, T1 containers through `dsy_itest`, T2 the cluster from `just up` plus `scripts/tilt/run.sh ci` on preset `ci`, or on preset `soak` where an issue says so.
Every command takes `nix develop -c`, every Python command also takes `uv run --frozen`, and every T2 command runs under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 ...`.
A run on the host of section 0.1 is called a T2 run here, and the long runs of lane V are T2 runs that hold the cluster for hours or days.

## 0. Decisions for the captain (max 5)

The plan put three decisions to the captain on #16 (order, host, standard load) and asked whether the lanes part gets a careful review; all four are settled.
Section 0.3 holds the two more decisions that the plan could not settle, because they follow from facts found while writing this spec, and the captain's review of this spec settled both.

### 0.1 Settled by the captain's answers

**order (settled). Dependencies first.**
#14, #13, #15 and #18 come before the soak, so this spec pins the interfaces those epics have merged or specified, and lanes that need an unfinished epic say so in their `Needs`.
The characterization lanes (0, H, R, P, N) need only #14 and #13 and start when this spec merges and #13's close-out is done; the soak lanes (S, D, Q, V) wait for #15's lane 0 and #18's lane 0 where section 3 names them.

**host (settled). The desktop.**
Every row of the node-size table and the soak run on the desktop that holds the cluster, a WSL VM with 24 GiB of memory and 8 CPUs [plan], of which preset `soak` takes 6 CPUs and, with observability on, 18,944 MiB (`obs_memory_mib` in `deploy/presets/soak.yaml` [read]).
The host class is part of a baseline's identity: a baseline compares only with a baseline of the same preset and host class (section 0.2).
The soak preset's node CPU limits sum to 6 CPUs with observability on against the 8 host CPUs, so a soak run no longer carries the environment flag `cpu_oversubscribed` on this host.

**standard_load (settled). Hybrid.**
The node-size table has about 6 Temporal-only rows from a harness, plus one whole-platform row on preset `soak`.
Temporal-only rows reproduce spike S3b's shape (2 tasks of 50 ms, 100 jobs in flight, Temporal and Postgres in containers, workers on the host) and vary its axes cheaply.
The whole-platform row loads the platform as a whole, through the dispatch API, admission, placement, the pools and the store, with one saturating level 0 scenario on preset `soak`'s own slots, for 16 hours or 100,000 jobs, whichever ends first, and tells whether the platform holds the load.
The captain rescoped the row from 100,000 jobs to a 16 h window at full load, with the job count following the measured rate: at the 0.274 jobs/s that level 0 saturates at on `soak`, with one slot or two, 16 h is about 15,800 jobs [estimate], and 100,000 jobs would take about 101 h (section 1.2).
The stores' growth per 10,000 jobs is measured and projected to 100,000 jobs, marked estimate.

**careful (settled). The lanes part gets a careful review.**
Lane 0 and the characterization lane R pin `contracts/baseline` v1, the report format that every later run, the comparison and the soak's results read.
The captain asked for a careful review of the lane issues' files and of the contract before lane 0 merges; the lane 0 and lane R issues are filed with that note.

### 0.2 Defaults the spec states (changeable in this review)

The plan reported these defaults for the epic's open questions, and nothing in them is open.

- **Full characterization runs on `soak` only; `ci` runs a smoke-size subset.** The subset checks the harness, the cache keys and the stall detector at a small scale. The host class is part of a baseline's identity.
- **Reports live in `docs/characterization/` as JSON and Markdown, small files only; raw data stays outside the repository.** The file name is the epic's `<date>-<preset>-<git sha>` with the point added, because each report holds one point: `<date>-<preset>-<point>-<git sha>`.
- **Each point runs 3 times, and a point whose spread exceeds 10 percent is flagged noisy.** A node-size row runs once and is flagged `single_run`, because one row is hours (section 8).
- **Runs are on demand only; there is no nightly run.** The desktop is single-owner and no hosted runner deploys the stack (decision 22 of #13, recorded as D19 of the [observability spec](18-observability.md)).
- **A first accepted baseline comes before the soak.** Lane V.1 produces it, and V.3 refuses to start without one for the same preset and host class.
- **No automatic aggregate trigger.** Reading 100,000 jobs took 158.6 s [read, [load CLI evidence](21-load-cli-evidence/final/README.md)], so a trigger that reads the batch at the last job would be slower than the aggregate-only job that the submitter sends. P.2 records the aggregate cost and restates this.
- **The profiling cost spike (#641) folds into the footprint point.** P.4 measures the instrumented against the plain run and records the difference as a footprint row.
- **Every soak run is wall clock.** A shakedown or rehearsal may shorten timeouts, carries `rehearsal: true` and is refused by the baseline comparison, as in #15.
- **The first and the last hour of the soak hold no disruption, the disruptions are about 6 h apart and none overlap, and the max-load window holds none.** The timetable is seeded and recorded. A run marked `rehearsal` scales the rule to its length: the excluded windows are 10 percent of the run at each end and the spacing is a quarter of the run, so the 30-minute shakedown holds one disruption and the 6-hour rehearsal three.
- **A deliberate pause and resume uses the 60 h job itself.** A seeded `paced_sim` fault plus a patched resume, as #18's `fail_at_97_patch_resume` does, so the pause adds no job and takes no second slot.
  Learned in D.2: the fault fires at the planned pause on the wall clock, not at a seeded simulated second. The job's simulated time trails the run by its start delay, up to an hour, and by every retry a disruption causes, so a simulated second cannot be placed inside the window the plan keeps clear. The runner submits the job on the load's bundle with `paced_sim` edited to raise from that instant ([soak runbook](../../runbooks/soak.md#the-seeded-fault)).
- **The soak holds three 30-minute paced jobs beside the 60 h job.** "A few paced long jobs" is the 60 h job plus these three.
  Learned in the two-slot shakedown: a burst of the three held both simulate slots for the whole 30 minutes, no short job completed, and C3, C8 and C12 could not be read. The preset now starts them an hour apart, twice a job's length, so at most one holds a slot and the short jobs keep the other: a shakedown runs the first only and a rehearsal all three, one after another. In the full run the 60 h job holds that other slot, so each of the three still stops the short jobs for its 30 minutes, three stops in the first 2.5 hours in place of one of 90 minutes.
- **The store expiry check runs inside the soak on a scratch bucket.** The real windows are 14 and 28 days (`contracts/state/retention.yaml` [read]), which a 72 h run cannot observe, so Q.1 creates a scratch bucket `dsy-soakcheck` with a 1-day `Days` rule through the admin credentials that `just up` provides [unverified], writes one object into it at the start, reads it at hours 27 and 50 and deletes the bucket at the end; the spike saw only a past-dated `Date` rule expire (`docs/delivery/spikes/object-store.md:72` [read]), and the lifecycle job runs every 60 minutes and can be a day late (`object-store.md:73` [read]), so an object still present at hour 27 is not a failure and an object still present at hour 50 is reported as not observed. No product file and no real bucket rule changes.
- **Temporal's closed-workflow retention stays 24 h** (`#13` decision 28), and the runner exports evidence on a schedule so no data expires before it is read (Q.3).
- **A failed soak criterion is a defect unless an infrastructure abort cause or a preflight finding explains it.** The report names which; an unexplained failure becomes a `revisit` issue of the epic that owns the behaviour and holds #16's close.
- **The windows power and sleep settings of the desktop are a required action of the captain** before the weekend run (V.3); no lane changes the host's settings.
- **One independent read-only review stands in for the four spec review agents** that `docs/delivery/method.md:50` names, because `.claude/agents` holds no agent definitions [read].

### 0.3 Settled by the review of this spec

**Q1 (settled, `preset_replicas`). The replica count follows the preset.**
Every pool Deployment has `replicas: 1` with a `Recreate` strategy (`deploy/workers/pool.star:131-132` [read]), and the `soak` Tilt profile reuses the `ci` module selection (`modules: ci` in `deploy/tilt/profiles.yaml` [read]), so `soak` runs one simulate pod today, even though it has two simulate nodes.
The 60 h paced job would hold the only simulate slot for 60 of the run's 72 hours, so at most 12 slot-hours (17 percent) remain for short jobs [estimate, arithmetic in section 1.2].
The captain chose to make the replica count follow the preset's slot file, as a `revisit` child of #10 ([#1064](https://github.com/AndoNorth/disyard/issues/1064)), over scaling the workers at run time and over staying on one slot.
What it gives: durable slots that the preset states, and two simulate slots for the soak and the platform row (the platform row's 16 h window and its two slots, section 1.2).
What it gives up: it changes a closed epic, #15's `node_loss` expectation (the pod moves to the other node) is read against the two-pod state, and the runs that need two slots from the preset (N.2, the T2 part of Q.1) wait for the revisit.
The characterization lanes do not edit `deploy/**`; the revisit is its own issue and its own pull request.
P.1 still varies the slot count through `Cluster.scale` of #15 for the throughput sweep, and its first acceptance line shows two simulate pods Ready on the two simulate nodes (whether the 1,024 MiB node fits one 640 Mi slot pod per node, and whether any anti-affinity rule applies, is [unverified]); the finding goes to the revisit.
The runner records the slot counts in the run header and aborts as `infrastructure` if the replicas read back differ from the preset's.

**Q2 (settled by default, `one_run`). One 72 h run with a max-load window inside it.**
The captain skipped the question, so the default stands: one 72 h run, steady, then a max-load window of about 6 h at hours 40 to 46 [proposal], while the 60 h job runs, with no disruptions, then steady.
The 60 h job crosses the saturation window, so C7 and C8 are read with a live long job and the soak is one bring-up.
A defect in the max-load window ends or taints a 72 h run, and V.4 is a window inside V.3 and not a separate run.
The alternative, a 60 h weekend soak and a separate max-load run of about 8 h, was not chosen.

## 1. Goal and non-goals

Goal, from the epic: characterize the system and prove it is durable.
Characterization produces measured, repeatable numbers on the fixed cluster: the load against node sizes that held and the first limit that broke, throughput against workers, latency distribution, compile cost and saturation at the caps, each in one dated report in one fixed format.
The soak proves that multi-day jobs are durable and that the system stays correct under sustained maximum load, by the 15 criteria C1 to C15.

Non-goals, and where they go:
- Load generation (#14), injectors and the catalogue (#15), the metric series, dashboards and alerts (#13), workloads (#11), checkpoint behaviour (#18) and the smoke and acceptance levels (#17). Excluded by the epic.
- Tuning, capacity planning, autoscaling and multi-cluster. The report states numbers; a tuning decision belongs to the epic that owns the setting (a changed cap or a changed memory limit is a value PR of #8 or #2, filed from the report).
- Changing the behaviour a run finds wrong. A broken criterion is a `revisit` issue of the owning epic, and this epic records it.
- Changing the product to run the soak: no lane edits `deploy/**`, `packages/worker/**` or any other product path (section 3); the replica change Q1 chose is the `revisit` of #10, [#1064](https://github.com/AndoNorth/disyard/issues/1064), with its own pull request.
- Extrapolating to a larger cluster. The numbers describe preset and host class only, as the epic's Risks say.

### 1.1 State of the epic's 19 detail issues on `main`

Checked at `1d5c2cc0` [read] unless marked [plan].
Nothing of the program exists: `packages/characterize` and `contracts/baseline` are absent, `scripts/characterize.sh` is an exit-3 stub (`not implemented: owned by #16` [read]), and the recipe `characterize` sits in `just/acceptance.just:10-11` [read].

| # | Epic issue | State | What exists on `main` | Lane, issue |
| --- | --- | --- | --- | --- |
| 1 | Baseline report format | open | nothing | 0.1, R.3 |
| 2 | Characterization points | open | the `dsy-load` presets `smoke`, `short`, `long`, `mixed`, `max-load` and `burst-2k` in `packages/loadgen/src/dsy_loadgen/presets/` [read]; none is a `characterize-*` or `soak-*` preset | P.1 to P.4, S.1 |
| 3 | `just characterize` | open | the exit-3 stub and the recipe in `just/acceptance.just` | 0.3, R.1 |
| 4 | Throughput and latency sweeps | open | the ladder levels and `burst-2k`, which drained 2,000 level-0 jobs in 2,235 s on `ci`, 1.12 s per job and 0.89 tasks/s on the one simulate slot [read, [load CLI evidence](21-load-cli-evidence/final/README.md)] | P.1 |
| 5 | Compile and aggregate cost | open | `dsy_state_cache_hits` and `dsy_state_cache_misses` (compile tasks skipped and compile tasks that ran) of `contracts/instrumentation` v9 and the `compile_claim` table of `contracts/state` [read]; neither carries a count per cache key [unverified, P.2's first line settles it]; the aggregate-only job exists in `dsy-load aggregate` | P.2 |
| 6 | Cap saturation | open | `max-load` (hold-depth, k 1,500) and the caps of `contracts/tenancy` v5 [read] | P.3 |
| 7 | Control plane and footprint | open | 100,000 jobs accepted in 145 to 149 s [read, load CLI evidence]; cAdvisor and kube-state-metrics are scraped [read] | P.3, P.4 |
| 8 | First baseline and the unmeasured-number sweep | open | nothing | V.1 |
| 9 | Soak scenario files | open | `dsy-load` presets and the `soak` tenancy profile (tenants `acme`, `e2e`, `steady`, `flood`, `long`) [read] | S.1 |
| 10 | Criteria and computation code | open | the load ledger and `reconcile` classes (completed, failed_expected, stopped_expected, paused_expected, rejected_expected, in_progress, stuck, unexpected, lost, duplicated, unknown) [read] | S.2, S.3 |
| 11 | Submission ledger and `reconcile` | **done by #14** | `contracts/load` v1, `dsy-load reconcile` [read] | none: consumed |
| 12 | Disruption timetable and annotations | open | #15 specifies the catalogue and `Cluster.annotate` ([spec 23](23-failure-scenarios.md)); not built | D.1 |
| 13 | Soak runner | open | nothing | Q.1, Q.2 |
| 14 | Evidence export and results template | open | `dsy_obs.query` (`prom`, `targets`, `loki`, `trace`, `profiled`) [read] | Q.3 |
| 15 | Preflight | open | `scripts/doctor.sh` checks inotify instances and the memory of the preset [read]; it checks no disk, no sleep setting and no retention budget | H.1, Q.2 |
| 16 | Rehearsal and threshold tuning | open | nothing; the `soak` preset has no recorded bring-up [read] | V.2 |
| 17 | Weekend soak and write-up | open | nothing | V.3 |
| 18 | Max-load window and FIFO review | open | `max-load` preset | V.4 |
| 19 | Standard-load node-size table | open | spike S3b's rows and findings (`docs/delivery/spikes/temporal.md` [read]); the harness code is **not** in the repository | H.2, H.3, N.1 to N.3 |

### 1.2 Where the epic is overtaken

| Epic body says | Landed code and contracts say | Spec follows |
| --- | --- | --- |
| The 100,000-job run takes "about 50 minutes at Temporal's 1 CPU" and the plan wrote "about 15 h per whole-platform row" | The 50 minutes is the Temporal-only harness at 32 to 34 jobs/s [read, spike S3b]. A whole-platform job cost 1.12 s on `ci` (2,000 jobs in 2,235 s [read]), and that figure gave about 31 h on one slot and about 16 h on two. On `soak` a level 0 job costs 3.64 s at one slot and at two, 0.274 jobs/s, because the aggregate slot binds [read, [soak throughput report](../../characterization/2026-12-13-soak-throughput-d5465aa7.md)], so 100,000 jobs take about 365,000 s, about 101 h, and a second simulate slot does not shorten that | The row is a 16 h window at full load and its job count follows the rate: about 15,800 jobs [estimate], compared in its report with 16 h times the two-slot rate, and a difference over 25 percent is explained there. Store growth per 10,000 jobs is projected to 100,000 jobs and marked estimate. The hybrid total is about 5 h of harness rows plus 16 h for the platform row, about 21 h [estimate] |
| Throughput against workers varies "slots per pool" | Every pool Deployment has one replica (`deploy/workers/pool.star:131` [read]); slots per pool is a runtime scale and not a preset key today | P.1 varies it through `Cluster.scale` of #15 for the sweep and records the slots in the header; a row with a drifted replica count is refused, and Q1 makes the preset's count follow its slot file ([#1064](https://github.com/AndoNorth/disyard/issues/1064)) |
| "Job mix: mostly short jobs at about half of capacity, and a few paced long jobs, one of about 60 hours" | On one simulate slot the 60 h job leaves 12 of 72 slot-hours [estimate] | Q1 (settled, `preset_replicas`); with two simulate slots the steady tenant is a third of the other slot's measured saturation rate, and with the flood's average of 0.093 jobs/s the short mix is two thirds of it; at half, a 6 h rehearsal held a backlog of up to 1,000 jobs for the whole run [read] |
| The soak runs the package index outage "during a compile wave" | Preset `soak` has `mirror: false` (`deploy/presets/soak.yaml:43` [read]), but the Tilt module selection uses `modules: ci` and the mirror module lists `profiles: [ci]` (`deploy/mirror/module.yaml`, `deploy/tilt/profiles.yaml` [read]), so the Tilt run deploys the mirror on `soak` | What `mirror: false` controls (a host-side flag, not the in-cluster mirror) is [unverified]; S.1's first acceptance line reads the running `soak` cluster and the `compile_mirror_down` disruption is dropped from the timetable if the mirror is absent |
| Spike S3b's rows came from the reference harness | The harness code is not in the repository (the spike README lists results only [read]) | H.3 builds the Temporal-only harness from the spike's written setup; the rows are re-measured, not copied |
| A long job of about 60 hours; the epic's risks mention a 30-day job | The job limit is 7 days with a 48 h attempt and `class_threshold_s` 3,600 (`contracts/job/limits.yaml` [read]); #18's 60 h task needs the validator bump its lane makes | The soak uses 60 h and takes the bump from #18 (section 2) |
| Soak "one 48 to 72 hour run", with the max-load window as its own issue 18 | The epic lists the window as a separate detail issue | Q2; the default makes V.4 a window inside V.3 |
| "Memory ... Temporal's `memory.events` `max` stays flat" (C5) | No metric carries `memory.events` anywhere in the stack (`contracts/instrumentation` v9 [read]) | The harness and the runner read the cgroup file on the kind node with `docker exec` at a fixed interval (H.2); no metric is added |
| "Measurements come from the metric catalogue" | There is no task-level queue-wait metric; `approximate_backlog_age_seconds` is queue-level, and admission wait and placement time exist (`dsy_admission_wait_seconds`, `dsy_placement_place_seconds` [read]) | C8 and C9 read those three; P.1 records them as the latency parts it can, and states that schedule-to-start per task is not a series |
| Evidence "exported before retention expires" | Retention: Prometheus 10 d, Loki 10 d, Tempo 3 d, Pyroscope 3 d, Temporal closed workflows 24 h (`deploy/obs/**`, `#13` decision 28 [read]) | Q.3 exports on a schedule shorter than the shortest retention that a criterion reads (Temporal, 24 h; export every 6 h) |
| "`just characterize <point>` runs one point end to end" | The recipe is `just characterize` in `just/acceptance.just` over an exit-3 stub | 0.3 moves the recipe to `just/characterize.just`, as #15 does for `failures` |
| Open questions: host, presets, report location, repeats, nightly, first baseline, 100,000-job host, job shape, aggregate trigger, flaky-outcome owner | Settled in section 0.1, 0.2 and 0.3 | Section 0 |

Slot arithmetic [estimate], for one simulate slot over a 72 h run: 72 slot-hours exist, the 60 h job needs 60, and 12 remain, 17 percent.
Two slots give 144 slot-hours, 60 for the job and 84 for short jobs; "half of capacity" then reads against the one short-job slot's saturation rate, which P.1 measures.

## 2. Interfaces

### Consumes (each pinned to a version)

Open `revisit` child issues of earlier epics that block this epic's lanes are listed here too.
The child issues are numbered in the section 4 table.

| From | What | Pinned at | Stub used until it exists |
| --- | --- | --- | --- |
| #13 close-out | the metric series with fixed buckets, the dashboards, the alert rules, the query API and the annotation conventions; the "alerts proven under real disruption" and annotation items that #13 hands to #15 | `contracts/instrumentation` v9, `dsy_obs.query`, on `main` once #13 closes | none for the characterization lanes, which read what is on `main`; the soak lanes wait for the close |
| #14 `dsy-load`, `contracts/load` | `validate`, `plan`, `run`, `control`, `status`, `summary`, `reconcile`, `aggregate` and `calibrate`; arrival kinds `burst`, `steady`, `ramp` and `hold-depth`; the ledger and the reconcile classes; Grafana annotations tagged `load`; the lock rule (only `run`, `aggregate` and `calibrate --api` take the cluster lock, and every API command checks `/readyz` and exits 4 when not ready) | load contract version 1 | none, exists |
| #8 `contracts/tenancy` | tenants, classes and caps of `ci` and `soak`: `acme`, `e2e`, `steady` (quota 400), `flood` (1,000) and `long` (100), classes `urgent`, `standard` and `bulk`; open 2,000, global 1,000, short 1,000, long 100 (all estimate) | tenancy version 5 | none, exists |
| #2 `deploy/`, `just up`, `scripts/cluster/lock.sh`, `scripts/doctor.sh` | the presets, the slot files, the Tilt profiles and the cluster lock | preset contract version 5 | none, exists |
| #2 `deploy/presets/soak.yaml` | node resources of the soak size: 1 control plane, 1 infra node (8,192 MiB, 2 CPU), 1 obs node, 1 compile node, 2 simulate nodes (1,024 MiB, 0.5 CPU) and 1 aggregate node; slots 250m CPU and 640 Mi for simulate (`ci` 512 Mi), 250m and 1 Gi for compile and aggregate | on `main` | none, exists |
| #6 `contracts/temporal`, `deploy/temporal/values.json` | heartbeat 60 s, schedule-to-start 1,800 s, the 512 shards and the cache keys `history.hostLevelCacheMaxSize` (1,000) and `history.eventsCacheMaxSizeBytes` (32,768), both capped; chart 1.8.0 | temporal contract version 6 | none, exists |
| #3 `contracts/state`, `contracts/store`, `contracts/state/retention.yaml` | event rows, retention, the store's lifecycle rules and the bucket credentials | on `main` | none, exists |
| #11 `packages/workloads`, `packages/compile`, `packages/aggregate` | ladder levels, the digest function and expected summaries, the `fault` modes, the source bundles | on `main` | none, exists |
| #12 `contracts/artifact`, `packages/artifactindex` | the compile claim, the hash check | on `main` | none, exists |
| #17 `packages/acceptance`, `scripts/e2e.sh` | smoke must be green before a run; the quiet-cluster check | on `main` | none, exists |
| #15 `contracts/scenario`, `packages/faults` | the catalogue ids this spec's timetable names (`worker_crash_hard`, `scheduler_restart`, `broker_restart`, `engine_temporal_long`, `engine_appdb_long`, `compile_mirror_down`, `rollout_pool_worker`, `rollout_workflow_worker`, `node_loss`, the `poison_*` ids), the `Cluster` interface (`delete_pod`, `rollout_restart`, `scale`, `node_stop`, `node_start`, `wait_for`, `alerts`, `annotate`), `FakeCluster`, `kill.py`, `just failures`, `docs/guarantees.md` | scenario contract version 1, once lane 0 of #15 merges | the lanes D, Q and V write against `FakeCluster`; lane V waits for lane I of #15 |
| #18 `paced_sim`, `contracts/checkpoint` | `paced_sim` with `sim_seconds`, `pace`, `duty_pct` and `seed`; the checkpoint contract (segments of 6 h, interval 600 s); the `long` preset on `paced_sim`; the 60 h task validator bump; `just checkpoint-e2e`; the `fail_at_97_patch_resume` mechanism | checkpoint contract version 1, once lane 0 of #18 merges (the directory does not exist on `main` yet [read]) | S.1 and D.2 write against the checkpoint spec; V waits for #18 to close |
| #10 `deploy/workers/pool.star` | one replica per pool, `Recreate`; the replica count follows the preset's slot file once the `revisit` child [#1064](https://github.com/AndoNorth/disyard/issues/1064) (Q1) merges | on `main`, then the revisit | none; N.2 and the T2 part of Q.1 wait for the revisit |
| #9 `contracts/temporal/pools.yaml`, `deploy/obs/prometheus/rules/*.yaml` | `approximate_backlog_age_seconds`; the alert `DsyHeartbeatTimeoutStorm` (more than 5 timeouts in 15 minutes) | on `main` | none, exists |
| spike S3b `docs/delivery/spikes/temporal.md` | the setup and the five starting rows of the node-size table | on `main` | none, exists |
| spike S5 `docs/delivery/spikes/object-store.md` | the lifecycle finding (only a past-dated `Date` rule observed) | on `main` | none, exists |

### Produces (each pinned precisely)

| To | What | Where it lives (path) | Shape (schema file, signature, exit codes, key names) | Version |
| --- | --- | --- | --- | --- |
| #16 lanes, every later run, the captain | the baseline contract: report, soak result and timetable | `contracts/baseline/`: `README.md`, `VERSION`, `check.sh`, `report.schema.json`, `soak.schema.json`, `timetable.schema.json`, vectors | a report has `header` (run id, date, git sha, hash of `deploy/versions.yaml`, preset, host `{cpu_model, cores, ram_mib, kernel, wsl}`, host class, allocatable capacity, config `{slots, caps, quotas, heartbeat_s, checkpoint_interval_s}`, scenario hash and seed list, cache state, quiet-check result, `rehearsal`), `measurements` (each `{name, unit, n, warmup_discarded, min, p50, p90, p99, max, mean, stdev, query}`), `repeats` (`{runs, median_run, spread_pct, noisy}`), `flags` (a subset of `memory_pressure`, `shared_daemon`, `cpu_throttled`, `cpu_oversubscribed`, `single_run`, `slots_drifted`), `comparison` (against the previous baseline of the same preset and host class, a delta per measurement, informational) and `rows` for the node-size table (`{variant, result, jobs_per_s, peak_memory_mib, peak_disk_mib, first_limit: {component, signal}}`); the correctness invariants are `no_job_lost`, `no_job_doubled`, `caps_hold`, and a report that breaks one is a `failure` report and not a baseline; a soak result has the 15 criteria `C1` to `C15` each `{verdict: pass\|fail\|abort, value, bound, direction: max\|min, source, triage: explained\|defect\|none}` (`direction` says whether the value must stay at or under the bound, as C5 does, or at or over it, as C12 does) and an `abort` cause of `infrastructure` or `none`; a timetable entry has `at_s`, `scenario` (a catalogue id), `seed`, `ends_at_s`; `check.sh <file> [--as report\|soak\|timetable]` exits 0, 1 with `reason: <code>: <detail>`, 2 usage | 1 |
| #16 lanes, the captain | the characterization package | `packages/characterize/src/dsy_characterize/` (`points/`, `harness/`, `report/`, `soak/`) | `python -m dsy_characterize <point>`; a point is a function `run(ctx) -> raw` and `measure(raw) -> measurements`, registered by name | |
| the captain | the recipe | `just characterize *args` over `scripts/characterize.sh` in `just/characterize.just` | `<point>` runs one point end to end and writes raw data and the report; `--repeats N`; `--list`; exit 0 the report was written, 1 a correctness invariant broke (written as a failure report), 2 usage, 3 for the stub, 4 refused: no cluster, the cluster lock not taken in time, or preflight failed | |
| the captain | the soak recipe | `just soak *args` over `scripts/soak.sh` in `just/characterize.just` | `shakedown`, `rehearsal`, `run`, `export`, `abort`; exit 0 the run completed, 1 a criterion failed, 2 usage, 4 refused by preflight, 5 aborted as infrastructure | |
| the captain, #10, #8, #2 | the reports | `docs/characterization/<date>-<preset>-<point>-<git sha>.{json,md}` | `contracts/baseline` v1 | 1 |
| the captain | the node-size table and the host statement | `docs/characterization/node-sizes.md` | one row per variant of section 4 N.1 and N.2, the host statement of the epic (the host class and memory pressure), each row linked to its report | |
| the captain | the soak results write-up | `docs/characterization/soak-<date>.md` from a template in `docs/characterization/templates/` | the 15 criteria with value, bound and source, the timetable as run, aborts, `revisit` links | |
| #15 | the real-load use of the library | `packages/characterize/src/dsy_characterize/soak/timetable.py` | consumes `Cluster` and the catalogue only; no new injector | |

## 3. Lanes

| Lane | Worker count | Owns (path globs, exclusive) | Issues | Needs |
| --- | --- | --- | --- | --- |
| 0 | 1 | `contracts/baseline/**`; `packages/characterize/pyproject.toml`, `packages/characterize/src/dsy_characterize/{__init__,__main__,model,registry,gen}.py`, `packages/characterize/tests/{test_baseline_contract,test_registry}.py`; `scripts/characterize.sh`, `scripts/soak.sh` (stubs); `just/characterize.just`, the `import` line of the root `justfile`, the removal of the recipe from `just/acceptance.just:10-11`; the `characterize` marker of the root `pyproject.toml` (with the workspace entry and dev dependency) and its row in `scripts/lib/tiers.sh` and `scripts/tiers.test.sh`; `packages/characterize/tests/test_recipe_stubs.py`, the two scripts in `packages/acceptance/tests/test_lock_exit.py`, `uv.lock`, and the one-line updates of `docs/dev-setup.md` and `docs/acceptance-ladder.md`; the glossary rows; the row in `docs/contracts.md`, `docs/architecture/15-contracts.drawio` and its export; `docs/characterization/README.md`; `packages/characterize/src/dsy_characterize/soak/__init__.py`, `packages/characterize/tests/conftest.py` | 0.1, 0.2, 0.3 | the spec merged |
| H | 1 | `packages/characterize/src/dsy_characterize/harness/**`, `packages/characterize/tests/harness/**`; `scripts/characterize-preflight.sh` | H.1, H.2, H.3 | 0 |
| R | 1 | `packages/characterize/src/dsy_characterize/report/**`, `packages/characterize/tests/report/**`; the replacement of `scripts/characterize.sh` and the recipe lines of `just/characterize.just` | R.1, R.2, R.3 | 0; H.1 and H.2 for the preflight result and the limit signals R.1 reads |
| P | 1 | `packages/characterize/src/dsy_characterize/points/**`, `packages/characterize/tests/points/**`; `packages/loadgen/src/dsy_loadgen/presets/characterize-*.yaml`; `docs/characterization/points.md` | P.1, P.2, P.3, P.4 | 0, R.2, H.1; #14 and #13 closed |
| N | 1 | `packages/characterize/src/dsy_characterize/nodesize/**`, `packages/characterize/tests/nodesize/**`; `docs/characterization/node-sizes.md` | N.1, N.2, N.3 | 0, H.2, H.3, R.1; N.2 needs P.1 for the slot scale and the replicas revisit [#1064](https://github.com/AndoNorth/disyard/issues/1064) |
| S | 1 | `packages/characterize/src/dsy_characterize/soak/{scenario,criteria}/**`, `packages/characterize/tests/soak/{scenario,criteria}/**`, the recorded fixtures under `packages/characterize/tests/soak/fixtures/**`; `packages/loadgen/src/dsy_loadgen/presets/soak-*.yaml` | S.1, S.2, S.3 | 0; #14 closed; #18 lane 0 for the `paced_sim` preset keys |
| D | 1 | `packages/characterize/src/dsy_characterize/soak/timetable.py`, `packages/characterize/tests/soak/test_timetable.py`, `packages/characterize/tests/soak/test_pause.py` | D.1, D.2 | 0; #15 lane 0 (the catalogue) and lane I (annotations); S.1 |
| Q | 1 | `packages/characterize/src/dsy_characterize/soak/{runner,abort,export}.py`, `packages/characterize/tests/soak/{test_runner,test_abort,test_export}.py`; `scripts/soak.sh` (replacing the stub); `docs/characterization/templates/**`; `docs/runbooks/soak.md` and its index line in `docs/runbooks/README.md` | Q.1, Q.2, Q.3 | 0, H.1, S.1, D.1 |
| V | 1 | `docs/characterization/{soak-*.json,soak-*.md,baselines.md,unmeasured.md}`, `docs/delivery/epics/24-characterization-soak-evidence/**` | V.1, V.2, V.3, V.4 | the lanes in section 5; #15 and #18 closed for V.3 |

Shared-file rules:
- `justfile` is touched once, by lane 0, to add `import 'just/characterize.just'` (`method.md:83`); no lane edits it again. `just/acceptance.just` loses the `characterize` recipe in 0.3 and is otherwise not touched.
- `scripts/characterize.sh` and `scripts/soak.sh` are stubs from lane 0; R replaces the first and Q the second. `just/characterize.just` holds the recipe lines of both; lane R edits the `characterize` lines and lane Q the `soak` lines, in separate blocks so the merges do not overlap.
- `packages/characterize` is split by folder: lane 0 owns the model and registry files, H the harness, R the report, P the points, N the node-size rows, S, D and Q the soak files named in the table; a file is edited only by the lane in the table.
- `packages/loadgen/src/dsy_loadgen/presets/` belongs to #14; this epic adds only files named `characterize-*.yaml` (lane P) and `soak-*.yaml` (lane S), which no #14 file uses, and edits no other preset. A name collision is resolved by a `contract-change` PR of `contracts/load`, with the consumer issues in a comment (`method.md:62`).
- `contracts/baseline/**` is written once by 0.1; after the pin a lane that finds a wrong field opens a `contract-change` PR touching `contracts/baseline/` only, with a comment that lists the consumer issues; a field of the report or soak result also changes `dsy_characterize/model.py` and the regenerated schema, the exception that `docs/contracts.md` states for a generated schema.
- A dated report under `docs/characterization/` (`<date>-<preset>-<point>-<git sha>.{json,md}`) is owned by the issue whose PR commits it and is never edited by hand afterwards; `docs/characterization/node-sizes.md` is lane N's, `points.md` lane P's, `baselines.md` (the accepted baseline per preset and host class) and `unmeasured.md` lane V's, and `README.md` lane 0's.
- The `scripts/check-characterization.sh` check belongs to lane R (R.3) and runs from the `characterize` recipe's `check` form and the exit test; it is not wired into `just pre-pr`, so no shared file changes.
- A dependency line in `packages/characterize/pyproject.toml` may be added by any lane that needs it, in the PR that needs it; no other line of that file changes after lane 0.
- `deploy/**`, `contracts/tenancy/**`, `contracts/job/**` and every other product path are not edited by any lane. A number the report shows wrong (a cap, a memory limit) is a value PR of the owning epic, filed from the report and not part of #16's PRs.
- `uv.lock` is rerun with `uv lock` after a rebase and never resolved by hand, and a dependency lands in the PR that needs it; `docs/contracts.md`, `docs/architecture/15-contracts.drawio` with its export and `uv.lock` are also touched by #15's and #18's lane 0, and whichever lane 0 merges later rebases and reruns `scripts/export-diagrams.sh`.
- Nothing in this epic touches the paths #15 owns (`contracts/scenario/**`, `packages/faults/**`, `packages/acceptance/src/dsy_acceptance/failures/**`, `just/failures.just`) or the paths #18 owns (`contracts/checkpoint/**`, `packages/acceptance/src/dsy_acceptance/checkpoint/**`, `scripts/checkpoint-e2e.sh`); lane D and lane Q call the `Cluster` interface and the catalogue and never edit them.

## 4. Issues

The 28 lane issues are filed from the approved spec, labelled `epic:16`, `lane:<x>` and `tier:T<n>`, and are sub-issues of [#16](https://github.com/AndoNorth/disyard/issues/16), with the `revisit` child of #10 ([#1064](https://github.com/AndoNorth/disyard/issues/1064)) that Q1 chose.
Each issue holds its scope, owned paths, acceptance criteria and needs, in the [lane issue template](../../../.github/ISSUE_TEMPLATE/lane-issue.md), and the issue is the source of truth after filing.
The issues of lane 0 and lane R carry the careful-review note of section 0.1.
Done means, for every issue: `nix develop -c just pre-pr` green on the branch (or `just ci --checks` and the named shards when it asks for the full run), the output of the named tests pasted in the PR, the CI `check` job green, and nothing outside Owns and the shared files changed.
A report is committed in the PR that produced it, passes `contracts/baseline/check.sh`, and states in its header the preset, the host class and whether `slots_drifted` or `single_run` applies.
Every T2 acceptance line is run on a cluster the worker started, under the cluster lock, and quotes the report or the log it reads.

| Issue | Title | Needs |
| --- | --- | --- |
| [#1036](https://github.com/AndoNorth/disyard/issues/1036) | 0.1 Contract `contracts/baseline` v1 | the spec merged |
| [#1037](https://github.com/AndoNorth/disyard/issues/1037) | 0.2 `packages/characterize` skeleton, the model and the point registry | 0.1 [#1036](https://github.com/AndoNorth/disyard/issues/1036) |
| [#1038](https://github.com/AndoNorth/disyard/issues/1038) | 0.3 Recipes, marker, glossary and the contracts map | 0.2 [#1037](https://github.com/AndoNorth/disyard/issues/1037) |
| [#1039](https://github.com/AndoNorth/disyard/issues/1039) | H.1 Preflight | lane 0 |
| [#1040](https://github.com/AndoNorth/disyard/issues/1040) | H.2 The limit detector | lane 0 |
| [#1041](https://github.com/AndoNorth/disyard/issues/1041) | H.3 The Temporal-only harness | H.2 [#1040](https://github.com/AndoNorth/disyard/issues/1040) |
| [#1042](https://github.com/AndoNorth/disyard/issues/1042) | R.1 The raw-data collector and the recipe | lane 0, H.1 [#1039](https://github.com/AndoNorth/disyard/issues/1039), H.2 [#1040](https://github.com/AndoNorth/disyard/issues/1040) |
| [#1043](https://github.com/AndoNorth/disyard/issues/1043) | R.2 Repeats, the noise flag and the environment flags | R.1 [#1042](https://github.com/AndoNorth/disyard/issues/1042) |
| [#1044](https://github.com/AndoNorth/disyard/issues/1044) | R.3 The renderer, the comparison and `docs/characterization/` | R.2 [#1043](https://github.com/AndoNorth/disyard/issues/1043) |
| [#1045](https://github.com/AndoNorth/disyard/issues/1045) | P.1 Throughput and latency sweeps | lane 0, R.2 [#1043](https://github.com/AndoNorth/disyard/issues/1043), H.1 [#1039](https://github.com/AndoNorth/disyard/issues/1039); #15 lane 0 and lane I for `Cluster.scale` (a `FakeCluster` until then) |
| [#1046](https://github.com/AndoNorth/disyard/issues/1046) | P.2 Compile and aggregate cost | P.1 [#1045](https://github.com/AndoNorth/disyard/issues/1045) |
| [#1047](https://github.com/AndoNorth/disyard/issues/1047) | P.3 Cap saturation and control plane cost | P.1 [#1045](https://github.com/AndoNorth/disyard/issues/1045) |
| [#1048](https://github.com/AndoNorth/disyard/issues/1048) | P.4 Footprint | P.1 [#1045](https://github.com/AndoNorth/disyard/issues/1045) |
| [#1049](https://github.com/AndoNorth/disyard/issues/1049) | N.1 The Temporal-only node-size rows | H.3 [#1041](https://github.com/AndoNorth/disyard/issues/1041), R.1 [#1042](https://github.com/AndoNorth/disyard/issues/1042) |
| [#1050](https://github.com/AndoNorth/disyard/issues/1050) | N.2 The whole-platform row, a 16 h window at full load | N.1 [#1049](https://github.com/AndoNorth/disyard/issues/1049), P.1 [#1045](https://github.com/AndoNorth/disyard/issues/1045); [#1064](https://github.com/AndoNorth/disyard/issues/1064) (the answer to Q1) |
| [#1051](https://github.com/AndoNorth/disyard/issues/1051) | N.3 The node-size table and the host statement | N.2 [#1050](https://github.com/AndoNorth/disyard/issues/1050) |
| [#1052](https://github.com/AndoNorth/disyard/issues/1052) | S.1 Soak scenario files | lane 0, P.1 [#1045](https://github.com/AndoNorth/disyard/issues/1045) (the measured saturation rate that sets the steady rate; `dsy-load calibrate` sets it until then); #18 lane 0 |
| [#1053](https://github.com/AndoNorth/disyard/issues/1053) | S.2 Criteria C1 to C8 and their recorded fixtures | lane 0, S.1 [#1052](https://github.com/AndoNorth/disyard/issues/1052) |
| [#1054](https://github.com/AndoNorth/disyard/issues/1054) | S.3 Criteria C9 to C15 | S.2 [#1053](https://github.com/AndoNorth/disyard/issues/1053); #15 lane 0 and #18 lane 0 for the contract fields (a recorded catalogue entry stands in until then) |
| [#1055](https://github.com/AndoNorth/disyard/issues/1055) | D.1 The disruption timetable generator and annotations | lane 0, S.1 [#1052](https://github.com/AndoNorth/disyard/issues/1052); #15 lane 0 (the catalogue) and lane I (the real `Cluster`) |
| [#1056](https://github.com/AndoNorth/disyard/issues/1056) | D.2 The deliberate pause of the long job | D.1 [#1055](https://github.com/AndoNorth/disyard/issues/1055); #18 lane 0 and the lane that builds `fail_at_97_patch_resume` |
| [#1057](https://github.com/AndoNorth/disyard/issues/1057) | Q.1 The soak runner | lane 0, H.1 [#1039](https://github.com/AndoNorth/disyard/issues/1039), S.1 [#1052](https://github.com/AndoNorth/disyard/issues/1052), D.1 [#1055](https://github.com/AndoNorth/disyard/issues/1055); [#1064](https://github.com/AndoNorth/disyard/issues/1064) for the T2 shakedown on two slots |
| [#1058](https://github.com/AndoNorth/disyard/issues/1058) | Q.2 Abort rules and the preflight hook | Q.1 [#1057](https://github.com/AndoNorth/disyard/issues/1057) |
| [#1059](https://github.com/AndoNorth/disyard/issues/1059) | Q.3 Scheduled evidence export and the results template | Q.1 [#1057](https://github.com/AndoNorth/disyard/issues/1057) |
| [#1060](https://github.com/AndoNorth/disyard/issues/1060) | V.1 The first baseline and the unmeasured-number sweep | P.1 [#1045](https://github.com/AndoNorth/disyard/issues/1045) to P.4 [#1048](https://github.com/AndoNorth/disyard/issues/1048), N.3 [#1051](https://github.com/AndoNorth/disyard/issues/1051) |
| [#1061](https://github.com/AndoNorth/disyard/issues/1061) | V.2 Shakedown, rehearsal and threshold tuning | V.1 [#1060](https://github.com/AndoNorth/disyard/issues/1060), Q.3 [#1059](https://github.com/AndoNorth/disyard/issues/1059), S.3 [#1054](https://github.com/AndoNorth/disyard/issues/1054), D.2 [#1056](https://github.com/AndoNorth/disyard/issues/1056) |
| [#1062](https://github.com/AndoNorth/disyard/issues/1062) | V.3 The weekend soak and the write-up | V.2 [#1061](https://github.com/AndoNorth/disyard/issues/1061); #15 closed; #18 closed |
| [#1063](https://github.com/AndoNorth/disyard/issues/1063) | V.4 The max-load window and the FIFO and fairness review | V.2 [#1061](https://github.com/AndoNorth/disyard/issues/1061); V.3 [#1062](https://github.com/AndoNorth/disyard/issues/1062), whose run holds the window (Q2) |

### N.2 as rescoped

N.2 ([#1050](https://github.com/AndoNorth/disyard/issues/1050)) is one run on preset `soak` with observability on and no preset switch: a saturating level 0 scenario through the dispatch API, held at 100 jobs in flight, on the slots the preset sets, for 16 hours or 100,000 jobs, whichever ends first. At the end the run cancels what is left and the reconcile counts it `stopped_expected`.
It takes the cluster lock for the whole 16 h and announces the run to the other tasks that need the cluster before it takes it.
It takes the lock through `characterize.sh`, restores the pools to the preset's slots as the soak runner does, and reuses the soak runner's preflight, slot check, component monitor and readers; it runs none of the soak's criteria export, because the 16 hours sit inside Temporal's 24 hour retention, and its own loop only reads the figures the report needs.
The report records the jobs completed, the jobs per second, the peak memory and disk of each long-lived component, each store's growth per 10,000 jobs projected to 100,000 (marked estimate), `first_limit` or none, the slot counts, the flags, and the throughput of the last quarter beside the first with the host load of each quarter; its reconcile shows no lost, duplicated or unknown job.
The jobs completed are compared with 16 h times the two-slot saturation rate of the throughput report, and the report explains a difference over 25 percent.
A run that ends as an infrastructure abort is recorded as such and is no row.
N.3 ([#1051](https://github.com/AndoNorth/disyard/issues/1051)) generates the node-size table's whole-platform row from this report.

## 5. Order, stubs and spikes

```
spec merged + #13 closed -> 0.1 -> 0.2 -> 0.3                       (lane 0, merges alone)
lane 0 -> H.1
lane 0 -> H.2 -> H.3 -> N.1                                         (H.2 needs lane 0 only)
lane 0, H.1, H.2 -> R.1 -> R.2 -> R.3
lane 0, R.2, H.1 (#15 lane 0 and I for Cluster.scale) -> P.1 -> P.2, P.3, P.4
H.3, R.1 -> N.1;  N.1, P.1, revisit of #10 -> N.2 -> N.3
lane 0, P.1 (or calibrate), #18 lane 0 -> S.1 -> S.2 -> S.3
lane 0, S.1, #15 lane 0 and I -> D.1 -> D.2 (needs #18 lane 0 and its pause mechanism)
lane 0, H.1, S.1, D.1 -> Q.1 -> Q.2, Q.3
P.1..P.4, N.3 -> V.1 -> V.2 (V.1, Q.3, S.3, D.2) -> V.3 (#15, #18 closed) -> V.4   (V.1 needs N.3)
exit test after all of the above
```

- Lane 0 merges first and alone (`method.md:57`): 0.1, 0.2 and 0.3 merge in order, and every other lane starts after 0.3.
- Within a lane issues merge in the order shown, and across lanes any order works, except where an issue names a `Needs`.
- The order answer is deps-first (section 0.1): the characterization lanes (H, R, P, N) wait for #14 and #13 only, and run while #15 and #18 build; the soak lanes S, D and Q wait for the contracts of #15 and #18 that section 2 names, and V.3 waits for both to close. This is the order the captain chose, and it is why the soak lanes' T0 logic is written against `FakeCluster` and the recorded catalogue entry.
- The cluster is single-owner: P, N and V runs, #15's scenario runs and #18's T2 runs share `/tmp/dsy-cluster.lock` and queue. The long runs (N.2's 16 h window, V.2's 6 h, V.3's 72 h) hold the lock for their whole length; the lane issues of other epics that need the cluster wait, so the worker announces a long run to the others before taking the lock, as `scripts/e2e.sh` says of its loop.
- Stubs, each with a conformance test that runs against the stub and against the real thing:
  - the point stubs (0.2) exit 3 with `not implemented: owned by #<issue>`; each point issue replaces its stub and flips its stub test.
  - `scripts/characterize.sh` and `scripts/soak.sh` (0.3) exit 3 with `not implemented: owned by #<issue>` (R.1 and Q.1); R.1 and Q.1 replace them and flip their `STUB` tests.
  - `FakeCluster` of #15 stands in for the real injectors in D and Q's T0 tests; D.1 and Q.1 each run the same disruption loop against `FakeCluster` at T0 and one entry against the real library at T2, so the fake's behaviour is the real one's.
  - the recorded catalogue entry and recorded checkpoint fields (S.3, D.2) stand in until `contracts/scenario` v1 and `contracts/checkpoint` v1 exist; a test fails when the real contract is present and the record differs.
- Spikes: none gate a lane. Three facts are ordinary first acceptance lines and not spikes: whether two simulate pods fit the two simulate nodes of `soak` (P.1), whether the package mirror runs on `soak` (S.1) and the stalled-run signals of H.2.
- Revisit issues: one is filed with the lane issues, the child of #10 that Q1 chose ([#1064](https://github.com/AndoNorth/disyard/issues/1064)); it blocks N.2 and the T2 part of Q.1. A criterion that fails is filed by the run that finds it as a `revisit` of the owning epic and holds #16's close (section 0.2); a value PR that the numbers argue for is filed from the reports and does not hold the close.
- What #16 takes from #15 and #18: the catalogue ids, the `Cluster` interface and the annotations of #15; `paced_sim`, the checkpoint contract, the `long` preset, the 60 h validator bump and the `fail_at_97_patch_resume` mechanism of #18 ([#18 spec, section 5](22-checkpoint-resume.md#5-order-stubs-and-spikes)); the upload times of the checkpoint wrapper (K.2) are read from #18's events by P.4's footprint report and by C13.
- Where the plan said otherwise, the changes are in section 0.1 (the row's duration, and the Temporal-only harness being rebuilt) and section 1.2.

## 6. Test delta

| Test | Tier | Added by | Notes |
| --- | --- | --- | --- |
| baseline contract loader, vectors, metric names | T0 | 0.1 | fails when a vector breaks or a query names a metric that moved |
| point registry and stubs | T0 | 0.2 | a duplicate name raises, every stub exits 3 |
| preflight refusals | T0 | H.1 | recorded inputs per refusal |
| limit detector over recorded series | T0 | H.2 | the stalled case is a real run's series, where an OOM-only detector reports nothing |
| Temporal-only harness | T1 | H.3 | 500 jobs on throwaway containers |
| collector, repeats, flags, renderer, comparison | T0 | R.1 to R.3 | worked examples from the inputs in each test |
| the seven points and the node-size rows | T2 | P.1 to P.4, N.1, N.2 | marker `characterize`, tier row in `scripts/lib/tiers.sh`, on demand only |
| node-size table generator | T0 | N.3 | each cell equals its report |
| scenario files validation | T0 | S.1 | `dsy-load validate` and the tenancy names |
| criteria C1 to C15 | T0 | S.2, S.3 | a passing and a failing recorded fixture each |
| timetable generator, pause, abort rules, export schedule | T0 | D.1, D.2, Q.2, Q.3 | seeded, with the first and last hour rule and the retention rule |
| runner loop against `FakeCluster` | T0 | Q.1 | a compressed loop over recorded evidence |
| shakedown, rehearsal, soak, max-load window | T2 | V.2 to V.4 | marker `characterize`; hours to days |

New helper scripts: `scripts/characterize.sh`, `scripts/characterize-preflight.sh`, `scripts/check-characterization.sh`, `scripts/soak.sh`, `contracts/baseline/check.sh`; no other script.
Tier and shard: the T2 points and the soak need the cluster and sit outside the unit and integration tiers; `packages/characterize` sits in a shard (`scripts/ci-shards.sh`), and the issues name a shard move only if the package adds more than 30 s [estimate]. No hosted CI job runs a point or the soak (section 0.2).
Left untested, and why: extrapolation to a larger cluster (the epic's own risk), a node size above the desktop (no host), a CPU-throttling-free soak (the preset's 6 CPUs sit under the host's 8, but the node caps still throttle and the report flags it), `history.cacheTTL`, split service pods and larger payloads (the epic lists them as later experiments), and the disruptions that need a product change (a package index outage if S.1 finds no mirror).
Mutation efficacy: the comparison of R.3, the limit detector of H.2 and the 1.2 bound of C5 are the three places where a wrong number would make a result look right; the weekly pilot of #695 can target them, and the PR of each names the one mutant its test is written to kill.

## 7. Exit test

Run on a clean export of `main`, on the desktop, on a deployed `ci` cluster and then a `soak` cluster, by a worker who did not write the lanes (`method.md:68`).
Each step names its command, its expected result and its evidence file under the PR or `docs/delivery/epics/24-characterization-soak-evidence/` [proposal].
Steps 4 to 7 are the lanes' own runs, so the exit test checks that their reports and results exist and are valid, and re-runs the shakedown and one point only; it does not repeat the 72 h run or the 16 h platform row.

| # | Command | Expected | Evidence |
| --- | --- | --- | --- |
| 1 | `nix develop -c contracts/baseline/check.sh` on each committed report in `docs/characterization/` (`--as report`) and on the soak result (`--as soak`), then `scripts/check-contracts-map.sh` and `scripts/export-diagrams.sh --check` | every report and the result valid, the map and diagrams clean | the output blocks |
| 2 | `nix develop -c scripts/check-characterization.sh` and `scripts/check-links.sh` | exit 0, each Markdown is the render of its JSON, every link resolves | the output |
| 3 | `nix develop -c just up`, then `nix develop -c just characterize --list` and `just characterize throughput` on preset `ci` with the smoke-size subset | the subset runs and writes a report flagged `single_run` or with its repeats; exit 0 | the report |
| 4 | the baseline reports of V.1 and the node-size table of N.3 | each of the seven points has a report with the header of section 2, the table has a row for each variant, the first accepted baseline is recorded in `docs/characterization/baselines.md` | the reports and the table |
| 5 | `nix develop -c just soak shakedown` on preset `soak` | a result with all 15 criteria, a timetable with its annotations on Grafana; about 30 minutes | the result and a Grafana annotation read |
| 6 | the soak result and the write-up of V.3 and the window of V.4 | 15 criteria each with value, bound and source; every failed criterion is `defect` or `explained` with a link; a defect has a `revisit` issue; no report breaks an invariant without being a failure report | the result and the write-up |
| 7 | `nix develop -c scripts/check-guarantees.sh` of #15 and a read of `docs/guarantees.md` | the soak's C1, C2 and C13 are cited as the long-run evidence of the guarantees, with no `not held` item left without its revisit link | the output |
| 8 | `nix develop -c just pre-pr`, and `nix develop -c just ci --checks` | green | the `== unit tests:` and `== integration tests:` lines |

Steps 3 and 5 run under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1`, one at a time, on a cluster the worker started with `just up` and stops with `just nuke` afterwards.

## 8. Parallelism and cost

All figures are estimates.
- Phase 0: 1 worker (lane 0), about 1.5 days.
- Phase 1: lane H first, about 3 days (the harness is rebuilt, not copied); R, P, S and N follow in parallel, 4 workers, about 3 to 5 days each; D and Q start when #15's lane 0 and lane I and S.1 are merged, 2 workers, about 3 days each.
- Cluster time, in order: N.1's six rows about 5 h on the harness (no cluster, but the host is busy); P.1 to P.4 about 3 to 5 h each with three repeats; N.2 16 h at full load on the slots of preset `soak` (section 1.2); V.1 re-runs the points once for the baseline, about 2 days; V.2 about 8 h; V.3 72 h; the max-load window 6 h inside it.
- Host constraints: the cluster is single-owner and the host is the desktop of section 0.1. The long runs hold the cluster lock for hours to 3 days, so no other T2 run of #15 or #18 runs meanwhile; the worker announces each long run, and the schedule puts V.3 after #15 and #18 have closed so their runs are not waiting on it.
- Cost: the 16 h platform row is the largest single cost of the characterization lanes; V.3 is 72 h of wall clock, plus a rehearsal and a shakedown, so the soak path from V.1 to V.4 is about 6 days of cluster time [estimate].
- Lane issues: 28 (0: 3, H: 3, R: 3, P: 4, N: 3, S: 3, D: 2, Q: 3, V: 4), plus the `revisit` child of #10 that Q1 chose, [#1064](https://github.com/AndoNorth/disyard/issues/1064).
- Careful review: the lane issues of lane 0 and lane R are filed with the careful marker (section 0.1, careful), because they pin `contracts/baseline` v1 and the first report format.

## 9. Closure

Filled at the exit test of 2026-12-25.
- Commit: `41b073d6` on `main`, CI runs [51787624887](https://github.com/AndoNorth/disyard/actions/runs/51787624887) and [51787624882](https://github.com/AndoNorth/disyard/actions/runs/51787624882).
- Exit test: run by a worker who did not write the lanes, on the desktop, steps 4 and 6 read from the committed reports.
  1. All 18 reports of `docs/characterization/` pass `contracts/baseline/check.sh --as report`, the soak result passes `--as soak`, `check-contracts-map.sh` and `export-diagrams.sh --check` exit 0.
  2. `check-characterization.sh` (18 reports) and `check-links.sh` exit 0.
  3. On preset `ci` with observability on, `just characterize --list` names eight points and `just characterize --repeats 1 throughput` exited 0, flagged `single_run` and `cpu_throttled`.
  4. Each of the seven points and the node-size table have their reports, and `baselines.md` has the first accepted baseline.
  5. After one switch of the cluster to preset `soak` with observability on, `just soak shakedown` ran 30 minutes and wrote a result and a timetable that both pass the contract check, with a Grafana annotation for the start, each load and the end. It read 15 criteria: 12 pass, C5 (1.26 against 1.2) and C12 (0.83 against 0.9) fail as explained, C14 is `abort` because a rehearsal runs no pause, so the run exits 5. Its one disruption, `engine_tempdb_long`, was recorded `not_reachable` and injected nothing, see the revisit below.
  6. The 72 h result of 2026-12-20 reports 15 criteria, each with value, bound and source; the four failures (C2, C5, C10, C13) are `defect` with a revisit issue each.
  7. `check-guarantees.sh`: 0 of 63 ids pending; C1, C2 and C13 are cited as the long-run evidence and no `not held` item lacks its revisit link.
  8. `just pre-pr` and `just ci --checks` exit 0; `just pre-pr` ran `== unit tests: none` and `== integration tests: none` because this change touches no package.
- What was learned and what moved:
  - The soak result of 72 h held C1, C3, C4, C6 to C9, C11, C12, C14 and C15 and failed four criteria. C2 was a count error, fixed by [#1273](https://github.com/AndoNorth/disyard/pull/1273) and read on `ci` with `ckpt_fail_at_97_patch_resume` (one commit per resume); [#1232](https://github.com/AndoNorth/disyard/issues/1232) is closed on that run, and the 60 h job's attempt 2 of `c0-build` stays unproven until a soak's export carries the event times.
  - [#1211](https://github.com/AndoNorth/disyard/issues/1211) (control during an engine outage) closed by [#1266](https://github.com/AndoNorth/disyard/pull/1266), and [#1233](https://github.com/AndoNorth/disyard/issues/1233) (the artifact reaper's heartbeats) by [#1256](https://github.com/AndoNorth/disyard/pull/1256).
  - Closed before this exit test: [#1231](https://github.com/AndoNorth/disyard/issues/1231) (C5 and the OOM kill) and [#1234](https://github.com/AndoNorth/disyard/issues/1234) (C13, epic #18); their fixes are read by the next soak. Still open: [#1215](https://github.com/AndoNorth/disyard/issues/1215) (schedule-to-start alert) and [#1276](https://github.com/AndoNorth/disyard/issues/1276).
  - [#1276](https://github.com/AndoNorth/disyard/issues/1276) was found here: the live soak runner passed only `worker_crash_hard` as an injector, so the 72 h run injected 2 of its 14 planned disruptions and recorded the other 12 `not_reachable`. Its C1, C2 and C13 evidence holds for two hard crashes, not for the engine outages, the rollout or the poison messages. It is fixed, see the addendum below.
  - A second 72 h soak, which would read #1233 gone, C13 per crash, C8 per-job window waits and C5 after #1231, runs after the proof of concept, and so does the wiring of #1276 that it needs.
  - Q1 settled as `preset_replicas`, Q2 as `one_run`: the first soak run was 72 h, with the max-load window inside it. The node-size table and the throughput and latency baselines are in `docs/characterization/baselines.md`.
- Architecture note: no measured limit changed a picture, so no diagram changed and `scripts/export-diagrams.sh --check` is clean.

Closure addenda, one dated line each, added after close when a `revisit` child issue is filed against this epic:
- 2026-12-26, [#1276](https://github.com/AndoNorth/disyard/issues/1276): the soak runner now passes an injector for every disruption its timetable plans (`soak/injectors.py`), each doing only the fault and waiting for the platform to be whole again. Wiring the catalogue's own scenarios first stalled the run, because their own jobs queue behind the soak's load for longer than any bound. A rerun of `just soak shakedown` on preset `soak` recorded `engine_tempdb_long` as `pass`, the temporal database scaled to zero and back; the other 14 kinds were each run once live on the same cluster (`node_loss` took 437 s). The rerun read C5 (1.32 against 1.2) as in the first shakedown and C14 as `abort` as by design; its C4 fail (3 against 0) counts the three poison events of those single runs, which sat outside the timetable. The 72 h soak has not been rerun with the injectors, so C1, C2 and C13 still rest on two hard crashes until it is. A call cut before any response is now ledgered as ended instead of crashing the load generator.
