# Load test runbook

How to drive the platform with `dsy-load`, the load tool, through the dispatch API, and how to read what it leaves behind.
The tool is a client of the API and never publishes to the broker, so it exercises the path a user takes.
Its contracts are in [docs/contracts.md](../contracts.md), and its design is the epic breakdown in `docs/delivery/epics/21-load-cli.md`.

## Before a run

- A `ci` cluster is up and ready, from `nix develop -c just up` (see the [operator runbook](operator.md#bring-up)).
- Nothing else holds the cluster, because the cluster is single-owner (see [The cluster lock](#the-cluster-lock)).
- The API answers on `127.0.0.1:18081` (dispatch) and `127.0.0.1:18080` (control), the host ports of `deploy/host/ports.yaml`.
  The commands take `--endpoint` (dispatch) and `--control-endpoint` (control) for other ports, and a command that reads a run's ledger uses the endpoint the run line recorded.
  `DSY_LOAD_API=<dispatch host:port>,<control host:port>` names other ports to the readiness check of the recipe and to the cluster tests.
- The results of a job are read back from the object store, for `--verify` only.
  The cluster publishes no host port for it, so open one first with `kubectl --context kind-dsy -n dsy-infra port-forward --address 127.0.0.1 svc/objectstore 8333:8333`, which is the address that `--store-endpoint` defaults to.
  The cluster tests open their own forward on a free port.

Every command runs as `nix develop -c just load-test <command> ...`.
The six presets are files, so a command names the file:

```sh
P=packages/loadgen/src/dsy_loadgen/presets
```

## The commands

| Command | Does | Touches the network | Takes the lock |
| --- | --- | --- | --- |
| `validate FILE` | checks a scenario against the contract and the `ci` profile | no | no |
| `plan FILE` | prints the schedule hash, or the policy hash of a `hold-depth` scenario | no | no |
| `run FILE [--run-id ID] [--resume ID]` | submits the scenario and writes the ledger | yes | yes |
| `status RUN [--jobs] [--json]` | counts per status of the run's batches, and the depth of each tenant | yes | no |
| `summary RUN [--json]` | submit counts and latencies, from the ledger alone | no | no |
| `reconcile RUN [--wait] [--verify FRACTION] [--recover] [--times]` | classes every entry of the ledger against what the API shows | yes | no |
| `control RUN ACTION --batch KEY \| --group NAME \| --job ID \| --sample F --seed N` | pauses, resumes, cancels or terminates the jobs of a run | yes | no |
| `aggregate RUN [--verify]` | runs an aggregate-only job over the results of a run | yes | yes |
| `calibrate [--api]` | measures the client's own ceiling | with `--api` | with `--api` |

A command refuses with exit 4 when the API's `/readyz` is not 200 or the lock is not taken in 900 s.
Exit codes of every command: 0 ok, 1 a check failed, 2 usage, 4 refused.

## Check a scenario before sending it

```sh
nix develop -c just load-test validate $P/smoke.yaml
nix develop -c just load-test plan $P/smoke.yaml
```

`validate` prints `ok: <file>`, or one `reason: <code>: <path>: <detail>` line for each fault and exits 1.
`plan` prints the schedule line by line and ends on `sha256 <hash>`.
The same file and seed print the same hash, and the hash of each preset is recorded in `packages/loadgen/tests/presets/test_presets.py`.

## The presets

Sizes follow the throughput of the `ci` simulate pool, which does 1 s of task per second when warm, see [the profile](../delivery/epics/21-load-cli-evidence/profile/README.md#2-the-simulate-pool-945), and not capacity figures.
`burst-2k` and `mixed` are sized to the wall time per job of the [re-measurement](../delivery/epics/21-load-cli-evidence/rerun/README.md) on a fresh cluster with the pool at 250m, which holds cold module caches and warm-ups, with a margin of a quarter.
A later cluster run, for instance after the fix of the simulate pool's module cache, may allow larger sizes, and then the job counts and the stated times change together.
The [re-measurement at `8ea4e18a`](../delivery/epics/21-load-cli-evidence/rerun-962-970/README.md#sizes-that-the-measured-time-per-job-suggests) measured 1.17 s per `burst-2k` job and 52 s per `mixed` job, and the [final session](../delivery/epics/21-load-cli-evidence/final/README.md) 1.12 s per `burst-2k` job; the stated times use the final session's figure.

| Preset | What it sends | `verify` | Use it to |
| --- | --- | --- | --- |
| `smoke` | 10 level 0 jobs in one call, with a `digest_list` aggregate | 1.0 | prove the tool and the path after a deploy, about a minute |
| `burst-2k` | one call of 2,000 level 0 jobs, with a `digest_list` aggregate | 0.01 | send a burst in one call and drain it, about 47 min on a fresh `ci` cluster: 1.12 s per job as measured, 2,000 jobs drained in 2,235 s, plus a margin of a quarter |
| `short` | 5 jobs of about 10 minutes of level 1 work, one call of 1 every 20 s, about 52 min of simulate work | 0 | watch a steady stream of long-class jobs |
| `long` | 1 job of 2 hours of `paced_sim` work that saves a checkpoint, about 2 h 3 min of simulate work | 0 | exercise pause and resume on jobs that run for hours |
| `mixed` | 20 jobs for a `short` and a `long` tenant, a quarter of the short calls on a bundle that fails to compile, one scheduled pause and resume and one scheduled cancel | 0 | see every outcome class in one run, about 22 min on a fresh `ci` cluster: 52 s per job as measured, 20 jobs took 1,045 s, plus a margin of a quarter |
| `max-load` | `hold-depth` at 1,500 accepted entries, above the global cap of 1,000 | 0 | keep admission's backlog full |

A run takes a name with `--run-id` and then the run directory is `<state>/<name>`; without one the name is the UTC time and six hex digits:

```sh
nix develop -c just load-test run $P/smoke.yaml --run-id demo
nix develop -c just load-test reconcile demo --wait --verify 1.0
```

`run` prints `run <id>: <n> calls sent` and exits 0 when every call was answered.
A run stopped by SIGTERM sends no new call, waits until each call it sent is answered and written to the ledger, adds a `note` line, prints `run <id>: <n> calls sent, stopped by SIGTERM` and exits the same way; `--resume` then sends the scheduled calls it had not sent.
`reconcile --wait` polls until no entry is `in_progress`, then prints one line for each class and exits 0 when the run is clean.

`max-load` keeps sending for as long as the cluster takes to drain 4,000 one-minute jobs, which is about 69 hours of simulate work, so end it as in [Stop a run](#stop-a-run).
`max-load` refuses to start when the tenant already has entries at `accepted`, because it holds a depth and not an increment.
Cancel what is there, or pass `--allow-backlog`.

## The ledger

Each run has a directory under `${DSY_LOAD_STATE:-$XDG_STATE_HOME/dsy-load}`, which is `~/.local/state/dsy-load` by default, on the host and never in the cluster.

| File | Holds |
| --- | --- |
| `ledger.jsonl` | one JSON object per line: `run`, `request` (written before a call is sent), `call`, `entry` (written after its answer is read), `control`, `observation` and `note` |
| `scenario.json` | a copy of the scenario, written before the first `request` line |
| `reconcile.json` | the output of the last `reconcile` of the run |
| `calibrate.json` | the output of `calibrate` |
| `controls/` | the job ids of a control that reached more than 1,000 jobs |

The ledger is append-only.
A `request` exists before the system can lose its call, so the ledger is the witness that the system cannot forge.
`summary` reads it offline, and a crashed run is resumed from it:

```sh
nix develop -c just load-test summary demo
nix develop -c just load-test run $P/smoke.yaml --resume demo
```

A resume resends every call that the ledger does not show as fully answered, and each answered entry comes back `duplicate`, so a resend is safe.

## Read `reconcile`

`reconcile` puts each entry of the ledger in one class, the first that matches in this order: `duplicated`, `lost`, `unknown`, `unexpected`, `rejected_expected`, `stopped_expected`, `failed_expected`, `paused_expected`, `completed`, `stuck`, `in_progress`.

| Class | Means | Failing |
| --- | --- | --- |
| `completed` | the job `succeeded`, and with `--verify` its summary equals the expected one | no |
| `failed_expected` | `failed` or `partial`, from a call that used the faulty bundle or a shape with failing chains | no |
| `stopped_expected` | `cancelled` or `terminated` after the ledger holds a `control` line for it | no |
| `paused_expected` | `paused` after a `pause` line and before any `resume` line | no |
| `rejected_expected` | rejected with the reason the scenario's `duplicates.conflict` or `expect.reject` names | no |
| `in_progress` | `accepted`, `admitted`, `running` or `resume-pending`, inside the grace period | no |
| `stuck` | the same statuses after the grace period (4 h by default, `--grace`) since the job's last observed change | yes |
| `unexpected` | a terminal status the scenario did not expect, a pause nobody issued, a dead letter, or a rejection for another reason | yes |
| `lost` | the ledger holds the entry as accepted and the API says `JOB_NOT_FOUND`, or the batch counts total fewer than the ledger sent | yes |
| `duplicated` | two job ids for one key, a job id that differs from the key's own, a batch total above the keys sent, or two results for one task | yes |
| `unknown` | an index of a `request` that has no `entry`: the client died or the call was cut | yes |

`reconcile` exits 0 only when `stuck`, `lost`, `duplicated`, `unexpected` and `unknown` are all 0.
It also prints the age of the oldest `in_progress` and `stuck` entry and the key of each entry that is not clean.

- `unknown` after a crash is not damage: `run --resume` resends the call, or `reconcile --recover` resolves each index from the batch's job pages.
- `--verify FRACTION` reads the `summary.json` of that share of the succeeded jobs and compares it with the summary the seeds and the scenario predict.
  It is refused above 2,000 accepted jobs, and a run is verified only while its `scenario.json` still hashes to the run line's.
- `--times` reads each job once, as `reconcile` first sees it ended, and keeps its `created_at` and `terminal_at` on its `job` line, because the job pages carry no times.
  `summary` then gives the job latency, and the characterization points read their end times from these lines.
  It is off by default, because it costs one job read per job.

## Stop a run

```sh
nix develop -c just load-test control demo cancel --group acme
nix develop -c just load-test reconcile demo --wait
```

`--group` takes every call of a logical batch, and `--batch` one call's key, both read from the `request` lines of the ledger.
The group of a preset is its tenant's name, `acme` here, and a batch key is `<scenario>-<run id>-<call index>`, such as `smoke-demo-0`.
`--job` takes one job id, and `--sample 0.1 --seed 7` a share of the accepted jobs.
`control` prints `applied`, `requested`, `noop` and `refused` counts, and a refusal of one job never stops the rest.
A `run` that is still sending keeps sending, so stop it first.
`kill <pid>` sends it SIGTERM, which leaves every call it sent answered in the ledger.
`Ctrl-C` cuts the call that is open, and `reconcile --wait --recover` then resolves it.

## The client's own ceiling

```sh
nix develop -c just load-test calibrate
nix develop -c just load-test calibrate --api
```

Without `--api` the tool drives a null server in its own process, so the figure is what the client can send at all.
With `--api` it then submits batches to the deployed API, reads the depth once and cancels every batch it made.
It prints `entries_per_s`, `calls_per_s` and the sample count for each target, the time of one depth read, and writes `calibrate.json`.
Read a rate that the API shows for a run next to the ceiling: a result near the ceiling measures the client, and not the platform.

## The cluster lock

The cluster is single-owner, so every recipe that starts work on it takes `/tmp/dsy-cluster.lock`.
`just load-test` takes it for `run`, `aggregate` and `calibrate --api`, waits up to 900 s, and exits 4 when the wait runs out.
It takes no lock for `validate`, `plan`, `status`, `summary`, `reconcile` and `control`, so a read works while another run holds the lock, and `control` can stop a live run without waiting for the lock of that very run.
The `dsy-load` command itself never locks.

A caller that already holds the lock says so, and the recipe does not wait on it again:

```sh
flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 nix develop -c just load-test run $P/smoke.yaml
```

## Observers

With the observability stack on (`DSY_OBS=on` at `just up`), a run also writes Grafana annotations tagged `load` at its start, its end and each control action, and reads the admission gauges before and after.
A scenario with `observers.prometheus.wait_published: true` waits until `dsy_dispatch_unpublished_jobs` reads 0 and prints the seconds it took, accurate to the 30 s scrape interval.
Without the stack, each observer prints one warning, writes a `note` to the ledger and the run goes on.
The gauges are read through a `kubectl port-forward` to Prometheus that the run opens, and the forward ends with the run however it ends: finished, refused, failed or killed.

## The exit test

`packages/loadgen/tests/e2e/test_exit_test.py` holds the checks of the exit test, each marked `cluster` and skipped unless `DSY_LOAD_API` is set:

```sh
flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 DSY_OBS=on \
  DSY_LOAD_API=127.0.0.1:18081,127.0.0.1:18080 \
  nix develop -c uv run --frozen python -m pytest packages/loadgen/tests/e2e -m cluster
```

It needs a `ci` cluster with the observability stack on, and leaves the run directories as the evidence.
The third measured session passed all 13 steps in one pytest run of 2 h 35 min, see [the evidence](../delivery/epics/21-load-cli-evidence/README.md).
The run after the fixes of #951 to #956 took 1 h 19 min and passed 10 steps: steps 4, 10 and 13 failed on a full application database, see [the re-measurement](../delivery/epics/21-load-cli-evidence/rerun/README.md).
The run after the connection budget and the module cache cap took 1 h 36 min and passed all 13 steps, see [the next re-measurement](../delivery/epics/21-load-cli-evidence/rerun-960-961/README.md); it ran the 40-job `mixed`, which took 2,279 s.
`mixed` is 20 jobs and is stated at about 22 minutes on a fresh `ci` cluster, from the 52 s per job measured for it (1,045 s), so step 6 has a 3,600 s limit of its own, and the `run` and the `reconcile --wait` of that step pass the same limit to the subprocess, which has 3,600 s otherwise.
The simulate pool of `ci` is one pod of 250m that runs one task at a time, so it passes about 1.1 level 0 jobs per second and a job of 30 s of work takes about 31 s: the arithmetic and the measurements are in [the profile](../delivery/epics/21-load-cli-evidence/profile/README.md).
Step 12 took 51 minutes before the fixes (the call of 100,000 entries was accepted in 1,158 s, and the cancel and `reconcile --wait` of 100,000 jobs took the rest) and 22 minutes after them (the call took 267 s), and 34 minutes in the run after that (the call took 307 s, and the cancel and `reconcile --wait` took 1,713 s).
A step that fails can leave jobs behind, and the next steps then wait behind them, so after a failure cancel the runs it left (`control RUN cancel --group acme`) before running the rest again.
Steps 2 and 8 go together: step 8 aggregates the smoke run that step 2 waits on, so run `-k 'step_2 or step_8'` and not step 8 alone.
`DSY_LOAD_SKIP_100K=<reason>` skips step 12 when the database volume cannot hold 100,000 rows, and `DSY_LOAD_STORE` names another object store.

| Step | What it proves | Test or command |
| --- | --- | --- |
| 1 | `validate` accepts a preset and names an unknown tenant | `test_step_1_validate_accepts_a_preset_and_names_an_unknown_tenant` |
| 2 | `smoke` ends with 10 `completed`, all summaries as expected | `test_step_2_smoke_completes_with_every_summary_equal_to_its_expected_one` |
| 3 | the plan hash is stable, and a resume sends nothing | `test_step_3_the_plan_is_stable_and_a_resume_sends_nothing` |
| 4 | a resent call answers `duplicate`, and the publish time is printed | `test_step_4_a_resent_call_answers_duplicate_and_the_publish_time_is_printed` |
| 5 | held admission leaves the 2,000 jobs of `burst-2k` at `accepted`, a cancel stops them | `test_step_5_a_held_admission_leaves_2000_accepted_and_a_cancel_stops_them` |
| 6 | `mixed` ends with every outcome class accounted for | `test_step_6_mixed_ends_with_the_faulty_calls_failed_and_nothing_lost` |
| 7 | a paused job shows `paused` and ends `succeeded` | `test_step_7_a_paused_job_shows_paused_and_ends_succeeded` |
| 8 | an aggregate-only job over the smoke results succeeds | `test_step_8_an_aggregate_only_job_over_the_smoke_results_succeeds` |
| 9 | `calibrate --api` prints the ceiling and leaves a clean ledger | `test_step_9_calibrate_prints_the_ceiling_and_leaves_a_clean_ledger` |
| 10 | `max-load` holds the depth for two minutes and loses nothing | `test_step_10_max_load_holds_the_depth_for_two_minutes_and_loses_nothing` |
| 11 | the smoke run left a start and an end annotation | `test_step_11_the_smoke_run_left_a_start_and_an_end_annotation` |
| 12 | one call of 100,000 entries is accepted and cancelled clean | `test_step_12_one_call_of_100000_entries_is_accepted_and_cancelled_clean` |
| 13 | a killed client leaves `unknown`, and a resume resolves it | `test_step_13_a_killed_client_leaves_unknown_entries_that_a_resume_resolves` |
| 14 | the gates are green | `nix develop -c just pre-pr`, then `nix develop -c just ci --checks` |

Step 12 loads Postgres with 100,000 rows, so run it last and then `just nuke`.
