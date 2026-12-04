# Epic #16: System characterization and soak tests - breakdown

Status: draft, three decisions and the careful-review answer are settled in section 0.1 and two decisions are open in section 0.3; awaiting the captain's review of the spec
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
Section 0.3 asks two more decisions that the plan could not settle, because they follow from facts found while writing this spec, so five decisions are counted in all.
The review can change any settled answer or default, and section 0.2 says what a change would cost.

### 0.1 Settled by the captain's answers

**order (settled). Dependencies first.**
#14, #13, #15 and #18 come before the soak, so this spec pins the interfaces those epics have merged or specified, and lanes that need an unfinished epic say so in their `Needs`.
The characterization lanes (0, H, R, P, N) need only #14 and #13 and start when this spec merges and #13's close-out is done; the soak lanes (S, D, Q, V) wait for #15's lane 0 and #18's lane 0 where section 3 names them.

**host (settled). The desktop.**
Every row of the node-size table and the soak run on the desktop that holds the cluster, a WSL VM with 19.5 GiB of memory and 8 CPUs [plan], which is the size preset `soak` was fitted for (`memory_mib` 15,104 and `obs_memory_mib` 17,664 in `deploy/presets/soak.yaml` [read]).
The host class is part of a baseline's identity: a baseline compares only with a baseline of the same preset and host class (section 0.2).
The soak preset's node CPU limits sum to 20 CPUs against the 8 host CPUs [read], so every soak run carries the environment flag `cpu_oversubscribed` and its CPU figures describe this host only.

**standard_load (settled). Hybrid.**
The node-size table has about 6 Temporal-only rows from a harness, plus one whole-platform row on preset `soak`.
Temporal-only rows reproduce spike S3b's shape (2 tasks of 50 ms, 100 jobs in flight, Temporal and Postgres in containers, workers on the host) and vary its axes cheaply.
The whole-platform row runs 100,000 real jobs through the dispatch API, admission, placement, the pools and the store, and tells whether the platform as a whole holds the load.
The row's duration is re-derived in section 1.2 because the plan assumed two simulate slots and preset `soak` runs one: about 31 h on one slot and about 16 h on two [estimate].

**careful (settled). The lanes part gets a careful review.**
Lane 0 and the characterization lane R pin `contracts/baseline` v1, the report format that every later run, the comparison and the soak's results read.
The captain asked for a careful review of the lane issues' files and of the contract before lane 0 merges; the lane issues are filed with that note.

### 0.2 Defaults the spec states (changeable in this review)

The plan reported these defaults for the epic's open questions, and nothing in them is open.

