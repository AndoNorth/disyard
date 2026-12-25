# Baseline contract

Owner epic: #16 (system characterization and soak tests).
Version: 6, in [VERSION](VERSION).
The [Consumers](#consumers) section names who reads each part.

A baseline here is a measured report of the platform on one preset and one host class: the numbers, the settings they were measured under, and whether the platform stayed correct while they were taken.
Three files carry it: a report of one characterization point or node-size row, the result of a soak run with its 15 criteria, and the timetable of the soak's disruptions.
The report and soak result schemas are generated from the models of `packages/characterize` by `python -m dsy_characterize.gen`, which a test runs with `--check` so that a committed schema cannot drift, and a test reads every valid report and soak vector through the model and back. The timetable has no model, so its schema is written by hand.
Every object refuses a key it does not name.
The vectors hold the shapes of the formats, not measurements: their numbers are worked examples, and a real report comes from a run.

## Report

[report.schema.json](report.schema.json), checked by `check.sh <file> --as report`.
A report has:

- `kind`: `baseline`, `failure` or `rehearsal`.
- `header`: `run_id`, `date`, `point`, `git_sha`, `versions_hash` (SHA-256 of `deploy/versions.yaml`), `preset` (any name matching the pattern of [contracts/preset](../preset/README.md), `^[a-z][a-z0-9-]*$`, or `harness` for a Temporal-only row), `preset_hash` (SHA-256 of the preset file, null for `harness`), `nodes` (each `role`, `count`, `cpus` and `memory_mib` per node, as the preset file gives them, empty for `harness`), `load` (`mode`, `fixed` for rates and sizes that are the same on every cluster size or `relative` for ones scaled to the cluster, the `profile` name, and the `hash` of the load definition), `host` (`cpu_model`, `cores`, `ram_mib`, `kernel`, `wsl`), `host_class`, `allocatable` (`cpu_millis`, `memory_mib` of the cluster), `config` (`slots`, `caps`, `quotas`, `heartbeat_s`, `checkpoint_interval_s`), `scenario` (`hash`, `seeds`), `cache_state` (`cold`, `warm` or `mixed`), `quiet_check` (`passed` and its `findings`) and `rehearsal`.
- `measurements`: each `name`, `unit`, `n`, `warmup_discarded`, `min`, `p50`, `p90`, `p99`, `max`, `mean`, `stdev` and `query`, the source a reader can run again.
- `repeats`: `runs`, `median_run` (a 1-based index into the runs), `spread_pct` and `noisy`.
- `flags`: a subset of `memory_pressure`, `shared_daemon`, `cpu_throttled`, `cpu_oversubscribed`, `single_run` and `slots_drifted`.
- `comparison`: null, or `against` (the previous report's `run_id`, `point`, `kind`, `preset`, `host_class`, `nodes`, `load`, `rehearsal`) and a `delta_pct` per measurement, informational.
- `rows`: the node-size table, each `variant`, `result` (`completed`, `stalled`, `stopped`, `aborted` or `not_run`), `jobs_per_s`, `peak_memory_mib`, `peak_disk_mib`, `first_limit` (`component` and `signal`) and, for a row that did not run, a `reason`.
- `invariants`: `no_job_lost`, `no_job_doubled` and `caps_hold`.

`query` is a Prometheus expression, `ledger:<field>` for a figure read from the load ledger, or `cgroup:<file>` for the sampled `memory.events`.
A `dsy_` name in a Prometheus expression is a series of [contracts/instrumentation](../instrumentation/README.md), with the suffixes of a histogram (`_bucket`, `_sum`, `_count`), and a test reads each one so that a query cannot name a metric that moved.
`first_limit.signal` is one of `throughput_stall`, `memory_stall`, `oom_killed`, `disk_full`, `timeout_storm` and `deadline_exceeded`.
`deadline_exceeded` is a task that its worker stopped at the deadline of its pool, such as an aggregate job that ends `aggregate_timeout`: the task needs more time than the pool gives it.

### Correctness invariants

| Invariant | Meaning |
| --- | --- |
| `no_job_lost` | every accepted job reaches a terminal state or is still running, so `lost` and `unknown` of the `dsy-load reconcile` classes are both zero |
| `no_job_doubled` | no job completed twice, so `duplicated` of the reconcile classes is zero |
| `caps_hold` | the global, tenant and class caps of [contracts/tenancy](../tenancy/README.md) were never exceeded |

A report that breaks an invariant is a `failure` report and never a baseline, and a `failure` report breaks at least one.
A report with `kind: baseline` has every invariant true and `rehearsal` false.

### Rules the loader checks

- A rehearsal (shortened timeouts) is refused as a baseline: a report with `rehearsal: true` is never `kind: baseline`, and a `rehearsal` kind needs the flag.
- A run of the preset `harness` has a null `preset_hash` and no `nodes`; any other run has a `preset_hash` and exactly one `nodes` entry for each of the six roles of the preset contract.
- The comparison is made only against a `baseline` report of the same `point`, `preset`, `host_class`, node shape and load, never against a failure or a rehearsal report.
  The node shape is the set of `role`, `count`, `cpus` and `memory_mib`, and the load is `mode`, `profile` and `hash`.
  A number never crosses cluster sizes or loads.
  Every `delta_pct` names a measurement of the report.
- Noise: `repeats.noisy` is true exactly when `spread_pct` is over 10.
  A point runs 3 times by default, and a run that is not repeated has `runs` 1, the `single_run` flag and a spread of 0.
- `median_run` is not beyond `runs`.
- `min`, `p50`, `p90`, `p99` and `max` of a measurement do not decrease.
- A `completed` row has no `first_limit`, a `stalled` or `stopped` row names one, an `aborted` or `not_run` row names none, and a `not_run` row says why.
  A `first_limit` with no `component` is refused.

## Soak result

[soak.schema.json](soak.schema.json), checked by `check.sh <file> --as soak`.
A result has a `header` (`run_id`, `date`, `git_sha`, `preset`, `host_class`, `rehearsal`, `duration_s`), `criteria` holding exactly `C1` to `C15`, and `abort`: a `cause` of `infrastructure` or `none` with its `evidence`.
Each criterion is `{verdict, value, bound, direction, source, triage}`:

- `verdict` is `pass`, `fail` or `abort`.
- `direction` is `max` when the value must stay at or under the bound (C5) and `min` when it must stay at or over it (C12).
- `triage` is `explained` for a failure that an abort cause or a preflight finding explains, `defect` for one that nothing explains, and `none` otherwise.
  A failure with triage `none` is refused, and so is a pass or an abort with another triage.
- A `pass` has a value inside its bound in its `direction`, a `pass` or `fail` has a value, and an `abort` may have none.
- A criterion with the verdict `abort` needs `abort.cause` `infrastructure` with evidence, and a cause of `none` has no evidence.

### The 15 criteria

The bounds are starting thresholds, all `estimate`, and the first rehearsal's data tunes them by a `contract-change` PR touching this table only.
The criteria code reads each bound from this table and does not repeat it.

| Id | What the value is | Direction | Bound | Unit | Source of the value |
| --- | --- | --- | --- | --- | --- |
| C1 | jobs lost or duplicated | max | 0 | count | `dsy-load reconcile` classes `lost` and `duplicated`, and the event rows |
| C2 | jobs with a second completion plus task commits with no `job.resumed` since the task's previous commit | max | 0 | count | event rows |
| C3 | digests that differ on the host recompute of `verify=1` | max | 0 | count | the host recompute |
| C4 | dead-letter messages that were not injected | max | 0 | count | broker dead-letter counts less the poison entries of the timetable |
| C5 | late maximum working set over the mid-run median, worst long-lived component, with no `OOMKilled` | max | 1.2 | ratio | cAdvisor `container_memory_working_set_bytes`, and `OOMKilled` from kube-state-metrics and the monitor's pod reads |
| C6 | restarts and pod UID changes that the timetable does not explain | max | 0 | count | kube-state-metrics and the timetable |
| C7 | samples with live jobs above the global, tenant or class cap, paused jobs not counted | max | 0 | count | `dsy_admission_live_jobs`, `dsy_admission_cap_jobs`, `dsy_admission_paused_jobs` |
| C8 | backlog age, admission wait and placement time over the last 15 minutes of the run | max | 1800 | seconds | `approximate_backlog_age_seconds`, `dsy_admission_wait_seconds`, `dsy_placement_place_seconds`; the bound is `schedule_to_start_s` of `contracts/temporal/pools.yaml` |
| C9 | worst recovery after a disruption over the bound of its catalogue entry | max | 1.0 | ratio | the timetable and `contracts/scenario` |
| C10 | expected alerts missing, unexpected pages, and a missing `DsyWatchdog` | max | 0 | count | the alert history |
| C11 | scrape availability, read with the store volumes, none over 90 percent | min | 0.99 | ratio | Prometheus `up` and the volume gauges |
| C12 | throughput of the last 24 h over the early steady rate | min | 0.9 | ratio | the ledger and `dsy_` throughput series |
| C13 | progress lost to a crash over the checkpoint interval plus one heartbeat period, worst disrupted long job, which also finishes with the right digest | max | 1.0 | ratio | the checkpoint the next attempt resumed from, the time the store took it, and the status of each job |
| C14 | resume delay of the deliberate pause over its bound, with the slot released and the caps held | max | 1.0 | ratio | the live gauge, the ledger and the status |
| C15 | builds of one compile key over the compile slots, with no cached wasm failing its hash check | max | 1.0 | ratio | the compile claims, the header's slot count and the hash checks |

C5 judges memory pressure by working-set growth and OOM kills only.
The `memory.events` `max` counter is sampled and kept in the run's evidence, but it does not fail C5: it rises each time a cgroup reaches its limit and reclaims, which a database or an object store does continuously once its page cache fills the limit.
C13 reads the checkpoint that the first attempt after a crash resumed from, because the platform hands the newest checkpoint in the heartbeat to the next attempt, while the index row and `task.checkpoint.committed` are written only at segment and attempt ends.
The loss is the time from the store taking that checkpoint to the crash, so a checkpoint stored after the last delivered heartbeat counts as lost, which is why the bound is one interval plus one heartbeat period (10 s, `HEARTBEAT_EVERY_S` of the worker).
C8 judges the end of the run only. The max-load window holds its depth above the global cap on purpose, so its backlog is long by design (about 1,800 s of backlog age and an hour of admission wait in the rehearsals); the window's readings stay in the C8 slice of the run's evidence (`max_load_window`) as information. The window is judged by C7, which reads the caps, and the backlog it leaves must be gone by the end of the run, where C8 reads it; C9 reads only the disruptions of the timetable, and the window holds none.
The working set counts anonymous memory and leaves out the inactive page cache, so a leak still shows in the ratio, and a component starved of memory shows in the throughput of C12 and the backlog age of C8.

## Timetable

[timetable.schema.json](timetable.schema.json), checked by `check.sh <file> --as timetable`.
A timetable has `run` (`length_s`, `rehearsal`, `max_load_window` as `start_s` and `end_s` or null) and `entries`, each `at_s`, `scenario` (an `id` of the [scenario catalogue](../scenario/README.md), read from `contracts/scenario/catalogue.yaml`), `seed` and `ends_at_s`.
The loader refuses:

- an entry that starts or ends in the first or the last hour of the run, or in the first or last tenth of a rehearsal;
- an entry that overlaps the max-load window, and a window that is not inside the run or does not start before it ends (a `schema-violation`, as is an entry that does not end after it starts);
- two entries that overlap;
- a scenario that is not a catalogue id.

## Vectors

[vectors/](vectors/) holds a directory for each file kind (`report`, `soak`, `timetable`) with `valid/` files and `invalid/<reason>/` files, as JSON.
`check.sh` exits 0 for a valid file and prints `ok <file>`, and exits 1 with `reason: <code>: <detail>` on stderr for an invalid one, where `<code>` is the name of the directory the file is in.
It exits 2 for a usage error.
Without `--as` the kind is read from the file's `schema` key.

| Kind | Reasons |
| --- | --- |
| report | `missing-query`, `first-limit-without-component`, `comparison-mismatch`, `invariant-broken`, `failure-without-broken-invariant`, `rehearsal-as-baseline`, `noisy-flag-mismatch`, `repeats-mismatch`, `row-limit-mismatch`, `not-run-without-reason`, `percentiles-out-of-order`, `schema-violation` |
| soak | `criteria-count`, `pass-beyond-bound`, `fail-without-triage`, `abort-without-cause`, `criterion-without-value`, `triage-mismatch`, `schema-violation` |
| timetable | `entry-in-excluded-window`, `entries-overlap`, `unknown-scenario`, `schema-violation` |

## Consumers

| Part | Read by |
| --- | --- |
| report | the points, the renderer and the comparison of #16 (lanes P, N, R), the first baseline and the unmeasured-number sweep (lane V) |
| soak result and the 15 criteria | the criteria code, the runner and the write-up of #16 (lanes S, Q and V), and the guarantees document of #15 for C1, C2 and C13 |
| timetable | the timetable generator and the runner of #16 (lanes D and Q) |

A change after the pin is a `contract-change` PR with a consumer list and a version bump, as [docs/contracts.md](../../docs/contracts.md) says.