- **Full characterization runs on `soak` only; `ci` runs a smoke-size subset.** The subset checks the harness, the cache keys and the stall detector at a small scale. The host class is part of a baseline's identity.
- **Reports live in `docs/characterization/` as JSON and Markdown, small files only; raw data stays outside the repository.** The folder name is `<date>-<preset>-<git sha>`, as the epic says.
- **Each point runs 3 times, and a point whose spread exceeds 10 percent is flagged noisy.** A node-size row runs once and is flagged `single_run`, because one row is hours (section 8).
- **Runs are on demand only; there is no nightly run.** The desktop is single-owner and no hosted runner deploys the stack (decision 22 of #13, recorded as D19 of the [observability spec](18-observability.md)).
- **A first accepted baseline comes before the soak.** Lane V.1 produces it, and V.3 refuses to start without one for the same preset and host class.
- **No automatic aggregate trigger.** Reading 100,000 jobs took 158.6 s [read, [load CLI evidence](21-load-cli-evidence/final/README.md)], so a trigger that reads the batch at the last job would be slower than the aggregate-only job that the submitter sends. P.2 records the aggregate cost and restates this.
- **The profiling cost spike (#641) folds into the footprint point.** P.4 measures the instrumented against the plain run and records the difference as a footprint row.
- **Every soak run is wall clock.** A shakedown or rehearsal may shorten timeouts, carries `rehearsal: true` and is refused by the baseline comparison, as in #15.
- **The first and the last hour of the soak hold no disruption, the disruptions are about 6 h apart and none overlap, and the max-load window holds none.** The timetable is seeded and recorded. A run marked `rehearsal` scales the rule to its length: the excluded windows are 10 percent of the run at each end and the spacing is a quarter of the run, so the 30-minute shakedown holds one disruption and the 6-hour rehearsal three.
- **A deliberate pause and resume uses the 60 h job itself.** A seeded `paced_sim` fault plus a patched resume, as #18's `fail_at_97_patch_resume` does, so the pause adds no job and takes no second slot.
- **The soak holds three 30-minute paced jobs beside the 60 h job.** "A few paced long jobs" is the 60 h job plus these three.
- **The store expiry check runs inside the soak on a scratch bucket.** The real windows are 14 and 28 days (`contracts/state/retention.yaml` [read]), which a 72 h run cannot observe, so Q.1 creates a scratch bucket `dsy-soakcheck` with a 1-day `Days` rule through the admin credentials that `just up` provides [unverified], writes one object into it at the start, reads it at hours 27 and 50 and deletes the bucket at the end; the spike saw only a past-dated `Date` rule expire (`docs/delivery/spikes/object-store.md:72` [read]), and the lifecycle job runs every 60 minutes and can be a day late (`object-store.md:73` [read]), so an object still present at hour 27 is not a failure and an object still present at hour 50 is reported as not observed. No product file and no real bucket rule changes.
- **Temporal's closed-workflow retention stays 24 h** (`#13` decision 28), and the runner exports evidence on a schedule so no data expires before it is read (Q.3).
- **A failed soak criterion is a defect unless an infrastructure abort cause or a preflight finding explains it.** The report names which; an unexplained failure becomes a `revisit` issue of the epic that owns the behaviour and holds #16's close.
- **The windows power and sleep settings of the desktop are a required action of the captain** before the weekend run (V.3); no lane changes the host's settings.
- **One independent read-only review stands in for the four spec review agents** that `docs/delivery/method.md:50` names, because `.claude/agents` holds no agent definitions [read].

### 0.3 Open questions

**Q1. How many simulate slots does preset `soak` run?**
Every pool Deployment has `replicas: 1` with a `Recreate` strategy (`deploy/workers/pool.star:131-132` [read]), and the `soak` Tilt profile reuses the `ci` module selection (`modules: ci` in `deploy/tilt/profiles.yaml` [read]), so `soak` runs one simulate pod, even though it has two simulate nodes.
The 60 h paced job would hold the only simulate slot for 60 of the run's 72 hours, so at most 12 slot-hours (17 percent) remain for short jobs, and "short jobs at about half of capacity" cannot happen [estimate, arithmetic in section 1.2].

Options for Q1:

| Value | Option | What it gives | What it gives up |
| --- | --- | --- | --- |
| `scale` (recommended, default) | The runner scales the simulate worker (and the compile worker for the sweep) to the node count through `Cluster.scale` of #15 and records the slot counts in the run header | Two simulate slots with no product change; the 60 h job leaves one slot of short load; the node-size row is about 16 h | The slot count is a runtime setting and not part of the preset, so the runner aborts as `infrastructure` if replicas drift; #15's `node_loss` expectation (the pod moves to the other node) needs a second pod on the other node, which the scaled state already has |
| `preset_replicas` | A `revisit` child of #10 makes the replica count follow the preset's slot file | Durable, and the preset states the slots | Changes a closed epic and #15's `node_loss` expectation, and delays the soak by one lane |
| `one_slot` | No change; the short mix shrinks to about 17 percent of one slot | Nothing to change or prove | The soak barely loads the platform, and the 100,000-job row takes about 31 h |

If no answer comes, the lanes build `scale`, and P.1 first proves two simulate pods start on the two simulate nodes of `soak` (whether the node memory of 768 MiB fits one 384 Mi slot pod per node, and whether any anti-affinity rule applies, is [unverified] and is P.1's first acceptance line).

**Q2. Are the steady phase and the max-load window one run or two?**
The epic proposes one 48 to 72 h run with a steady phase and a max-load phase.
The 60 h job is alive in both phases only in one run, and C7 and C8 (caps and queue wait under saturation) are exactly the criteria a live long job makes interesting.

Options for Q2:

| Value | Option | What it gives | What it gives up |
| --- | --- | --- | --- |
| `one_run` (recommended, default) | One 72 h run: steady, then a max-load window of about 6 h at hours 40 to 46 [proposal], while the 60 h job runs, with no disruptions, then steady | The long job crosses the saturation window and the criteria C7 and C8 are read with it alive; one bring-up | A defect in the max-load window ends or taints a 72 h run; V.4 is a window inside V.3 and not a separate run |
| `two_runs` | A 60 h weekend soak, then a separate max-load run of about 8 h | Each run is smaller and a failure costs less | The 60 h job never meets the saturation window, and the soak is two bring-ups and two baselines |

## 1. Goal and non-goals

Goal, from the epic: characterize the system and prove it is durable.
Characterization produces measured, repeatable numbers on the fixed cluster: the load against node sizes that held and the first limit that broke, throughput against workers, latency distribution, compile cost and saturation at the caps, each in one dated report in one fixed format.
The soak proves that multi-day jobs are durable and that the system stays correct under sustained maximum load, by the 15 criteria C1 to C15.

Non-goals, and where they go:
- Load generation (#14), injectors and the catalogue (#15), the metric series, dashboards and alerts (#13), workloads (#11), checkpoint behaviour (#18) and the smoke and acceptance levels (#17). Excluded by the epic.
- Tuning, capacity planning, autoscaling and multi-cluster. The report states numbers; a tuning decision belongs to the epic that owns the setting (a changed cap or a changed memory limit is a value PR of #8 or #2, filed from the report).
- Changing the behaviour a run finds wrong. A broken criterion is a `revisit` issue of the owning epic, and this epic records it.
- Changing the product to run the soak: no lane edits `deploy/**`, `packages/worker/**` or any other product path (section 3), and Q1's `preset_replicas` option would be a `revisit` of #10.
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
| The 100,000-job run takes "about 50 minutes at Temporal's 1 CPU" and the plan wrote "about 15 h per whole-platform row" | The 50 minutes is the Temporal-only harness at 32 to 34 jobs/s [read, spike S3b]. A whole-platform job costs 1.12 s on the one simulate slot (2,000 jobs in 2,235 s [read]), so 100,000 jobs take 112,000 s, about 31 h on one slot and about 16 h on two [estimate]. The plan's 15 h assumed two slots | Both figures are stated; the row's duration is set by Q1, and the hybrid total is about 5 h of harness rows plus the platform row, about 36 h on one slot or about 21 h on two [estimate] |
| Throughput against workers varies "slots per pool" | Every pool Deployment has one replica (`deploy/workers/pool.star:131` [read]); slots per pool is a runtime scale and not a preset key | P.1 varies it through `Cluster.scale` of #15 and records the slots in the header; a row with a drifted replica count is refused |
| "Job mix: mostly short jobs at about half of capacity, and a few paced long jobs, one of about 60 hours" | On one simulate slot the 60 h job leaves 12 of 72 slot-hours [estimate] | Q1; under `scale` the short mix is half of the other slot's measured saturation rate |
| The soak runs the package index outage "during a compile wave" | Preset `soak` has `mirror: false` (`deploy/presets/soak.yaml:43` [read]), but the Tilt module selection uses `modules: ci` and the mirror module lists `profiles: [ci]` (`deploy/mirror/module.yaml`, `deploy/tilt/profiles.yaml` [read]), so the Tilt run deploys the mirror on `soak` | What `mirror: false` controls (a host-side flag, not the in-cluster mirror) is [unverified]; S.1's first acceptance line reads the running `soak` cluster and the `compile_mirror_down` disruption is dropped from the timetable if the mirror is absent |
| Spike S3b's rows came from the reference harness | The harness code is not in the repository (the spike README lists results only [read]) | H.3 builds the Temporal-only harness from the spike's written setup; the rows are re-measured, not copied |
| A long job of about 60 hours; the epic's risks mention a 30-day job | The job limit is 7 days with a 48 h attempt and `class_threshold_s` 3,600 (`contracts/job/limits.yaml` [read]); #18's 60 h task needs the validator bump its lane makes | The soak uses 60 h and takes the bump from #18 (section 2) |
| Soak "one 48 to 72 hour run", with the max-load window as its own issue 18 | The epic lists the window as a separate detail issue | Q2; the default makes V.4 a window inside V.3 |
| "Memory ... Temporal's `memory.events` `max` stays flat" (C5) | No metric carries `memory.events` anywhere in the stack (`contracts/instrumentation` v9 [read]) | The harness and the runner read the cgroup file on the kind node with `docker exec` at a fixed interval (H.2); no metric is added |
| "Measurements come from the metric catalogue" | There is no task-level queue-wait metric; `approximate_backlog_age_seconds` is queue-level, and admission wait and placement time exist (`dsy_admission_wait_seconds`, `dsy_placement_place_seconds` [read]) | C8 and C9 read those three; P.1 records them as the latency parts it can, and states that schedule-to-start per task is not a series |
| Evidence "exported before retention expires" | Retention: Prometheus 10 d, Loki 10 d, Tempo 3 d, Pyroscope 3 d, Temporal closed workflows 24 h (`deploy/obs/**`, `#13` decision 28 [read]) | Q.3 exports on a schedule shorter than the shortest retention that a criterion reads (Temporal, 24 h; export every 6 h) |
| "`just characterize <point>` runs one point end to end" | The recipe is `just characterize` in `just/acceptance.just` over an exit-3 stub | 0.3 moves the recipe to `just/characterize.just`, as #15 does for `failures` |
| Open questions: host, presets, report location, repeats, nightly, first baseline, 100,000-job host, job shape, aggregate trigger, flaky-outcome owner | Settled in section 0.1 and 0.2, except the two of 0.3 | Section 0 |

Slot arithmetic [estimate], for one simulate slot over a 72 h run: 72 slot-hours exist, the 60 h job needs 60, and 12 remain, 17 percent.
Two slots give 144 slot-hours, 60 for the job and 84 for short jobs; "half of capacity" then reads against the one short-job slot's saturation rate, which P.1 measures.

## 2. Interfaces

### Consumes (each pinned to a version)

Open `revisit` child issues of earlier epics that block this epic's lanes are listed here too.
Numbers of the child issues are filled when the lane issues are filed (section 5).

| From | What | Pinned at | Stub used until it exists |
| --- | --- | --- | --- |
| #13 close-out | the metric series with fixed buckets, the dashboards, the alert rules, the query API and the annotation conventions; the "alerts proven under real disruption" and annotation items that #13 hands to #15 | `contracts/instrumentation` v9, `dsy_obs.query`, on `main` once #13 closes | none for the characterization lanes, which read what is on `main`; the soak lanes wait for the close |
| #14 `dsy-load`, `contracts/load` | `validate`, `plan`, `run`, `control`, `status`, `summary`, `reconcile`, `aggregate` and `calibrate`; arrival kinds `burst`, `steady`, `ramp` and `hold-depth`; the ledger and the reconcile classes; Grafana annotations tagged `load`; the lock rule (only `run`, `aggregate` and `calibrate --api` take the cluster lock, and every API command checks `/readyz` and exits 4 when not ready) | load contract version 1 | none, exists |
| #8 `contracts/tenancy` | tenants, classes and caps of `ci` and `soak`: `acme`, `e2e`, `steady` (quota 400), `flood` (1,000) and `long` (100), classes `urgent`, `standard` and `bulk`; open 2,000, global 1,000, short 1,000, long 100 (all estimate) | tenancy version 5 | none, exists |
| #2 `deploy/`, `just up`, `scripts/cluster/lock.sh`, `scripts/doctor.sh` | the presets, the slot files, the Tilt profiles and the cluster lock | preset contract version 5 | none, exists |
| #2 `deploy/presets/soak.yaml` | node resources of the soak size: 1 control plane, 1 infra node (6,144 MiB), 1 obs node, 2 compile nodes, 2 simulate nodes (768 MiB, 2 CPU) and 1 aggregate node; slots 250m CPU and 384 Mi for simulate (`ci` 512 Mi), 1 CPU and 1 Gi for compile and aggregate | on `main` | none, exists |
| #6 `contracts/temporal`, `deploy/temporal/values.json` | heartbeat 60 s, schedule-to-start 1,800 s, the 512 shards and the cache keys `history.hostLevelCacheMaxSize` (1,000) and `history.eventsCacheMaxSizeBytes` (32,768), both capped; chart 1.8.0 | temporal contract version 6 | none, exists |
| #3 `contracts/state`, `contracts/store`, `contracts/state/retention.yaml` | event rows, retention, the store's lifecycle rules and the bucket credentials | on `main` | none, exists |
| #11 `packages/workloads`, `packages/compile`, `packages/aggregate` | ladder levels, the digest function and expected summaries, the `fault` modes, the source bundles | on `main` | none, exists |
| #12 `contracts/artifact`, `packages/artifactindex` | the compile claim, the hash check | on `main` | none, exists |
| #17 `packages/acceptance`, `scripts/e2e.sh` | smoke must be green before a run; the quiet-cluster check | on `main` | none, exists |
| #15 `contracts/scenario`, `packages/faults` | the catalogue ids this spec's timetable names (`worker_crash_hard`, `scheduler_restart`, `broker_restart`, `engine_temporal_long`, `engine_appdb_long`, `compile_mirror_down`, `rollout_pool_worker`, `rollout_workflow_worker`, `node_loss`, the `poison_*` ids), the `Cluster` interface (`delete_pod`, `rollout_restart`, `scale`, `node_stop`, `node_start`, `wait_for`, `alerts`, `annotate`), `FakeCluster`, `kill.py`, `just failures`, `docs/guarantees.md` | scenario contract version 1, once lane 0 of #15 merges | the lanes D, Q and V write against `FakeCluster`; lane V waits for lane I of #15 |
| #18 `paced_sim`, `contracts/checkpoint` | `paced_sim` with `sim_seconds`, `pace`, `duty_cycle` and `seed`; the checkpoint contract (segments of 6 h, interval 600 s); the `long` preset on `paced_sim`; the 60 h task validator bump; `just checkpoint-e2e`; the `fail_at_97_patch_resume` mechanism | checkpoint contract version 1, once lane 0 of #18 merges (the directory does not exist on `main` yet [read]) | S.1 and D.2 write against the checkpoint spec; V waits for #18 to close |
| #10 `deploy/workers/pool.star` | one replica per pool, `Recreate` | on `main` | none; Q1 `preset_replicas` would add a `revisit` child here |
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
| the captain, #10, #8, #2 | the reports | `docs/characterization/<date>-<preset>-<git sha>.{json,md}` | `contracts/baseline` v1 | 1 |
| the captain | the node-size table and the host statement | `docs/characterization/node-sizes.md` | one row per variant of section 4 N.1 and N.2, the host statement of the epic (the host class and memory pressure), each row linked to its report | |
| the captain | the soak results write-up | `docs/characterization/soak-<date>.md` from a template in `docs/characterization/templates/` | the 15 criteria with value, bound and source, the timetable as run, aborts, `revisit` links | |
| #15 | the real-load use of the library | `packages/characterize/src/dsy_characterize/soak/timetable.py` | consumes `Cluster` and the catalogue only; no new injector | |

## 3. Lanes

| Lane | Worker count | Owns (path globs, exclusive) | Issues | Needs |
| --- | --- | --- | --- | --- |
| 0 | 1 | `contracts/baseline/**`; `packages/characterize/pyproject.toml`, `packages/characterize/src/dsy_characterize/{__init__,__main__,model,registry}.py`, `packages/characterize/tests/{test_baseline_contract,test_registry}.py`; `scripts/characterize.sh`, `scripts/soak.sh` (stubs); `just/characterize.just`, the `import` line of the root `justfile`, the removal of the recipe from `just/acceptance.just:10-11`; the `characterize` marker of `packages/characterize/pyproject.toml` and its row in `scripts/lib/tiers.sh`; the glossary rows; the row in `docs/contracts.md`, `docs/architecture/15-contracts.drawio` and its export; `docs/characterization/README.md`; `packages/characterize/src/dsy_characterize/soak/__init__.py`, `packages/characterize/tests/conftest.py`, `packages/characterize/tests/soak/conftest.py` | 0.1, 0.2, 0.3 | the spec merged |
| H | 1 | `packages/characterize/src/dsy_characterize/harness/**`, `packages/characterize/tests/harness/**`; `scripts/characterize-preflight.sh` | H.1, H.2, H.3 | 0 |
| R | 1 | `packages/characterize/src/dsy_characterize/report/**`, `packages/characterize/tests/report/**`; the replacement of `scripts/characterize.sh` and the recipe lines of `just/characterize.just` | R.1, R.2, R.3 | 0; H.1 and H.2 for the preflight result and the limit signals R.1 reads |
| P | 1 | `packages/characterize/src/dsy_characterize/points/**`, `packages/characterize/tests/points/**`; `packages/loadgen/src/dsy_loadgen/presets/characterize-*.yaml`; `docs/characterization/points.md` | P.1, P.2, P.3, P.4 | 0, R.2, H.1; #14 and #13 closed |
| N | 1 | `packages/characterize/src/dsy_characterize/nodesize/**`, `packages/characterize/tests/nodesize/**`; `docs/characterization/node-sizes.md` | N.1, N.2, N.3 | 0, H.2, H.3, R.1; N.2 needs P.1 for the slot scale |
| S | 1 | `packages/characterize/src/dsy_characterize/soak/{scenario,criteria}/**`, `packages/characterize/tests/soak/{scenario,criteria}/**`, the recorded fixtures under `packages/characterize/tests/soak/fixtures/**`; `packages/loadgen/src/dsy_loadgen/presets/soak-*.yaml` | S.1, S.2, S.3 | 0; #14 closed; #18 lane 0 for the `paced_sim` preset keys |
| D | 1 | `packages/characterize/src/dsy_characterize/soak/timetable.py`, `packages/characterize/tests/soak/test_timetable.py`, `packages/characterize/tests/soak/test_pause.py` | D.1, D.2 | 0; #15 lane 0 (the catalogue) and lane I (annotations); S.1 |
| Q | 1 | `packages/characterize/src/dsy_characterize/soak/{runner,abort,export}.py`, `packages/characterize/tests/soak/{test_runner,test_abort,test_export}.py`; `scripts/soak.sh` (replacing the stub); `docs/characterization/templates/**`; `docs/runbooks/soak.md` and its index line in `docs/runbooks/README.md` | Q.1, Q.2, Q.3 | 0, H.1, S.1, D.1 |
| V | 1 | `docs/characterization/{soak-*.json,soak-*.md,baselines.md,unmeasured.md}`, `docs/delivery/epics/24-characterization-soak-evidence/**` | V.1, V.2, V.3, V.4 | the lanes in section 5; #15 and #18 closed for V.3 |

Shared-file rules:
- `justfile` is touched once, by lane 0, to add `import 'just/characterize.just'` (`method.md:83`); no lane edits it again. `just/acceptance.just` loses the `characterize` recipe in 0.3 and is otherwise not touched.
- `scripts/characterize.sh` and `scripts/soak.sh` are stubs from lane 0; R replaces the first and Q the second. `just/characterize.just` holds the recipe lines of both; lane R edits the `characterize` lines and lane Q the `soak` lines, in separate blocks so the merges do not overlap.
- `packages/characterize` is split by folder: lane 0 owns the model and registry files, H the harness, R the report, P the points, N the node-size rows, S, D and Q the soak files named in the table; a file is edited only by the lane in the table.
- `packages/loadgen/src/dsy_loadgen/presets/` belongs to #14; this epic adds only files named `characterize-*.yaml` (lane P) and `soak-*.yaml` (lane S), which no #14 file uses, and edits no other preset. A name collision is resolved by a `contract-change` PR of `contracts/load`, with the consumer issues in a comment (`method.md:62`).
- `contracts/baseline/**` is written once by 0.1; after the pin a lane that finds a wrong field opens a `contract-change` PR touching `contracts/baseline/` only, with a comment that lists the consumer issues.
- A dated report under `docs/characterization/` (`<date>-<preset>-<git sha>.{json,md}`) is owned by the issue whose PR commits it and is never edited by hand afterwards; `docs/characterization/node-sizes.md` is lane N's, `points.md` lane P's, `baselines.md` (the accepted baseline per preset and host class) and `unmeasured.md` lane V's, and `README.md` lane 0's.
- The `scripts/check-characterization.sh` check belongs to lane R (R.3) and runs from the `characterize` recipe's `check` form and the exit test; it is not wired into `just pre-pr`, so no shared file changes.
- A dependency line in `packages/characterize/pyproject.toml` may be added by any lane that needs it, in the PR that needs it; no other line of that file changes after lane 0.
- `deploy/**`, `contracts/tenancy/**`, `contracts/job/**` and every other product path are not edited by any lane. A number the report shows wrong (a cap, a memory limit) is a value PR of the owning epic, filed from the report and not part of #16's PRs.
- `uv.lock` is rerun with `uv lock` after a rebase and never resolved by hand, and a dependency lands in the PR that needs it; `docs/contracts.md`, `docs/architecture/15-contracts.drawio` with its export and `uv.lock` are also touched by #15's and #18's lane 0, and whichever lane 0 merges later rebases and reruns `scripts/export-diagrams.sh`.
- Nothing in this epic touches the paths #15 owns (`contracts/scenario/**`, `packages/faults/**`, `packages/acceptance/src/dsy_acceptance/failures/**`, `just/failures.just`) or the paths #18 owns (`contracts/checkpoint/**`, `packages/acceptance/src/dsy_acceptance/checkpoint/**`, `scripts/checkpoint-e2e.sh`); lane D and lane Q call the `Cluster` interface and the catalogue and never edit them.

## 4. Issues

One block per issue, in the [lane issue template](../../../.github/ISSUE_TEMPLATE/lane-issue.md).
Replaced by `#NNN` links after filing.
Done means, for every issue: `nix develop -c just pre-pr` green on the branch (or `just ci --checks` and the named shards when it asks for the full run), the output of the named tests pasted in the PR, the CI `check` job green, and nothing outside Owns and the shared files changed.
A report is committed in the PR that produced it, passes `contracts/baseline/check.sh`, and states in its header the preset, the host class and whether `slots_drifted` or `single_run` applies.
Every T2 acceptance line is run on a cluster the worker started, under the cluster lock, and quotes the report or the log it reads.

### 0.1 Contract `contracts/baseline` v1

- Scope: the schemas, vectors, `check.sh` and README of section 2 for the report, the soak result and the timetable. The README states the correctness invariants, the rule that a report that breaks one is a failure report and not a baseline, the comparison rule (same preset and same host class only), the noise rule (a spread over 10 percent), the rule that a rehearsal report is refused as a baseline, and the 15 criteria with their ids, their `direction` and their starting thresholds (all `estimate`): C5 1.2 and C12 0.9 from the epic; C8 backlog age under `schedule_to_start_s` (1,800 s, `contracts/temporal`) at the end; C9 the catalogue entry's own bound; C11 scrape availability 99 percent and any store volume under 90 percent (the epic's volume rule), all proposals that V.2 tunes by a `contract-change` PR touching this README only.
- Consumes: `contracts/load` v1 (the reconcile classes), `contracts/instrumentation` v9 (metric names a measurement's `query` may name).
- Produces: `contracts/baseline` v1.
- Owns: the lane 0 row.
- Needs: the spec merged.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c contracts/baseline/check.sh <file> --as report` exits 0 for every valid vector and exits 1 with a `reason:` line for each invalid vector: a measurement with no `query`, a comparison against a report of another preset or host class, a baseline report with a false invariant, a rehearsal report presented as a baseline, a repeat spread over 10 percent without the `noisy` flag, and a row with a `first_limit` that names no component (`packages/characterize/tests/test_baseline_contract.py`).
  - [ ] the same command with `--as soak` accepts a worked result with all 15 criteria and refuses one with 14, one with `verdict: pass` and a value beyond its bound in its `direction`, one with `verdict: fail` and `triage: none`, and an `abort` without a cause.
  - [ ] the same command with `--as timetable` refuses an entry inside the excluded windows of its run (the first and last hour, or 10 percent of a `rehearsal` run), two overlapping entries, and a scenario that is not a catalogue id of `contracts/scenario`, read from the catalogue on `main` (the test skips with the reason `waiting for #15` until that contract exists, and fails for a missing id once it does).
  - [ ] a test reads every metric name in the vectors' `query` fields from `contracts/instrumentation` and fails for a name that does not exist.

### 0.2 `packages/characterize` skeleton, the model and the point registry

- Scope: the package (`pyproject.toml`, `__init__`, `__main__`), the typed model of a report, a measurement, a repeat and a result read from `contracts/baseline`, a registry where a point registers `run` and `measure` by name, and `python -m dsy_characterize --list`; every point name of section 4 is registered as a stub that exits 3 with the owner named.
- Consumes: 0.1.
- Produces: the model and the registry.
- Owns: the lane 0 row.
- Needs: 0.1.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/test_registry.py` passes, with a test that a duplicate name raises, that an unregistered name exits 2 and that every stub exits 3 with `not implemented: owned by <issue>`.
  - [ ] a test builds a report from the model and checks it with `contracts/baseline/check.sh`, so the model cannot drift from the schema.
  - [ ] `nix develop -c uv run --frozen python -c "import dsy_characterize"` imports with no cluster and no docker.

### 0.3 Recipes, marker, glossary and the contracts map

- Scope: `scripts/characterize.sh` as a stub that takes the cluster lock first like `scripts/e2e.sh` and exits 3 with `not implemented: owned by lane R`; `scripts/soak.sh` as a stub that exits 3 with `not implemented: owned by lane Q`; `just/characterize.just` with the recipes `characterize *args` and `soak *args`; the root `justfile` import line; the removal of the `characterize` recipe from `just/acceptance.just`; the `characterize` marker and its tier row; the glossary rows for baseline, characterization point, node-size row, soak and criterion (separating the scenario of `contracts/load` and the catalogue of `contracts/scenario`); the row in `docs/contracts.md`; the diagram `docs/architecture/15-contracts.drawio` with its export; `docs/characterization/README.md`.
- Consumes: 0.1, 0.2.
- Produces: the stubs and the map row.
- Owns: the lane 0 row.
- Needs: 0.2.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c just characterize` exits 3 with `not implemented: owned by lane R`, `just soak` exits 3 with the lane Q message, and `nix develop -c scripts/tiers.test.sh` passes with the new marker.
  - [ ] `nix develop -c scripts/check-contracts-map.sh` passes with the new row, and `nix develop -c scripts/export-diagrams.sh --check` is clean.
  - [ ] a test that runs the stub with the cluster lock held by another process shows exit 4 and no traceback.
  - [ ] `nix develop -c scripts/check-links.sh` passes, and `just --list` shows each recipe once.

### H.1 Preflight

- Scope: `scripts/characterize-preflight.sh` and `dsy_characterize.harness.preflight`: the host class (CPU, cores, RAM, kernel, WSL), free disk against the run's budget (the stores' growth per 100,000 jobs, with the object-store figures of #12 and the 35 KiB per job of spike S3b as `estimate` inputs), the inotify limits and memory against the preset as `scripts/doctor.sh` checks them (called, not copied), the Windows power and sleep state where WSL exposes it (reported as a required action when not readable), the retention budget (the run's length against each store's retention), the quiet-cluster check (`/readyz`, no workload, smoke green within the last 24 h, no other load on the Docker daemon), and the cache state at the start.
- Consumes: 0.2, `scripts/doctor.sh`, `contracts/state/retention.yaml`, `contracts/tenancy` v5.
- Produces: the preflight result in the report header and the refusal of a run (exit 4).
- Owns: the H row.
- Needs: 0.
- Tier: T0 for the checks against recorded inputs; T2 for one live run.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/harness/test_preflight.py` shows a refusal, with the reason, for each recorded input: free disk below the budget, memory below the preset, a retention shorter than a 72 h run's export interval, a cluster that is not ready, and another container load.
  - [ ] the same checks are not copies of `scripts/doctor.sh`: a test shows the doctor's output is read and a doctor failure is a preflight failure.
  - [ ] `nix develop -c scripts/characterize-preflight.sh` on the desktop with preset `soak` prints the host header, and its output is attached; the unit tests above prove exit 0 for a host that passes and exit 4 naming the finding for each failing input (an `unreadable` sleep setting is a required action and not a failure).

### H.2 The limit detector

- Scope: the stall, memory, disk and timeout signals the epic names: a throughput stall (completions per minute under a floor for a window), `memory.events` `max` rising (read from the cgroup file of the component's container on the kind node with `docker exec`, at a fixed interval, because no metric carries it), `OOMKilled` from kube-state-metrics, a full disk (a volume over 90 percent), and a timeout storm (`DsyHeartbeatTimeoutStorm`, and the activity timeout counters). The detector returns the first limit with its component and the signal, and a run aborts on a stall instead of waiting for an OOM kill that never comes.
- Consumes: 0.2, `dsy_obs.query`.
- Produces: `limit.py` and the `first_limit` of a row.
- Owns: the H row.
- Needs: 0.
- Tier: T0 for the logic on recorded series; T2 for one live read.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/harness/test_limit.py` runs the detector over recorded series from a stalled run (throughput falling to zero, `memory.events` `max` rising, `OOMKilled` false), an OOM-killed run, a full-disk run and a healthy run, and returns `memory_stall`, `oom_killed`, `disk_full` and no limit; the stalled case is the one where an OOM-only detector reports nothing, and a test pins that.
  - [ ] the recorded series for the stalled case come from a real run of H.3's harness at Temporal's default cache keys and 2 GiB (the first row of spike S3b), not a synthetic series.
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/harness/test_cgroup.py -m characterize` reads a live `memory.events` from a kind node and shows the `max` counter as an integer (T2).

### H.3 The Temporal-only harness

- Scope: the harness of spike S3b rebuilt in the repository: Temporal (chart settings from `deploy/temporal/values.json`, the container limits as parameters) and Postgres in containers through `dsy_itest` or a plain Docker run, host-process workers, one driver that starts jobs of 2 tasks (compile then simulate) of 50 ms of work with 100 in flight and 400-byte events, a run of N jobs, the limit detector of H.2, and a result per row (completed, jobs per second, peak memory and disk of Temporal and Postgres, first limit). It runs on the desktop and takes no kind cluster.
- Consumes: 0.2, H.2, `deploy/temporal/values.json`, spike S3b's written setup.
- Produces: `harness/temporal.py` and `harness/driver.py`; a row result in the model of 0.2.
- Owns: the H row.
- Needs: H.2.
- Tier: T1 for the harness on a small N; T2 for the rows (N.1).
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/harness/test_temporal_harness.py -m integration` runs 500 jobs against a throwaway Temporal and Postgres and shows every job complete, with the peak memory and disk read and the result passing `contracts/baseline/check.sh --as report`.
  - [ ] a negative case sets the memory limit so low that the run stalls and shows the detector naming the stall and the harness aborting, with the container still up (the failure shape of spike S3b).
  - [ ] the harness code runs a row with both cache keys capped at 2 GiB for 20,000 jobs and states the jobs per second beside spike S3b's 32.4 (a different host and a different run, so the figure is printed and not asserted).
  - [ ] the containers are removed after the run, shown by `docker ps` before and after.

### R.1 The raw-data collector and the recipe

- Scope: the collector that reads, for a run's window, the series each measurement names through `dsy_obs.query` (`prom`, `targets`, `loki`), the ledger and `reconcile` output of `dsy-load` for end-to-end times, and the `memory.events` sampler of H.2; the raw data lands outside the repository in a run folder under the data directory; `scripts/characterize.sh` replaces the stub (lock rule: the run takes the cluster lock, every API call checks `/readyz`, exit codes of section 2) and a run marks its start and end as Grafana annotations tagged `characterize`.
- Consumes: 0.2, H.1, H.2, `dsy_obs.query`, `contracts/load` v1.
- Produces: the collector, the raw-data layout and the working recipe.
- Owns: the R row.
- Needs: 0, H.1, H.2.
- Tier: T0 for the collector against recorded query answers; T2 for the recipe.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/report/test_collect.py` shows the collector turning recorded Prometheus answers (read from a real `burst-2k` run's evidence) into measurements, with the warm-up window dropped and counted in `warmup_discarded`.
  - [ ] `nix develop -c just characterize` with no cluster exits 4 and names the endpoint with no traceback, `just characterize nothing_here` exits 2, and `just characterize --list` prints every registered point.
  - [ ] the raw-data folder is outside the repository, shown by `git status` clean after a run, and a test refuses a raw path under the working copy.

### R.2 Repeats, the noise flag and the environment flags

- Scope: a point runs `--repeats N` times (default 3) with the cache state reset between runs as the point says, the report keeps the median run and the spread, flags a point over 10 percent as `noisy`, and sets the environment flags from the host and the cluster: `memory_pressure` (host available memory under a floor during the run), `shared_daemon` (containers on the Docker daemon that the cluster did not start), `cpu_throttled` (the container CPU throttling counter rising for a long-lived component), `cpu_oversubscribed` (the preset's node CPU limits above the host's CPUs, true for `soak`) and `slots_drifted`.
- Consumes: R.1, `contracts/baseline` v1.
- Produces: the repeat and flag logic.
- Owns: the R row.
- Needs: R.1.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/report/test_repeats.py` shows three recorded runs with a 4 percent spread not flagged, a 14 percent spread flagged `noisy`, and the median run chosen by the primary measurement of the point, with the expected numbers worked out from the inputs in the test.
  - [ ] each flag has a recorded input that sets it and one that does not, and `cpu_oversubscribed` is set for the `soak` preset from `deploy/presets/soak.yaml` read at run time and not typed.
  - [ ] a test shows a single run carrying `single_run` and no spread.

### R.3 The renderer, the comparison and `docs/characterization/`

- Scope: the Markdown renderer for a report (header, measurements with p50, p90, p99 and max, repeats, flags, the node-size rows), the comparison against the previous baseline of the same preset and host class with the delta per measurement (informational, no threshold until V.2), the file naming `<date>-<preset>-<git sha>` and the check that the committed JSON passes `contracts/baseline/check.sh` and that the Markdown is the render of the JSON (no hand edit).
- Consumes: 0.1, R.2.
- Produces: the renderer and the comparison.
- Owns: the R row.
- Needs: R.2.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/report/test_render.py` renders a worked report (two measurements with known percentiles) and shows the Markdown carrying each number, and a comparison with a delta of +8 percent computed from the two inputs in the test.
  - [ ] the comparison is refused for a previous report of another host class, with a message that names both classes, and for a rehearsal report.
  - [ ] a test shows a committed Markdown that differs from the render of its JSON failing the check (`scripts/check-characterization.sh`, owned by this issue).

### P.1 Throughput and latency sweeps

- Scope: the points `throughput` and `latency`: slots per pool through `Cluster.scale` of #15 (the simulate and compile pools, with the slot counts and the replicas that came up recorded in the header and a row refused if they drifted), arrival rate at ladder levels 0 and 1, the saturation point (where completions per second stop rising), backlog age (`approximate_backlog_age_seconds`), CPU and memory per pool; and the latency points at idle floor, half of capacity and the saturation point: count, p50, p90, p99 and max for submit to admitted (`dsy_admission_wait_seconds`), placement time (`dsy_placement_place_seconds`), task run time per task type and end to end per job from the ledger. The `characterize-throughput-*.yaml` and `characterize-latency-*.yaml` presets are the scenario matrices with seeds.
- Consumes: R.2, H.1, #14's `calibrate` and `run`, `Cluster.scale`.
- Produces: the two points and their presets.
- Owns: the P row.
- Needs: 0, R.2, H.1; #15 lane 0 and lane I for `Cluster.scale` (a `FakeCluster` until then).
- Tier: T2.
- Acceptance criteria:
  - [ ] on `soak`, `nix develop -c just characterize throughput` first shows two simulate pods Ready on the two simulate nodes after a scale to 2 (the finding Q1 turns on: whether the 768 MiB node fits one 384 Mi slot pod per node, and the replica count that came up), and records the slot counts in the header.
  - [ ] the run produces a report with the throughput at 1 and at 2 simulate slots at level 0, the saturation point as the first rate at which completions per second stop rising by 5 percent [proposal], and the 1.12 s per job of `burst-2k` as the figure to compare with, printed beside the measured one.
  - [ ] `just characterize latency` reports the percentiles of the four latency parts at the three loads, and states that schedule-to-start per task is not a series (section 1.2).
  - [ ] the report passes `contracts/baseline/check.sh`, is committed under `docs/characterization/`, and carries three repeats or `single_run`.

### P.2 Compile and aggregate cost

- Scope: the points `compile` and `aggregate`: compile wall time, CPU seconds and peak memory per build for the bundle sizes and dependency sets of a fixed list, the wasm size, the cache hit ratio, the builds that ran for a batch of one shared bundle, counted as the rise of `dsy_state_cache_misses` and, per key, from the `compile_claim` rows (it must not exceed the compile slots), cold against warm per pod; and aggregate duration and peak memory over 1,000, 10,000 and 100,000 results and rows per result, the 100,000-result case as an aggregate-only job over an index built from generated fixtures; the decision on an automatic last-job trigger is restated in the report from these numbers.
- Consumes: P.1's slot handling, #11's bundles and the heavy-result fixture of #15 where it exists, `dsy-load aggregate`.
- Produces: the two points, their presets and the trigger statement.
- Owns: the P row.
- Needs: P.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] the first line of the issue shows which source counts the builds that ran for one cache key (`dsy_state_cache_misses` has no label, so the `compile_claim` rows or the workflow history); if none counts per key, the issue files a `revisit` child of #12 for a labelled counter and C15 (S.3) waits for it.
  - [ ] `just characterize compile` reports the build cost for each bundle in the list and the number of builds that ran for a batch of 100 jobs of one shared bundle beside the compile slot count read from the header.
  - [ ] `just characterize aggregate` reports duration and peak memory for 1,000, 10,000 and 100,000 results and stops the 100,000 case at the first limit from H.2, naming it, if the aggregate pod reaches one.
  - [ ] the report measures 100,000 compile cache lookups and 100,000 small result objects (the index of generated fixtures of the aggregate case), with the time per lookup and per object.
  - [ ] the report states in one line whether an automatic aggregate trigger is needed, from the measured aggregate-only job against the 158.6 s read of 100,000 jobs.

### P.3 Cap saturation and control plane cost

- Scope: the points `caps` and `controlplane`: throughput and admission wait as live jobs approach the global cap, a tenant quota and each class cap, the 1 in 5 reserve in effect, a flooding tenant against a quiet one (the `soak` tenants `flood` and `steady`), and the dispatch API at batch sizes up to 100,000 (submit rate and chunk size, the control signal delay at depth, event rows and history events per job, the Postgres insert rate, the event ingest lag). The report states whether the reserve and the tenant round-robin held, and lists any cap or quota that the numbers argue for changing as input to a value PR of #8 (not made here).
- Consumes: P.1, `contracts/tenancy` v5, `dsy-load` hold-depth and `control`.
- Produces: the two points and their presets.
- Owns: the P row.
- Needs: P.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `just characterize caps` on `soak` runs the flood and the steady tenant together and reports each tenant's throughput and admission wait, with `caps_hold` read from the reconcile and the gauges `dsy_admission_live_jobs`, `dsy_admission_cap_jobs` and `dsy_admission_paused_jobs`.
  - [ ] `just characterize controlplane` submits 100,000 jobs through the dispatch API and reports the accept time (the 145 to 149 s of the load CLI evidence is printed beside it), the control delay at depth, and event rows and history events per job; the batch is cancelled and drained at the end and the cluster is left quiet.
  - [ ] the report also measures pulls per second across many queues, the freshness of the backlog read (`approximate_backlog_age_seconds` against the ledger's oldest accepted job) and the batch limits of the dispatch API (the largest accepted call and chunk size, from the 100,000-job submit).
  - [ ] the run's `reconcile` shows no `lost`, `duplicated` or `unknown` job, and a report with one is written as a failure report.

### P.4 Footprint

- Scope: the point `footprint`: memory and CPU of each long-lived component idle and under load (cAdvisor and kube-state-metrics series), the disk of each store, and the cost of profiling: the same run with the Pyroscope agent on and off, reported as a difference (the spike #641 question).
- Consumes: R.2, H.2.
- Produces: the point and the footprint rows that feed the preset sizes of #2.
- Owns: the P row.
- Needs: P.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `just characterize footprint` reports each component's memory and CPU idle and at the half-capacity load of P.1, and the preset's request and limit beside each from `deploy/presets/**`, read at run time.
  - [ ] the profiling difference is reported for memory and CPU of the instrumented components, from two runs of the same seed, with `shared_daemon` unset.
  - [ ] the report names each component whose peak is above 80 percent of its limit as a candidate for a value PR of #2, and files none.

### N.1 The Temporal-only node-size rows

- Scope: 6 rows of the node-size table on the harness, each 100,000 jobs, one run each (`single_run`): spike S3b's five rows, re-measured (default keys at 2 and 3 GiB, history cache cap only at 2 GiB, both keys capped at 2 and 1 GiB), and a sixth with both keys capped and Postgres below 1 GiB. Two optional rows run only if host time allows and are listed as `not_run` otherwise: Temporal at 2 CPU against 1, and the default keys at 4 GiB, which spike S3b never ran. The rows run one at a time (each took the host to 1.65 GiB available in the spike), about 5 h for the six at roughly 50 minutes each [estimate].
- Consumes: H.2, H.3, R.1.
- Produces: the rows, each as a report.
- Owns: the N row.
- Needs: H.3, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] each row's report passes `contracts/baseline/check.sh --as report` and states completed or not, jobs per second, peak memory and disk of Temporal and Postgres and the first limit with its signal; a wedged row names `memory_stall` and its `memory.events` `max` series.
  - [ ] the row with default keys at 2 GiB either completes 100,000 jobs or records the job count where the stall began and its `first_limit`, with spike S3b's 24,125 printed beside it; a row that neither completes nor stalls, or that has both a `first_limit` and a completed status, fails the issue.
  - [ ] the host's available memory is recorded during each row, and a row that the host cannot run is recorded as `not_run` with the reason, never skipped silently.

### N.2 The whole-platform row

- Scope: one row on preset `soak`: 100,000 jobs of one recorded scenario (the job template, jobs in flight and payload size of the hybrid answer) through the dispatch API with the obs stack on; the slots as Q1 sets them; the limit detector watching every long-lived component; the reconcile at the end. At the measured 1.12 s per job this is about 31 h on one slot or about 16 h on two [estimate], so the run is checkpointed in the sense of the export (Q.3's export runs for it), and a run that aborts as `infrastructure` is recorded as such and not as a row.
- Consumes: H.2, R.2, P.1, Q.3's export for the evidence of a long run (the row can run before Q.3 with a manual export recorded in the evidence folder).
- Produces: the row and its report.
- Owns: the N row.
- Needs: N.1, P.1; the answer to Q1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just characterize nodesize-platform` records a report with completed or not, jobs per second, peak memory and disk of each long-lived component, `first_limit` or none, the slot counts, and the `cpu_oversubscribed` flag, and its `reconcile` shows no job `lost`, `duplicated` or `unknown`; a row that completes names no `first_limit`, and a row that hits a limit is recorded as stopped at it, with the rest of the batch cancelled and counted as `stopped_expected`.
  - [ ] the throughput over the last quarter of the run is reported beside the first quarter (spike S3b saw a drift of about 13 percent), so C12's 90 percent bound is judged against a measured drift.
  - [ ] the run's duration is stated and compared with the 31 h or 16 h of section 1.2, and a difference of more than 25 percent is explained in the report.

### N.3 The node-size table and the host statement

- Scope: `docs/characterization/node-sizes.md`, written from the reports of N.1 and N.2: one row per variant (cache keys, Temporal memory and CPU, Postgres memory and disk, the whole-platform row) with whether the load completed, jobs per second, peak memory and disk of each component, the first limit and its signal, each linked to its report; the host statement of the epic (the host class, the memory pressure, the CPU oversubscription); the "later experiments" of the epic (`history.cacheTTL`, split service pods, larger payloads) listed as not run, and the "not worth varying" items listed with their reason.
- Consumes: N.1, N.2.
- Produces: the table.
- Owns: the N row.
- Needs: N.2.
- Tier: T0 for the generator; the table's numbers are the reports'.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/nodesize/test_table.py` shows the table generated from two recorded reports with each cell equal to the report's value, and a test that fails when the table names a report that does not exist.
  - [ ] `nix develop -c scripts/check-links.sh` passes with every row linked.
  - [ ] the table has a row for each variant of N.1 and N.2, and a row that was not run says so with the reason.

### S.1 Soak scenario files

- Scope: the `soak-*.yaml` presets of `dsy-load` for preset `soak` and the tenants of `contracts/tenancy` v5: a steady tenant `steady` (short jobs at about half of the short-job slot's measured saturation rate), a flooding tenant `flood` (bursts that reach its quota of 1,000), a long-job tenant `long` (the 60 h `paced_sim` job and three 30-minute paced jobs, with `sim_seconds`, `pace`, `duty_cycle` and `seed` as #18 names them), a small set of distinct source bundles so the compile cache hits for most jobs and a new bundle appears every few hours to keep the compile pool busy, a seed per job, an aggregate-only job over the results of a batch, the heartbeat timeout (60 s, `contracts/temporal`) and the checkpoint interval and segment length (600 s and 6 h, `contracts/checkpoint`). A validation test loads each preset with `dsy-load validate`. The scenario hash and seed list go to the header.
- Consumes: #14, #18 lane 0 (the `paced_sim` keys), `contracts/tenancy` v5.
- Produces: the soak presets and the max-load window preset (`soak-maxload-*.yaml`, hold-depth above the global cap of 1,000, as `max-load` does for `ci`).
- Owns: the S row.
- Needs: 0, P.1 (the measured saturation rate that sets the steady rate; `dsy-load calibrate` sets it until then); #18 lane 0.
- Tier: T0 for validation; one T2 check.
- Acceptance criteria:
  - [ ] `nix develop -c dsy-load validate packages/loadgen/src/dsy_loadgen/presets/soak-*.yaml` exits 0 for each preset, and exits 1 for a vector that names a tenant missing from the `soak` profile of `contracts/tenancy`, or a class cap above its quota (`packages/characterize/tests/soak/scenario/test_presets.py`).
  - [ ] a test reads the tenants and classes of each preset from `contracts/tenancy` and fails for a name that moved, so the presets cannot drift from the contract.
  - [ ] on a running `soak` cluster, the package-index mirror is shown present or absent with `kubectl get deploy -n dsy-infra mirror`, and the finding is written in this issue, and `test_timetable.py` shows the generator including `compile_mirror_down` only when its `mirror_present` input is true (the discrepancy of section 1.2 settled).

### S.2 Criteria C1 to C8 and their recorded fixtures

- Scope: the computation of C1 to C8 over evidence files, each a function from the exported evidence to `{verdict, value, bound, source}`, with a recorded fixture from a real run for a passing and a failing input each. The data sources are: C1 and C2 the ledger `reconcile` classes (`lost` and `duplicated` are failures; `paused_expected` is a visible pause) and the event rows (one completion per job, one committed attempt per task); C3 the `verify=1` digest recompute on the host; C4 the broker dead-letter counts against the injected-poison count in the timetable; C5 cAdvisor memory (late maximum at most 1.2 times the mid-run median per component), `OOMKilled` from kube-state-metrics and the sampled `memory.events` `max` of every long-lived component; C6 restart counts and pod UIDs against the timetable; C7 the gauges `dsy_admission_live_jobs`, `dsy_admission_cap_jobs` and `dsy_admission_paused_jobs` against the global, tenant and class caps; C8 `approximate_backlog_age_seconds`, `dsy_admission_wait_seconds` and placement time against the declared bound at the end and in the max-load window.
- Consumes: 0.1, `contracts/load` v1, `contracts/instrumentation` v9.
- Produces: `soak/criteria/c01_c08.py` and the fixtures.
- Owns: the S row.
- Needs: 0, S.1.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/soak/criteria/test_c01_c08.py` passes a recorded passing fixture and fails a recorded failing one for each of C1 to C8, with the expected value worked out from the input in the test and the bound read from `contracts/baseline/README.md`, not typed in the code.
  - [ ] the C5 failing fixture is a recorded series where Temporal's `memory.events` `max` rises with `OOMKilled` false, and the criterion fails it; an OOM-only reading would pass it (shown by a second assertion).
  - [ ] the C1 failing fixture holds one `lost` job and one `duplicated` job and names both ids.
  - [ ] the C4 test shows an injected poison count from the timetable subtracted before the check, and a DLQ message that is not injected failing it.

### S.3 Criteria C9 to C15

- Scope: C9 after each disruption the affected jobs progress and backlog age returns below its threshold within the declared bound (the bound is the catalogue entry's own formula from #15, recorded in the timetable, so a bound is not typed twice); C10 each disruption raises the alert its catalogue entry expects, no unexpected page, and the watchdog alert (`DsyWatchdog`) never goes missing, read from the alert history; C11 scrape availability and storage headroom (Prometheus `up`, the disk of the stores) above their thresholds; C12 the last 24 h of throughput at least 90 percent of the early steady rate, with the database growth drift of N.2 recorded beside it; C13 each disrupted long job loses at most one checkpoint interval and finishes with the right digest, from the checkpoint events and the status of #18; C14 the deliberate pause releases its slot, the resume runs at the front of its class within its bound and the caps hold; C15 each distinct compile key is built at most as many times as there are compile slots (the builds that ran per key, counted as P.2 settles, against the slot count in the header) and no cached wasm fails its hash check.
- Consumes: S.2, `contracts/scenario` v1 (the catalogue's bound and alert fields), `contracts/checkpoint` v1, `contracts/instrumentation` v9.
- Produces: `soak/criteria/c09_c15.py` and the fixtures.
- Owns: the S row.
- Needs: S.2; #15 lane 0 and #18 lane 0 for the contract fields (a recorded catalogue entry stands in until then).
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/soak/criteria/test_c09_c15.py` passes and fails a recorded fixture for each of C9 to C15, with the expected values worked out in the test.
  - [ ] the C12 test shows a run whose last 24 h are at 88 percent of the early rate failing, and one at 91 percent passing, and a third at 88 percent that the database drift explains reported as a fail with the drift beside it (the criterion does not forgive drift; the report states it).
  - [ ] the C15 test fails a fixture where a key was built 3 times with 2 compile slots, and the C13 test fails a fixture that lost 1.5 intervals.
  - [ ] the C10 test uses a catalogue entry read from `contracts/scenario/catalogue.yaml` once it exists, and the stub entry before it.

### D.1 The disruption timetable generator and annotations

- Scope: `soak/timetable.py`: from a seed and the run length, choose the disruptions of the epic's list (worker pod kill `worker_crash_hard`, scheduler restart `scheduler_restart`, broker restart `broker_restart`, Temporal outage `engine_temporal_long`, application or Temporal database outage `engine_appdb_long` or `engine_tempdb_long`, node stop `node_loss`, a package index outage `compile_mirror_down` where S.1 found the mirror, a pool worker rollout `rollout_pool_worker` and a workflow-worker rollout `rollout_workflow_worker`), roughly one every 6 h, none in the excluded windows (the first and last hour, or 10 percent of a `rehearsal` run), none overlapping, none in the max-load window, each with a seed; a `rehearsal` run is spaced at a quarter of its length, and write the timetable validated by `contracts/baseline/check.sh --as timetable`. Every disruption is run through #15's `Cluster` and its catalogue entry, and marked on Grafana through `Cluster.annotate` with the id and the verdict; the poison messages that C4 subtracts are timetable entries too.
- Consumes: 0.1, `contracts/scenario` v1, `Cluster`, S.1.
- Produces: the timetable and the annotations.
- Owns: the D row.
- Needs: 0, S.1; #15 lane 0 (the catalogue) and lane I (the real `Cluster`).
- Tier: T0 for the generator; one T2 check.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/soak/test_timetable.py` shows the same seed giving the same timetable, a different seed a different one, every entry a catalogue id, none in the first or last hour or inside the max-load window, none overlapping (the interval of each is its catalogue bound read from `contracts/scenario`), a 72 h run holding between 9 and 12 disruptions [estimate], a 6 h `rehearsal` run holding 3 and a 30-minute one holding 1, and at least 2 entries falling inside the window in which the 60 h job runs (the job starts in the first hour and ends near hour 61, so the epic's "survive at least two disruptions" is a tested property of the timetable).
  - [ ] the timetable runs against `FakeCluster` through the runner's disruption loop, with each annotation written to the fake and the poison entries counted, in the same test file.
  - [ ] on a live cluster (T2), one entry (`worker_crash_hard`) is run through the real `Cluster` and its annotation read back from Grafana with the scenario id.

### D.2 The deliberate pause of the long job

- Scope: the seeded deterministic failure and the patched resume for the 60 h job, as #18's `fail_at_97_patch_resume` mechanism does it: a `paced_sim` fault at a seeded simulated time, the job paused with its checkpoint, an operator-style patch, and the resume through the control path; the timetable carries the pause as an entry at a time chosen so the job is paused for a bounded time and the resume lands before the max-load window. The pause uses the 60 h job itself and no second job.
- Consumes: #18's mechanism and `paced_sim`, S.1, D.1.
- Produces: the pause entry and its record.
- Owns: the D row.
- Needs: D.1; #18 lane 0 and the lane that builds `fail_at_97_patch_resume`.
- Tier: T0 for the plan; T2 once with a 30-minute paced job.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/soak/test_pause.py` shows the pause scheduled once, at the seeded time, never in the first or last hour or inside the max-load window.
  - [ ] on `soak` with a 30-minute paced job and the real pause mechanism (T2), the job pauses, releases its slot (the live gauge falls), resumes at the front of its class and finishes with the right digest, which is the evidence C14 reads.
  - [ ] the same run shows the pause adds no job to the ledger beyond the planned jobs.

### Q.1 The soak runner

- Scope: `soak/runner.py` and `scripts/soak.sh` (replacing the stub): `shakedown` (30 minutes), `rehearsal` (6 hours) and `run` (the weekend), each: preflight (H.1), the slot scale of Q1 through `Cluster.scale` with the replicas read back, the start of the load presets of S.1 through `dsy-load run`, the timetable of D.1, the scratch-bucket expiry check of section 0.2, the monitor loop (the limit detector of H.2 every minute, the abort rules of Q.2), the collection, and the criteria of S.2 and S.3 at the end into a result passing `contracts/baseline/check.sh --as soak`. The run takes the cluster lock for its whole length, and every other command refuses while it is held. Runs are wall clock; a `rehearsal` or `shakedown` carries `rehearsal: true`.
- Consumes: 0.2, H.1, H.2, S.1, D.1, `dsy-load`.
- Produces: the runner and the working `just soak`.
- Owns: the Q row.
- Needs: 0, H.1, S.1, D.1.
- Tier: T0 for the loop on `FakeCluster` and recorded series; T2 for the shakedown.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/soak/test_runner.py` drives a one-hour compressed loop against `FakeCluster` and a recorded evidence set and shows the timetable executed in order, the result written and valid, a `rehearsal` marked as one, and an aborted run recorded with its cause.
  - [ ] `nix develop -c just soak shakedown` on `soak` runs for 30 minutes and writes a result with all 15 criteria, each `pass`, `fail` or `abort`, and a timetable with its annotations on Grafana (T2); a failed criterion is acceptable here and is named, but every criterion has a computed verdict, no `abort` lacks a cause and the result passes `check.sh --as soak`.
  - [ ] `just soak run` while the lock is held by another process exits 4 and names the holder, and `just soak run` without a prior accepted baseline for the preset and host class exits 4 naming the missing baseline (section 0.2).

### Q.2 Abort rules and the preflight hook

- Scope: `soak/abort.py`: the infrastructure aborts of the epic (host out of memory, a volume over 90 percent, the host asleep or the clock jumping, the Docker daemon restarting, the kind node's disk full) detected by the monitor loop and recorded as `abort` with the cause `infrastructure` and the evidence, never as a system failure; a failed criterion with an abort cause or a preflight finding in the window is marked explained, and one without is marked a defect (the triage rule of section 0.2). The abort stops the load, keeps the cluster up for inspection and exports the evidence at once.
- Consumes: H.1, H.2, Q.1.
- Produces: `abort.py` and the triage field of the result.
- Owns: the Q row.
- Needs: Q.1.
- Tier: T0 for the rules on recorded series; T2 for one forced abort.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/soak/test_abort.py` shows a recorded series with host available memory below its floor aborting with `infrastructure`, a volume at 91 percent aborting, a clock jump of an hour aborting, and a healthy series not aborting.
  - [ ] a failing criterion in a window with an abort is `explained`, and the same failure with no abort and no preflight finding is `defect`, with the result naming which.
  - [ ] on `soak` (T2), a forced abort (the Docker daemon paused for 2 minutes) stops the load, keeps the cluster up, exports the evidence and records the cause, and the cluster is made quiet afterwards.

### Q.3 Scheduled evidence export and the results template

- Scope: `soak/export.py`: on a schedule (every 6 h and at the end, always within the shortest retention a criterion reads, 24 h for Temporal) export range queries from `dsy_obs.query` for every series the criteria read, the ledger and its `reconcile`, the alert history, the Temporal workflow list and the history needed for C1, C2 and C13 (while the 24 h closed-workflow retention still holds), the `memory.events` samples, a version and config snapshot (git sha, the hash of `deploy/versions.yaml`, the slot counts, the caps and quotas), and the scratch bucket check's object state; the export lands outside the repository and a manifest records each item and its size. The results template `docs/characterization/templates/soak-results.md` has the 15 criteria, the timetable as run, the aborts and the `revisit` links.
- Consumes: `dsy_obs.query`, `contracts/state/retention.yaml`, Q.1.
- Produces: the export, the manifest and the template; `docs/runbooks/soak.md` with the commands of the weekend run and its checks.
- Owns: the Q row.
- Needs: Q.1.
- Tier: T0 for the manifest logic; T2 for one export.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/characterize/tests/soak/test_export.py` shows an export schedule that, for a 72 h run, never lets a gap above the shortest retention that a criterion reads (the test fails for an interval of 25 h against the 24 h Temporal retention), and a manifest listing each series with its time range.
  - [ ] `nix develop -c just soak export` on a `soak` cluster (T2) writes an export of the last hour, and a test criterion (C1 on a small run) computes from the export alone, with the cluster down, the same verdict as from the live cluster.
  - [ ] `nix develop -c scripts/check-links.sh` passes with the runbook and the template.

### V.1 The first baseline and the unmeasured-number sweep

- Scope: run every point of P (P.1 to P.4) three times on preset `soak` (and the smoke-size subset on `ci`), commit the reports, and restate with the data that P.2 and P.3 measure the numbers that other epics list as unmeasured (event rows and the insert rate, history events per job, pulls per second, backlog freshness and the dispatch batch limits by P.3; compile lookups, small result objects and the compile peak by P.2): event rows per job and the insert rate of a 100,000-job batch (#3), history events per job and the cap on re-schedules (#6), pulls per second across many queues (#8), the freshness of the backlog read (#9), 100,000 compile cache lookups (#6, #12), 100,000 small result objects (#12), the compile peak for heavier bundles (#2, #11) and the batch limits of the dispatch API (#24). The first accepted baseline is recorded in `docs/characterization/baselines.md` for its preset and host class.
- Consumes: P.1 to P.4, N.3.
- Produces: the first baseline and the sweep table `docs/characterization/unmeasured.md`.
- Owns: the V row.
- Needs: P.1 to P.4, N.3.
- Tier: T2.
- Acceptance criteria:
  - [ ] the reports for the seven points of lane P and the node-size reports of lane N are committed, each with three repeats or `single_run`, each passing `contracts/baseline/check.sh`, and the baseline for `soak` on the desktop is marked accepted by the captain in the PR.
  - [ ] `docs/characterization/unmeasured.md` lists each of the epic's eight unmeasured numbers with its measured value, the report it comes from, and the epic whose spec or contract it restates; a number that could not be measured says why.
  - [ ] no product file changed, shown by the PR's file list, and each cap or limit the numbers argue for changing is listed as input to a value PR of the owning epic, not made.

### V.2 Shakedown, rehearsal and threshold tuning

- Scope: the 30-minute shakedown and the 6-hour rehearsal on `soak` with shortened timeouts allowed and reported (`rehearsal: true`), the rehearsal's footprint measurement, the regression threshold per measurement of the baseline comparison (set from the repeat spread of V.1), the soak thresholds of C5, C8, C9, C11 and C12 tuned from the rehearsal's data, the pipeline proof (the evidence export of Q.3 computes the same criteria as the live cluster, so that a failure of the pipeline cannot look like a failure of the system), and the host checks (the windows power and sleep state is confirmed by the captain as the required action of V.3).
- Consumes: V.1, Q.1 to Q.3.
- Produces: the tuned thresholds (as a value change to the criteria's README) and the rehearsal result.
- Owns: the V row.
- Needs: V.1, Q.3, S.3, D.2.
- Tier: T2.
- Acceptance criteria:
  - [ ] the shakedown and the rehearsal each write a result passing `contracts/baseline/check.sh --as soak`, marked `rehearsal: true`, with the rehearsal's timetable run in full (3 disruptions) and each disruption's annotation on Grafana.
  - [ ] the thresholds' new values are in a table with the rehearsal measurement each came from and the rule used (for C12, the drift of N.2), committed as a `contract-change` PR touching `contracts/baseline/README.md` only.
  - [ ] the evidence of the rehearsal is exported, the cluster is stopped and the criteria are recomputed from the export alone, matching the live verdicts.

### V.3 The weekend soak and the write-up

- Scope: the 72 h run on preset `soak` (a 48 h run first if the captain prefers, as the epic allows): the steady phase, the max-load window of V.4 inside it under Q2's default, the planned disruptions, the 60 h long job with its deliberate pause, the three 30-minute jobs, the store expiry check at hours 27 and 50, the scheduled exports, the 15 criteria, and `docs/characterization/soak-<date>.md` from the template. The run starts only with a first accepted baseline for the preset and host class, a clean rehearsal and the captain's confirmation that the desktop's sleep and power settings allow a 72 h run (a required action only the captain can take).
- Consumes: V.2, Q.1 to Q.3, #15 and #18 closed.
- Produces: the soak result and the write-up.
- Owns: the V row.
- Needs: V.2; #15 closed; #18 closed.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just soak run` completes, or aborts with an infrastructure cause and is repeated at least once (or the captain accepts the abort in the PR), and writes a result passing `contracts/baseline/check.sh --as soak`, whose 15 criteria each carry `pass`, `fail` or `abort`, a value, a bound and a source.
  - [ ] the write-up lists each failed criterion as `defect` or `explained`, with a `revisit` issue link for each defect and the owning epic named, and an aborted run is described as an infrastructure result.
  - [ ] the store check is reported with the object's state at hours 27 and 50, which settles the open question of the epic (a `Days` rule, not a `Date` rule) or states it as not observed.
  - [ ] the evidence export is complete: the manifest's last export is within the shortest retention of the end of the run.

### V.4 The max-load window and the FIFO and fairness review

- Scope: the max-load window (about 6 h under Q2's default, hold-depth above the global cap, no disruption) inside the soak or, under `two_runs`, as its own run; the C7 and C8 results read for the window (caps held, queue wait bounded); and the review the epic hands to #9: if C8 fails or a class starves, per-class queues or fairness come back to #9 as a decision, stated in the write-up with the measured queue ages per class, and if C8 holds the review says plain FIFO held at the measured load.
- Consumes: V.3's run or a separate run, C7, C8.
- Produces: the window result and the review section of the write-up.
- Owns: the V row.
- Needs: V.2; V.3 for the shared run.
- Tier: T2.
- Acceptance criteria:
  - [ ] the window's `reconcile` and the live gauges show the global, tenant and class caps never exceeded and paused jobs not counted (C7), and the queue age per class stays under the bound or the report names the class and time it passed it (C8).
  - [ ] a cap exceeded or a queue age past its bound is a failed C7 or C8, with a `revisit` issue of #8 or #9 filed and linked in the PR; a passing window is recorded with the margin.
  - [ ] the review section states for each of the three classes the median and p99 backlog age in the window, and the decision for #9 (keep FIFO, or open a `revisit` of #9) with the numbers.
  - [ ] no disruption fell inside the window, shown by the timetable and the annotations.

## 5. Order, stubs and spikes

```
spec merged + #13 closed -> 0.1 -> 0.2 -> 0.3 -> H.1 -> H.2 -> H.3 -> N.1
                                      |        |         |-> R.1 -> R.2 -> R.3
                                      |        |-> P.1 -> P.2, P.3, P.4 (need R.1/R.2)
                                      |        N.2 (needs N.1, P.1, Q1) -> N.3
                                      |-> S.1 -> S.2 -> S.3
                             #15 lane 0/I + S.1 -> D.1 -> D.2 (needs #18 lane 0)
                             0, H.1, S.1, D.1 -> Q.1 -> Q.2, Q.3
                             P.1..P.4 + N.1 -> V.1 -> V.2 -> V.3 (#15, #18 closed) -> V.4
exit test after all of the above
```

- Lane 0 merges first and alone (`method.md:57`): 0.1, 0.2 and 0.3 merge in order, and every other lane starts after 0.3.
- Within a lane issues merge in the order shown, and across lanes any order works, except where an issue names a `Needs`.
- The order answer is deps-first (section 0.1): the characterization lanes (H, R, P, N) wait for #14 and #13 only, and run while #15 and #18 build; the soak lanes S, D and Q wait for the contracts of #15 and #18 that section 2 names, and V.3 waits for both to close. This is the order the captain chose, and it is why the soak lanes' T0 logic is written against `FakeCluster` and the recorded catalogue entry.
- The cluster is single-owner: P, N and V runs, #15's scenario runs and #18's T2 runs share `/tmp/dsy-cluster.lock` and queue. The long runs (N.2 about 16 to 31 h, V.2's 6 h, V.3's 72 h) hold the lock for their whole length; the lane issues of other epics that need the cluster wait, so the worker announces a long run to the others before taking the lock, as `scripts/e2e.sh` says of its loop.
- Stubs, each with a conformance test that runs against the stub and against the real thing:
  - the point stubs (0.2) exit 3 with the owner named; each point issue replaces its stub and flips its stub test.
  - `scripts/characterize.sh` and `scripts/soak.sh` (0.3) exit 3 with the owner named; R.1 and Q.1 replace them and flip their `STUB` tests.
  - `FakeCluster` of #15 stands in for the real injectors in D and Q's T0 tests; D.1 and Q.1 each run the same disruption loop against `FakeCluster` at T0 and one entry against the real library at T2, so the fake's behaviour is the real one's.
  - the recorded catalogue entry and recorded checkpoint fields (S.3, D.2) stand in until `contracts/scenario` v1 and `contracts/checkpoint` v1 exist; a test fails when the real contract is present and the record differs.
- Spikes: none gate a lane. Three facts are ordinary first acceptance lines and not spikes: whether two simulate pods fit the two simulate nodes of `soak` (P.1), whether the package mirror runs on `soak` (S.1) and the stalled-run signals of H.2.
- Revisit issues: none is filed with the lane issues. Q1's `preset_replicas` option would add a child of #10 (listed under Consumes when chosen). A criterion that fails is filed by the run that finds it as a `revisit` of the owning epic and holds #16's close (section 0.2); a value PR that the numbers argue for is filed from the reports and does not hold the close.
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
Left untested, and why: extrapolation to a larger cluster (the epic's own risk), a node size above the desktop (no host), a CPU-throttling-free soak (the preset oversubscribes the host's CPUs and the report flags it), `history.cacheTTL`, split service pods and larger payloads (the epic lists them as later experiments), and the disruptions that need a product change (a package index outage if S.1 finds no mirror).
Mutation efficacy: the comparison of R.3, the limit detector of H.2 and the 1.2 bound of C5 are the three places where a wrong number would make a result look right; the weekly pilot of #695 can target them, and the PR of each names the one mutant its test is written to kill.

## 7. Exit test

Run on a clean export of `main`, on the desktop, on a deployed `ci` cluster and then a `soak` cluster, by a worker who did not write the lanes (`method.md:68`).
Each step names its command, its expected result and its evidence file under the PR or `docs/delivery/epics/24-characterization-soak-evidence/` [proposal].
Steps 4 to 7 are the lanes' own runs, so the exit test checks that their reports and results exist and are valid, and re-runs the shakedown and one point only; it does not repeat the 72 h run or the 100,000-job row.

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
- Cluster time, in order: N.1's six rows about 5 h on the harness (no cluster, but the host is busy); P.1 to P.4 about 3 to 5 h each with three repeats; N.2 about 16 h on two slots or about 31 h on one (section 1.2); V.1 re-runs the points once for the baseline, about 2 days; V.2 about 8 h; V.3 72 h; the max-load window 6 h inside it.
- Host constraints: the cluster is single-owner and the host is the desktop of section 0.1. The long runs hold the cluster lock for hours to 3 days, so no other T2 run of #15 or #18 runs meanwhile; the worker announces each long run, and the schedule puts V.3 after #15 and #18 have closed so their runs are not waiting on it.
- Cost: the 100,000-job platform row is the largest single cost (about 16 or 31 h); V.3 is 72 h of wall clock, plus a rehearsal and a shakedown, so the soak path from V.1 to V.4 is about 6 days of cluster time [estimate].
- Lane issues: 28 (0: 3, H: 3, R: 3, P: 4, N: 3, S: 3, D: 2, Q: 3, V: 4), plus the one `revisit` child of #10 only if Q1 `preset_replicas` is chosen.
- Careful review: the lane issues of lane 0 and lane R are filed with the careful marker (section 0.1, careful), because they pin `contracts/baseline` v1 and the first report format.

## 9. Closure

Filled at close.
- Commit: <sha> on `main`, CI run <url>.
- Exit test: <the eight steps, the evidence folder>.
- What was learned and what moved: the node-size table and its first limits, the first accepted baseline, the soak result and which criteria failed and why, the measured throughput at one and two slots, every `revisit` issue filed (a failed criterion that is a defect holds this epic's close; a value PR does not), the answer to Q1 and Q2 and whether the soak's first run was 48 or 72 h.
- Architecture note: refined if a measured limit changed a picture, and `scripts/export-diagrams.sh --check` clean.

Closure addenda, one dated line each, added after close when a `revisit` child issue is filed against this epic:
