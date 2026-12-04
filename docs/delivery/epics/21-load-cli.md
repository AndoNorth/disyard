# Epic #14: Load dispatch CLI - breakdown

Status: draft, the captain's four decisions are settled in section 0, awaiting the captain's review of the spec
Epic: https://github.com/AndoNorth/disyard/issues/14
Architecture note: none new, and `docs/architecture/20-dispatch-and-control.drawio` is unchanged, because the tool is a host-side client of an existing interface; lane L0 adds the load contract to `docs/contracts.md` and to `docs/architecture/15-contracts.drawio`
Verifier: none, per `docs/delivery/method.md` (the verifier convention is retired).
Depends on (closed epics): #1, #2, #4, #5, #3, #12, #11, #6, #9, #10, #7, #8, #24, #17 (both passes), #694 and #695.
Depends on (open work): #13 only for the optional observers of D6 (Prometheus and Grafana), which the tool works without.

Evidence marks: `[read]` means read on `main` at `1450f695` on 2026-11-29 while preparing this spec, and nothing was executed beyond read-only commands.
`[proposal]` marks a figure, a name or a shape that this spec chooses and a lane pins, and that a measurement or the captain can change.
The epic issue body was read on 2026-11-29 and has no comments.
It was created on 2026-10-24 and last edited on 2026-10-27, before the dispatch and control API was built, so where the body and the landed code or a pinned contract disagree, the landed code and the contract win, and section 1.1 lists each case.
Method: [docs/delivery/method.md](../method.md).
Models: [docs/delivery/epics/18-observability.md](18-observability.md) and [docs/delivery/epics/19-platform-seams.md](19-platform-seams.md).
Numbering: files 15 and 16 are unused and the sequence ends at 20, so this file is 21; the number is a position and not the epic number, as in the sibling specs.
Tiers as in the sibling specs: T0 host Python with no runtime, T1 containers through `dsy_itest`, T2 the cluster from `just up` plus `scripts/tilt/run.sh ci` on preset `ci`.
Every command takes `nix develop -c`, every Python command also takes `uv run --frozen`, and every T2 command runs under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 ...`.
Figures marked "estimate" are proposals that the first measured run or #16 replaces.

## 0. Decisions for the captain (max 5)

Four questions were put to the captain and all four are settled.
The lanes build on the decisions below, and nothing in this section is open.
The only items that wait for the captain are the read of PR 1 of lane issue L0.4 before it merges and the read of the broker memory result of its PR 2 (Q4).

**Q1 (settled). The tool does not read every result: it verifies result content at small scale only.**
`reconcile` can say that a job ended `succeeded`, but only a read of the result proves that it holds the expected answer.
The status read returns result references with a `sha256` of the stored bytes, and the host check compares parsed values and never bytes (`contracts/workload/README.md`, result format), so a status read alone cannot verify a digest.
The smoke gate already reads results as the read-only `export` identity (`packages/acceptance/src/dsy_acceptance/clients/store.py:8-16` takes the identity, `smoke/__init__.py:297-305` passes `export`, and `contracts/store/roles.yaml:30-31` makes it `get` and `list` on `dsy-results`), and the tool does the same.
- Small scale: a scenario key `verify` (`--verify` overrides it) sets the fraction of jobs whose `summary.json` is read as the `export` identity and compared with `dsy_kernel.summary.expected_summary`; a fraction above 0 samples `ceil(fraction * jobs)` jobs, at least 1.
  The purpose is to prove that the load test tests what it should, which is that the jobs it submits compute the answer they are meant to.
  One `summary.json` of a `digest_list` job holds the digest of every chain of the job, so one object read verifies the whole job.
  A shape with no aggregate writes no `summary.json`, so `validate` refuses (`verify-without-aggregate`) a `verify` above 0 for a scenario with a shape whose `aggregate` is none, and the presets with a `verify` above 0 use `digest_list`.
- Large scale: the tool checks only the overall pass and fail rates, which are the `reconcile` classes, and the dashboards.
  The verify fraction is 0 for every large scenario, and `validate` refuses (`verify-above-scale`) a scenario with `verify` above 0 whose job count is above `verify_max_jobs`, which is 2,000 [proposal]; `reconcile --verify` and `aggregate --verify` refuse the same way (exit 2) for a run whose ledger holds more accepted jobs than that.
- Preset values: `verify` is 1.0 in `smoke`, 0.01 in `burst-2k`, and 0 in `short`, `long`, `mixed` and `max-load`, because those are sized as large scenarios.
  A matrix point that changes the job count above `verify_max_jobs` carries `verify: 0` in its own point.

**Q2 (settled). Prometheus and Grafana are optional, and a missing stack is a warning.**
The API gives the tool everything it needs to submit, control and read status, including the depth for hold-depth (D8).
Three things need more, and each is an optional observer: the number of accepted jobs the reconciler has not published yet (issue #518 measures exactly this on a 2,000-job resend), run and disruption annotations on dashboards (the observability spec lists them among the deferred items written by #14 and #15 (`docs/delivery/epics/18-observability.md:128`)), and a before and after read of admission gauges for a run header.
Each observer is read-only against Prometheus through the `dsy_obs.query` client, or a `POST /api/annotations` to Grafana with the state-directory credential as the smoke results push does (`packages/acceptance/src/dsy_acceptance/smoke/results.py:115-120`).
When an observer's stack is missing or unreachable, the tool prints one warning line, records it as a `note` in the ledger, skips that observer, and the run proceeds.
The tool never refuses, and never exits 4, because of a missing observer.

**Q3 (settled). #14 and #16 share the tool, not live runs.**
#14 and #16 do not share live runs.
Each runs fully in turn, the cluster is reset between them (`just nuke`, then `just up`), and #16 starts only after #14 closes.
They share only the tool, the scenario format and the six presets.
- #14 ships the scenario schema, the matrix mechanism, the shape library and the six presets of lane P: `smoke`, `short`, `long`, `mixed`, `max-load` and `burst-2k`.
- #16 owns every file named `characterize-*` and `soak-*` under the presets directory, written against the pinned schema, and the parameters in them.
  The sweeps and the soak parameters depend on caps and cluster capacity that #16 measures (the epic's own open question "Which presets are sized by the final cluster capacity (#2) and the caps from #8?"), so #14 cannot size them before the first characterization run.

**Q4 (settled). Lane 0 of this epic adds the extra tenants and priority classes to the `soak` profile.**
The tenancy contract at version 4 lists two tenants, `acme` and `e2e`, and one priority class, `standard`, in every profile (`contracts/tenancy/tenancy.yaml`), and the API answers `UNKNOWN_TENANT` for any other tenant and `UNKNOWN_PRIORITY_CLASS` for any other class.
#16's soak wants a steady tenant, a flooding tenant and a long-job tenant, and the epic's goal speaks of "tenants, priorities".
Lane 0 of this epic adds them, in lane issue L0.4, to the `soak` profile of the tenancy contract only; the `ci` and `dev` profiles keep `acme`, `e2e` and `standard`.
- L0.4 is two PRs, because `docs/delivery/method.md:61` makes a cross-lane change a PR that touches `contracts/` only.
  PR 1 is a contract change of the tenancy contract (owner #7) and touches `contracts/` only, except for the one assertion of `packages/broker/tests/test_tenancy.py` that `soak` equals `ci`, which its figures make false and which `main` cannot carry red (`method.md:90`); the PR names that single departure from `method.md:61`.
  PR 2 moves the broker topology, because an intake queue exists for each tenant and priority class of a profile, and it opens after PR 1 has merged.
  Lane L0 owns the broker files that PR 2 edits, for that PR only, and #7 owns them otherwise.
- PR 1 needs the captain's read before it merges: it carries the `contract-change` label, its title and the first line of its body say "needs the captain's read before merge", and no worker merges it without the captain's go-ahead.
  PR 2 records the captain's read of its broker memory result in the PR before it merges.
- The tool stays correct for any profile: tenants and classes are data that `validate` checks against the tenancy profile it is given, and it supports any number of both.
  The names of the new tenants and classes are the captain's to confirm in the same read, and so are the `soak` figures; the draft names and figures are in L0.4.


### 0.1 Settled by landed code and pinned contracts

These are not questions.
They replace or sharpen text of the epic body, and section 1.1 names the body line each one changes.

| # | Decision | Source |
| --- | --- | --- |
| 1 | The tool is a client of the two NodePorts, `dispatch-api` on `127.0.0.1:18081` and `control-api` on `127.0.0.1:18080`, which work without Tilt | `deploy/host/ports.yaml:4-9`, `deploy/dispatchapi/README.md:33-34` [read] |
| 2 | A batch has one template, sent once in the header line, and one entry per job holding `index`, `seed` and `parameters`; a job differs from another in its seed and its declared parameters only | `contracts/api/schemas/batch-header.schema.json`, `batch-entry.schema.json` [read] |
| 3 | The batch key is required and never generated by the API, and the key of a job is its entry's `submission_key`, else `<batch key>/<index>`; the job id is `dsy_keys.job_id(tenant, key)`, so the tool computes every job id itself | `contracts/api/README.md:35-36`, `packages/keys/src/dsy_keys/` [read] |
| 4 | The priority class and the job class are set by the submitter, in the header with entry overrides, defaulting to `standard` and `short`, and `dsy_plan.stats.class_hint` derives `short` or `long` from the critical path bound of a plan and the profile's `class_threshold_s` of 3,600 s | `contracts/api/README.md:37`, `packages/plan/src/dsy_plan/stats.py:79-82`, `contracts/job/limits.yaml:23` [read] |
| 5 | The depth read is `GET /v1/tenants/{tenant}/depth`, rows at `accepted` keyed by priority class then job class, straight from the job rows | `contracts/api/routes.yaml:39-44`, `contracts/api/schemas/depth.schema.json` [read] |
| 6 | The batch reads are `GET .../batches/{batch_key}` (counts per status) and `GET .../batches/{batch_key}/jobs` (pages of at most 1,000, in job id order, filter by status); the job read is `GET .../jobs/{job_id}` on the control listener and carries `published`, `created_at`, `terminal_at`, `trace_id`, `results[]` and `dead_letter` | `contracts/api/routes.yaml:21-52`, `contracts/api/schemas/job-status.schema.json` [read] |
| 7 | Control is four actions on one job or on a whole batch (`cancel`, `terminate`, `pause`, `resume`), and a batch control call answers one line per job then a summary | `contracts/api/routes.yaml:53-68` [read] |
| 8 | The API does not read an inbound `traceparent`, and it returns a `trace_id` on every entry answer; the tool records the returned ids in its ledger instead of sending one | `packages/dispatchapi/src/dsy_dispatchapi/service/routes.py:112`, `contracts/api/schemas/entry-answer.schema.json`, `contracts/api/README.md` (trace context) [read] |
| 9 | The limits on entries per call, bytes per entry line, submit calls in flight per tenant and per process, requests in flight per process, and idle read and write time are those of the API contract, and the answer is read while the body is sent | `contracts/api/README.md` (limits and bodies) [read] |
| 10 | Quotas, caps and reserve interval of profile `ci`, all marked estimate in the contract (`dev` shares them, and `soak` shares them until L0.4 gives it its own) | `contracts/tenancy/tenancy.yaml:7-20` [read] |
| 11 | Nominal durations come from `packages/runtime/src/dsy_runtime/catalogue.yaml` (`units_per_second: 677.9` of `cpu_burn` on one uncapped host core; a duration in a pod is the host duration divided by the pod's CPU in cores, so the rate in a pod is 677.9 times those cores), and the 250m simulate slot gives about 170 units a second | `catalogue.yaml:18`, `packages/dispatchapi/src/dsy_dispatchapi/smoke/__init__.py:70-73` [read] |
| 12 | Per-job expected results are `dsy_kernel.expected.expected_digest(workload, seed, args)`, and the expected summary of an aggregate is `dsy_kernel.summary.expected_summary(aggregation, args, inputs)` | `packages/kernel/src/dsy_kernel/expected.py:13`, `summary.py:53` [read] |
| 13 | The aggregate index of an aggregate-only job is built with `dsy_artifactclient.aggregate.build_index(entries, header, out)` from entries sorted by task id and uploaded with `PUT .../objects/index/{sha256}`; an index object is capped at 128 MiB | `packages/artifactclient/src/dsy_artifactclient/aggregate.py:53`, `docs/delivery/epics/06-artifact-passing.md:87,113` [read] |
| 14 | Source bundles are built by `python -m dsy_workloads.bundle --out DIR [--variant NAME]`, and a variant changes the bundle's bytes and so its compile cache key | `packages/workloads/src/dsy_workloads/bundle.py:1-6` [read] |
| 15 | Run and disruption annotations are written by #14 and #15 through Grafana's `POST /api/annotations`, which #13 only enables | `docs/delivery/epics/18-observability.md:128`, `deploy/obs/grafana/README.md:50-52` [read] |
| 16 | Recipe exit codes are 0 ok, 1 a check failed, 2 usage, 3 stub, 4 refused; `just load-test` and `just characterize` are stubs that exit 3 today | `scripts/load-test.sh`, `scripts/characterize.sh`, `docs/acceptance-ladder.md:21-22` [read] |

### 0.2 Defaults the lanes build on

| # | Default | Why |
| --- | --- | --- |
| D1 | One new package, `packages/loadgen`, imported as `dsy_loadgen`, with a console script `dsy-load` and `python -m dsy_loadgen`; it is not part of `dsy_acceptance` | `dsy_acceptance` is test tooling for the smoke gate and e2e suite with its own recipe contract (`packages/acceptance/README.md`), and the load tool has its own commands, ledger and lifetime |
| D2 | The HTTP client is the standard library: `http.client` with chunked transfer and a thread reading the answer while another sends, the technique of `dsy_acceptance.clients.api.stream` (`api.py:34-68`) | the contract demands a reader that reads while it sends, and the epic keeps "no new framework until the batch size or rate proves it needed" |
| D3 | The tool imports the answer and request models from `dsy_dispatchapi.models`, the key formulas from `dsy_keys`, the validator from `dsy_jobcheck`, the class hint from `dsy_plan`, and the expected values from `dsy_kernel`, and never imports service code (`service/`, `reconciler.py`, `submit.py`) | one definition of every shape, so client validation cannot drift from the server's; `dsy_dispatchapi.models` pulls `dsy_workflow.models`, so the host needs the workspace, which the dev shell has |
| D4 | Seeds are a pure function of (scenario seed, job number): `seed_n = int.from_bytes(sha256(f"{scenario_seed}:{n}")[:8], "big") & (2**53 - 1)` [proposal] | the same seed list recurs across matrix points and across runs, which the epic asks for, and a seed never collides with the API's limit of 9,007,199,254,740,991 |
| D5 | One call carries one batch key and one template, and this spec says "call" for it and "logical batch" for the N jobs of a scenario that D7 splits into calls; the batch key is `<scenario>-<run id>-<point>-<n>` with `n` the ordinal of the call in the run, at most 200 characters, and the run id is `<UTC date and time>-<6 hex>` unless the caller gives one; the calls of one logical batch share a `group` in the ledger, `status` and `reconcile` work per call and per group, and `control --batch <key>` takes one call's key while `control --group <name>` takes every call of a group [proposal] | a crashed run resumed under the same run id re-derives every batch key, so the unique constraint on (tenant, submission key) absorbs a resend (`contracts/api/README.md`, resend is safe) |
| D6 | The ledger is JSON Lines, append-only, one directory per run under `${DSY_LOAD_STATE:-$XDG_STATE_HOME/dsy-load}/<run id>/` on the host, never in the cluster; a `request` line is written and flushed before its call is sent and an `entry` line after its answer is read, and a line is flushed at most 1 s later; the run directory also holds `scenario.json`, a copy of the scenario written before the first `request` line, and each `request` line records `job_base`, the job number of its index 0, so the job number, seed and expected result of every entry are known from the run directory alone | the ledger is the witness that the system cannot forge, so a request must exist before the system can lose it |
| D7 | The cache mix is a number of distinct bundle variants V, and a logical batch of N jobs becomes V calls with N/V entries each, one template and one batch key per call | a call has one template (settled 2), so "every job its own bundle" cannot be one call, and V is how many distinct compile keys the compile pool sees |
| D8 | Hold-depth reads `depth` per tenant every `arrival.poll_s` (default 2 s), sums the cells of the scenario's classes, and when the sum is below K submits `min(max_call, K + headroom - depth)` entries; `max_call` defaults to 100,000 and may not exceed it, and `headroom` defaults to 20 percent of K | the read is a row count with no scrape lag, and Postgres, not the broker, holds the backlog (S7, #518) |
| D9 | Exit codes of every command: 0 ok, 1 a check failed (`validate` issues, `reconcile` with stuck, lost, duplicated, unexpected or unknown entries), 2 usage, 3 stub, 4 refused (endpoint unreachable, `/readyz` not ready, the cluster lock not taken) | the smoke recipe contract (`packages/acceptance/README.md`) and decision 16 |
| D10 | `just load-test *args` runs `scripts/load-test.sh`, which takes `/tmp/dsy-cluster.lock` unless `DSY_CLUSTER_LOCK_HELD` is set, with a blocking `flock` that gives up after 900 s with exit 4 as `scripts/smoke.sh` does, for the commands that start work (`run`, `aggregate` and `calibrate --api`), and takes no lock for `validate`, `plan`, `status`, `summary`, `reconcile` and `control`; the `dsy-load` binary never locks, so a test at T0 needs no variable | the cluster is single-owner (`method.md:94`), and this decision departs from that line's words that every recipe touching the cluster takes the lock: a read must work while a soak holds the lock, and `control` is the operator's kill switch for a live run, which would otherwise wait 900 s on the lock of the very run it must stop and exit 4, so only the commands that start work take it; the same line's refusal to drive a cluster the recipe did not start is met by the lock and the `/readyz` check, and the tool makes no check of who started the cluster, because it is a client of the API and drives whichever API answers |
| D11 | The classes of `reconcile` are the table of section 2, defined only on what the API and the ledger show, each ledger entry counted in one of them at most, in the order stated in section 2, and any of `stuck`, `lost`, `duplicated`, `unexpected` or `unknown` makes `reconcile` exit 1 | the ledger is the witness, and a class that nothing observable decides would be a guess |

## 1. Goal and non-goals

Goal: a command line load tool that drives the platform the way a user does.
It submits batches of up to 100,000 jobs per call through the dispatch API with controlled mix, rate, tenants, priorities and duplicates, issues control commands, and keeps an independent record of what it sent.
It is a client of the dispatch API and never a direct broker publisher.

Delivered here: scenario files with a validator, a shape library (workload shapes), seeded arrival processes, a submit client, a duplicate mode, control commands including scheduled ones, a local ledger with `status`, `summary` and `reconcile`, scenario matrices, the six presets of lane P, `just load-test`, and a measurement of the client's own ceiling.

Non-goals, each with its owner:

- The dispatch and control API, admission, the validator, the job row and the broker: closed epics #24, #8, #5, #3 and #7.
- Workload definitions and nominal durations: #11, consumed from its calibration catalogue.
- Failure injection and raw publishing of poison messages: #15.
- Pass and fail criteria of a soak, the characterization sweeps, the soak scenario files and the baseline report (Q3): #16.
- Reading every result at scale (Q1): the tool verifies result content on a small sample only, and at scale it reads pass and fail rates and the dashboards.
- Extra tenants and priority classes beyond the `soak` profile additions of L0.4 (Q4): a later contract change, filed by the epic that needs them.
- Pause and resume with a patched template: the control request carries a `template` field, and the tool sends none in this pass; #18 owns patched resume.
- A web UI, a general load-testing framework, and direct access to Postgres, RabbitMQ or Temporal: the epic's own non-goals.
- Changing the API: a gap found here becomes a `revisit` child issue of #24 (section 1.2).

### 1.1 Where the epic body is overtaken

| Epic body says | Built or pinned | This spec |
| --- | --- | --- |
| "a submission key per job derived from (scenario, run id, job index)" | the key is `<batch key>/<index>` and the batch key is required and the caller's | the key is derived from the batch key (D5), which carries scenario, run id, point and batch ordinal |
| "The CLI sends an optional `traceparent` header" | the API ignores an inbound `traceparent` and returns a `trace_id` per entry (settled 8) | no header is sent, and the ledger records each returned `trace_id` |
| "a compile cache mix (every job carries one shared bundle, or each job its own)" | a batch has one template, so one source bundle (settled 2) | the mix is V variants over V calls (D7) |
| "Is a job class set by the submitter or derived from the plan?" | the submitter sets it, defaulting to `short`; `class_hint` derives a suggestion (settled 4) | a scenario lists shapes, each tenant names one, and `validate` rejects a tenant whose declared class is `short` while the `class_hint` of its shape is `long` |
| "Who supplies the admission depth read for hold-depth: the API or Prometheus?" | the API has the `depth` route (settled 5) | the API, with no dependency on the observability stack (D8) |
| "a read of admission depth, and an upload of source bundles by hash" as asks of #24 | both are routes of contract version 3 | consumed as built |
| "Batch response, limits and bundle upload are specified in #24: adopt them or raise a change there" | pinned at `contracts/api` version 3 | adopted, section 2 |
| "Contract test against a stub of the dispatch API" | the real API exists, with a service that runs in a test process (`packages/dispatchapi/tests/service/conftest.py`) | a fake validated against the contract schemas, and a conformance test that also runs against the deployed API (section 5) |
| "`reconcile` ... classifies each ledger entry as `completed`, `failed_expected`, `paused_expected`, `in_progress`, `lost` or `duplicated`" | an expected cancel or terminate and an unexpected terminal status are real outcomes of a run | classes are added: `stopped_expected`, `rejected_expected`, `unexpected` and `stuck` for outcomes of a run, and `unknown` for a crashed run; D11 |
| "the system cannot prove its own losses" and a `lost` entry is "nothing found after a grace period" | a job the API accepted always has a row | `lost` is an entry the ledger holds as accepted or duplicate whose job read answers `JOB_NOT_FOUND`, or whose batch counts fall short of the ledger, after the grace period |

### 1.2 Gaps the tool may find in the API

Each is a candidate `revisit` child issue of #24, filed only when a measurement shows the need.

- The job page of a batch carries no result references, so an aggregate-only job over a batch of N jobs needs N reads of `GET .../jobs/{job_id}`; at 16 requests in flight per process this is the limit of the 100,000-result case, and lane R measures it before anyone asks for a change.
- The job page has no `published` flag, so the tool cannot tell an accepted job that waits for the reconciler from one that waits for admission without a per-job read or the Prometheus gauge `dsy_dispatch_unpublished_jobs` (Q2).

## 2. Interfaces

### Consumes (each pinned to a version)

| From | What | Pinned at | Stub used until it exists |
| --- | --- | --- | --- |
| #24 `contracts/api` | routes, bodies, reason codes, control table, fingerprint, limits | version 3 | none, exists; the fake of lane L0 until the conformance test runs |
| #24 `packages/dispatchapi` | `dsy_dispatchapi.models` for the line and body models | on `main` | none, exists |
| #7 `contracts/tenancy` | tenants, priority classes, job classes and caps of each profile | version 4, and version 5 once PR 1 of L0.4 merges | none, exists; a scenario of the extra tenants waits for L0.4 and is validated under profile `soak` |
| #5 `contracts/job` | the job document, `parameters` and placeholders `{"param": "<name>"}`, the limits profiles | version 4 | none, exists |
| #5 `dsy_jobcheck.validate`, `dsy_plan.stats.class_hint` | fail-fast validation of a template and the class hint | on `main` | none, exists |
| #4 `dsy_keys` | `job_id`, `batch_id` | on `main` | none, exists |
| #4 `contracts/status` | the status vocabulary and its terminal set (`succeeded`, `partial`, `failed`, `cancelled`, `terminated`) | version 4 | none, exists |
| #11 `contracts/workload` | result and summary formats, level 0 vectors | version 3 | none, exists |
| #11 `dsy_kernel.expected`, `dsy_kernel.summary`, `dsy_runtime` catalogue | expected digests, expected summaries, nominal durations | on `main` | none, exists |
| #11 `dsy_workloads.bundle` | source bundles by variant | on `main` | none, exists |
| #12 `dsy_artifactclient.aggregate` | `build_index`, `put_index` | artifact contract version 6 | none, exists |
| #13 `contracts/instrumentation` | metric names for the optional reads: `dsy_dispatch_unpublished_jobs`, `dsy_admission_live_jobs`, `dsy_admission_open_jobs`, `dsy_dispatch_jobs_total` | version 9 | none, exists; the observers are optional (Q2) |
| #13 Grafana and Prometheus | `POST /api/annotations` on `127.0.0.1:13000`, the Prometheus HTTP API through a loopback forward | observability stack, behind `DSY_OBS=on` | the observer is skipped with a warning when its stack is missing or unreachable, and the run proceeds (Q2) |
| #17 `just/acceptance.just`, `scripts/load-test.sh` | the recipe name and its stub, replaced by lane L0 | on `main` | none, exists |
| #2 `deploy/host/ports.yaml` | the two NodePorts of the API | on `main` | none, exists |

### Produces (each pinned precisely)

| To | What | Where it lives (path) | Shape (schema file, signature, exit codes, key names) | Version |
| --- | --- | --- | --- | --- |
| #16, #15, #17 | the scenario schema | `contracts/load/scenario.schema.json`, vectors under `contracts/load/vectors/scenario/{valid,invalid}/` | YAML or JSON with top-level keys `schema` (`urn:dsy:schema:load:1.0`), `name`, `seed`, `platform` (the tenancy and limits profile names, default `ci`), `tenants` (a list, each with its name, weight, priority class, job class and the name of one of the scenario's `shapes`), `shapes` (a list of named workload shapes of S.2, at least one), `arrival` (`kind` one of `burst`, `steady`, `ramp` and `hold-depth`, the rate keys of that kind, for `hold-depth` the keys K, `headroom`, `poll_s` and `max_call` of D8, and for every kind `calls_in_flight`; L0.2 pins the key names in `models`), `jobs`, `duplicates`, `controls`, `points`, `expect`, `verify` (Q1), `observers` (Q2) [proposal], generated from `dsy_loadgen.models` by `python -m dsy_loadgen.gen`, checked by `contracts/load/check.sh <file> [--as NAME]` (exit 0, 1 with `reason: <code>: <path>: <detail>`, 2 usage) | 1 |
| #16, #15, R.1 | the ledger line format and the output schemas `summary.schema.json`, `reconcile.schema.json` and `calibrate.schema.json` beside it | `contracts/load/ledger.schema.json`, vectors under `contracts/load/vectors/ledger/` | one JSON object per line, `kind` one of `run`, `request`, `call`, `entry`, `control`, `observation`, `note`, each with `ts` (RFC 3339 UTC) and `run_id`; fields in section 3, lane L0 | 1 |
| #16, #15, #17 | the commands | `packages/loadgen/src/dsy_loadgen/cli.py`, console script `dsy-load` | `validate`, `plan`, `run`, `control`, `status`, `summary`, `reconcile`, `aggregate`, `calibrate`; exit codes D9 | 1 |
| #16, #15, #17 | the recipe | `just load-test *args` over `scripts/load-test.sh` | exit codes D9; `run`, `control`, `status`, `reconcile`, `aggregate` and `calibrate --api` refuse (4) when the API's `/readyz` is not 200, and `validate`, `plan` and `summary` never touch the network | 1 |
| #16 | `reconcile` output | stdout and `<run dir>/reconcile.json` | counts per class `completed`, `failed_expected`, `stopped_expected`, `paused_expected`, `rejected_expected`, `in_progress`, `stuck`, `unexpected`, `lost`, `duplicated`, `unknown`, the oldest `in_progress` and `stuck` age in seconds, and the list of non-clean keys; exit 0 only when `stuck`, `lost`, `duplicated`, `unexpected` and `unknown` are all 0 | 1 |
| #16 | the client ceiling | `dsy-load calibrate` stdout and `<run dir>/calibrate.json` | the highest sustained entries per second and calls per second of the client against the null server and against the API, with the host's CPU and the sample count | 1 |
| #7, #8, #24, #16 | the extra tenants and priority classes of the `soak` profile (Q4) | `contracts/tenancy/tenancy.yaml`, `contracts/tenancy/VERSION`, the vectors, and the broker topology that follows from them | the `soak` profile gets its own figures (proposed in L0.4) and the tenants `steady`, `flood` and `long` beside `acme` and `e2e`, five in all, and priority classes `urgent`, `standard` and `bulk`, in that order of service [proposal, the captain confirms the names and the figures in the read of PR 1 of L0.4]; `ci` and `dev` are unchanged | 5 |
| #16 | the presets | `packages/loadgen/src/dsy_loadgen/presets/*.yaml`, package data | `smoke`, `short`, `long`, `mixed`, `max-load`, `burst-2k`; `characterize-*` and `soak-*` belong to #16 (Q3) | 1 |
| #13, #16 | the run annotation | Grafana annotations tagged `load` and the scenario name, with `run_id`, `point` and the action in the text | `POST /api/annotations`, written at run start, run end, each matrix point and each control action | 1 |

D11 (a default of 0.2 that its classes table needs the interfaces to state) is the reconcile classes, each defined on the API's observable state.
A ledger entry counts in exactly one class, the first that matches in this order: `duplicated`, `lost`, `unknown`, `unexpected`, `rejected_expected`, `stopped_expected`, `failed_expected`, `paused_expected`, `completed`, `stuck`, `in_progress`.
So an entry, or a planned index with no entry, is in one class and never two, and a dead-lettered job, which stays at `accepted`, is `unexpected` and never `stuck`.
A shortfall of the batch counts adds its size to `lost`, and a surplus adds its size to `duplicated`; those two sizes belong to no entry.
The grace period of `in_progress` and `stuck` counts from the last status change the tool observed for the job (R.2), and never from the request.

| Class | Definition |
| --- | --- |
| `completed` | status `succeeded`, and, when verified (Q1), its summary equals the expected one |
| `failed_expected` | status `failed` or `partial` for an entry of a call whose shape is fault-injected (`bundle.fault` of the shape, a fraction of the calls of a logical batch use a bundle whose entry has no `Run` class, which `compile_failed` ends), because a call has one template and so one source, or whose shape has `failing_chains` above 0 (S.2), whose jobs end `partial` |
| `stopped_expected` | status `cancelled` or `terminated` after the ledger holds a `control` line of that action for the job |
| `paused_expected` | status `paused` after the ledger holds a `pause` line and no later `resume` line |
| `in_progress` | status `accepted`, `admitted`, `running` or `resume-pending` and the grace period has not run out since the job's last observed status change |
| `stuck` | the same statuses after the grace period has run out since the job's last observed status change, with the age of the oldest in `reconcile.json` |
| `rejected_expected` | an entry answered `rejected` with the reason the scenario's `duplicates.conflict` or `expect.reject` names |
| `unexpected` | a terminal status the scenario did not expect and no `control` line of the ledger explains, a pause the ledger did not issue, a `dead_letter` on the job, or an entry answered `rejected` for any other reason (`INVALID_PARAMS`, `UNKNOWN_PRIORITY_CLASS`, `KEY_CONFLICT` and the rest, which leave no job row) |
| `lost` | the ledger holds `accepted` or `duplicate` and the job read answers `JOB_NOT_FOUND`, or the batch counts total fewer jobs than the number of distinct keys the ledger holds as `accepted` or `duplicate`, after the grace period, counted from the first poll that saw the `JOB_NOT_FOUND` answer or the shortfall |
| `duplicated` | the ledger holds two job ids for one key, an answered `job_id` differs from `dsy_keys.job_id(tenant, key)` computed locally, or the batch total exceeds the distinct keys the ledger sent (a foreign writer into the same batch key), or a job read, made for the sampled jobs of `--verify`, holds two result references for one task (double execution; `results[]` is every `result.ready` event, `packages/dispatchapi/src/dsy_dispatchapi/reads.py:98`).
The first two triggers cannot happen by construction, because the job id is a pure function of tenant and key, and they catch a bug of the tool |
| `unknown` | an index of a `request` line (planned by its first and last index) that has no `entry` line, whether its call was refused (the `call` line says so, and a refused call is resent, not left unknown), killed or cut, which is a crash between send and the end of the answer, whether none or part of the call was answered; `run --resume` resends the whole call (every answered entry returns `duplicate`, so it is safe) and `reconcile --recover` resolves each index by reading the batch's job pages; a call whose `call` line records a refusal is `unknown` only until it is resent |

## 3. Lanes

| Lane | Worker count | Owns (path globs, exclusive) | Issues | Needs |
| --- | --- | --- | --- | --- |
| L0 | 1 | `packages/loadgen/pyproject.toml`, `packages/loadgen/src/dsy_loadgen/{__init__,__main__,cli,models,ledger,ports,http,gen,contract}.py`, the stubs of `packages/loadgen/src/dsy_loadgen/commands/*.py`, which pass to the lane each stub names on that lane's first edit, `packages/loadgen/src/dsy_loadgen/testing/**`, `packages/loadgen/tests/{test_models,test_ledger,test_contract,test_fake_api,test_wheel,test_cli_stubs,test_conformance}.py`, `contracts/load/**`, `scripts/load-test.sh`, the `load-test` recipe of `just/acceptance.just`, the contract row of `docs/contracts.md`, `docs/architecture/15-contracts.drawio` and its svg, and for L0.4 only, in PR 1 `contracts/tenancy/{tenancy.yaml,VERSION,README.md}` and `contracts/tenancy/vectors/**`, and the assertion of `packages/broker/tests/test_tenancy.py` named in L0.4, and in PR 2 the broker files that render or count the intake queues (`packages/broker/src/dsy_broker/topology.py` and `packages/broker/tests/topology/`), which belong to #7 otherwise | L0.1, L0.2, L0.3, L0.4 | nothing |
| S | 1 | `packages/loadgen/src/dsy_loadgen/{scenario,shapes,matrix,validate}.py`, `packages/loadgen/src/dsy_loadgen/commands/validate.py`, `packages/loadgen/tests/scenario/**` | S.1, S.2, S.3 | L0 |
| C | 1 | `packages/loadgen/src/dsy_loadgen/{client,arrival,runner,duplicate,calibrate}.py`, `packages/loadgen/src/dsy_loadgen/commands/{run,plan,calibrate}.py`, `packages/loadgen/tests/client/**` | C.1, C.2, C.3, C.4 | L0, S.1 for the models of a scenario |
| K | 1 | `packages/loadgen/src/dsy_loadgen/{control,observe}.py`, `packages/loadgen/src/dsy_loadgen/commands/control.py`, `packages/loadgen/tests/control/**` | K.1, K.2 | L0, S.1 |
| R | 1 | `packages/loadgen/src/dsy_loadgen/{status,summary,reconcile,verify,aggregate_only}.py`, `packages/loadgen/src/dsy_loadgen/commands/{status,summary,reconcile,aggregate}.py`, `packages/loadgen/tests/report/**` | R.1, R.2, R.3 | L0, and C.2 for R.3 |
| P | 1 | `packages/loadgen/src/dsy_loadgen/presets/{smoke,short,long,mixed,max-load,burst-2k}.yaml`, `docs/runbooks/load-test.md`, the load rows of `docs/dev-setup.md`, `docs/runbooks/validation-matrix.md` and `docs/acceptance-ladder.md`, `packages/loadgen/tests/presets/**`, `packages/loadgen/tests/e2e/**` (including the scenario files of the exit test under `tests/e2e/scenarios/`) | P.1, P.2 | S, C, K, R |

Shared-file rules:

- `just/acceptance.just` belongs to #17, and L0.1 edits only the `load-test` recipe lines; `characterize` stays #16's.
  The recipe stays in that module and gets no `just/load.just` of its own, because the `load-test` stub already lives there and a new module needs an `import` line in the root `justfile`, a shared file; `method.md:82` otherwise has a domain edit its own module.
- `docs/acceptance-ladder.md`, `docs/dev-setup.md` and `docs/runbooks/validation-matrix.md` belong to #17, #1 and #17, and lane P edits only the lines that name `just load-test` (`docs/acceptance-ladder.md:21`, `docs/dev-setup.md:71-80`, `docs/runbooks/validation-matrix.md:42`).
- `uv.lock` is rerun with `uv lock` after a rebase and never resolved by hand (`method.md:85`), and L0.1 adds `dsy-loadgen` to the workspace.
- `scripts/ci-shards.sh` lists a package under exactly one shard and the last shard catches every package no line names, so L0.1 leaves `loadgen` to that last shard and changes the file only if `scripts/ci-shards.test.sh` demands it.
- The command table in `cli.py` imports one module per command from `commands/`, and L0.1 writes every one as a stub that exits 3 with `not implemented: owned by lane <x>`, so no lane edits `cli.py` after L0.
- `contracts/load/**` changes after the pin only by a `contract-change` PR with a consumer list and a version bump.
- `contracts/tenancy/**` belongs to #7, and PR 1 of L0.4 edits only the `soak` profile, its README line, its vectors and `VERSION`, as a `contract-change` PR that waits for the captain's read; it also edits the one assertion of `packages/broker/tests/test_tenancy.py` named in L0.4, the single departure from `method.md:61`, which the PR names.
  PR 2 of L0.4 edits no file under `contracts/`; a change to the broker `memory` figure it may call for is a separate `contract-change` PR on `contracts/broker` (owner #7) that PR 2 waits for.

## 4. Issues

One block per issue, in the [lane issue template](../../../.github/ISSUE_TEMPLATE/lane-issue.md).
Replaced by `#NNN` links after filing.
Done means, for every issue: `nix develop -c just pre-pr` green on the branch (or `just ci --checks` and the named shards when it asks for the full run), the output of the named tests pasted in the PR, the CI `check` job green, and nothing outside Owns and the shared files changed.

### L0.1 Package skeleton, command table and recipe

- Scope: create `packages/loadgen` with `pyproject.toml`, the console script `dsy-load`, `cli.py` with all nine subcommands as stubs, `commands/*.py` stubs (each with `STUB = True`, `add_arguments(parser)` and `run(args)`, so a lane declares its own flags and never edits `cli.py`), `http.py` (the chunked NDJSON stream and the JSON request of D2, which every lane uses), the `just load-test *args` recipe and `scripts/load-test.sh` (lock rule D10, `/readyz` check, exit codes D9).
- `ports.py` holds the protocols the lanes meet at: `Observer` with `before_run`, `after_run` and `on_control` (implemented by K.2, called by the runner of C.2), and `Clock`.
- Consumes: `deploy/host/ports.yaml` for the default endpoints.
- Produces: the package and the recipe.
- Owns: the L0 row of section 3 (the package files, `scripts/load-test.sh` and the `load-test` recipe).
- Needs: none.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen dsy-load run x` exits 3 and prints `not implemented: owned by lane C` on stderr; the same for each command module whose `STUB` is True and its lane letter, and the test skips a module whose `STUB` is False, so a lane flips only its own module (`tests/test_cli_stubs.py`).
  - [ ] `nix develop -c just load-test validate` exits 3 with the lane letter and not the old `owned by #14` text, and `scripts/load-test.sh` no longer matches `not implemented: owned by #14`.
  - [ ] with no cluster, `nix develop -c just load-test run smoke` exits 4 and the first stderr line names the unreachable endpoint (`127.0.0.1:18081`), with no traceback.
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/loadgen/tests/test_wheel.py` builds the wheel, installs it into a clean environment with only its declared dependencies and imports every module.
  - [ ] `nix develop -c scripts/ci-shards.test.sh` passes.

### L0.2 Contract `contracts/load` v1 and the ledger library

- Scope: `dsy_loadgen.models` (the scenario models, with the `arrival` keys of section 2, and the ledger line models), `python -m dsy_loadgen.gen` writing `contracts/load/*.schema.json`, `contracts/load/{README.md,VERSION,check.sh}`, the `summary`, `reconcile` and `calibrate` output schemas, vectors, the loader test, `dsy_loadgen.ledger` (the append-only writer with the D6 flush rule, a reader that tolerates one truncated last line, and an iterator by batch), the run directory with its `scenario.json` copy of D6, and the row in `docs/contracts.md` and the diagram `15-contracts.drawio`.
- Ledger lines (proposal): `run` (scenario name and hash, the template sha256 of each call, point, seed, git sha, API contract version, endpoint, started), `request` (`call_id`, the `group` and `call_index` of its logical batch, batch key, tenant, point, entry count, first and last index, `job_base` (the job number of index 0), template sha256, source sha256 list, priority class, job class, `planned_at` and `sent_at` offsets, the call's `batch_id` once known), `call` (`call_id`, the end of a call: `answered`, `refused` with the HTTP status and reason code, or `ended` with the `error-line` code), `entry` (`call_id`, batch key, index, key, `job_id`, outcome, reason, status, `trace_id`), `control` (action, target as batch key or job id, the sampled job ids written in full or, above 1,000, as a file `controls/<n>.ids` of the run directory with its sha256, outcome counts, time), `observation` (a named read with its value: depth, unpublished, caps, batch counts per status, and `job`, the status of one job with its `created_at` and `terminal_at`, written when the status read differs from the job's last `job` line), `note` (free text, such as a disruption of #15).
- Consumes: `contracts/api` v3 entry and summary shapes.
- Produces: `contracts/load` v1.
- Owns: the L0 row of section 3 (`contracts/load/**`, `models`, `ledger`, `gen`, the contract rows).
- Needs: L0.1.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c python -m dsy_loadgen.gen --check` exits 0, and exits 1 naming the file when a model changes without a regenerated schema.
  - [ ] `nix develop -c contracts/load/check.sh contracts/load/vectors/scenario/valid/<each>.yaml` exits 0 for every valid vector and 1 with a `reason:` line for every invalid vector (`packages/loadgen/tests/test_contract.py`).
  - [ ] `scripts/check-contracts-map.sh` passes with the new row, and `scripts/export-diagrams.sh --check` is clean.
  - [ ] a ledger written with a `kill -9` mid-line reads back every complete line and reports the truncated one without raising (`tests/test_ledger.py`).
  - [ ] a `request` line is on disk before the first byte of its call is sent, proven with a writer that records the order of its flush and of a fake socket write.

### L0.3 The fake dispatch API and its conformance test

- Scope: `dsy_loadgen.testing.FakeApi`, an in-process HTTP server on the loopback that answers every route of `contracts/api/routes.yaml` from the models, with a scripted failure per route, a configurable per-chunk delay and call latency, scripted depth series, per-job statuses and result references, a counter of calls per route, an object store answering reads for `--verify`, and a null mode that answers each entry `accepted` with no storage (for `calibrate`); and one conformance module that runs the same assertions against the fake and, when `DSY_LOAD_API` names a dispatch and control endpoint, against the deployed API.
- Consumes: `contracts/api` v3 vectors.
- Produces: the stub every lane tests against.
- Owns: the L0 row of section 3 (`dsy_loadgen.testing.**` and its tests).
- Needs: L0.2.
- Tier: T2.
- Acceptance criteria:
  - [ ] every answer line the fake writes validates against the schema of its model (`tests/test_fake_api.py`, which loads `contracts/api/schemas`).
  - [ ] the fake refuses a request line over 2,048 bytes with `ENTRY_TOO_LARGE`, a repeated index with `DUPLICATE_INDEX`, a resent key with `duplicate`, and a resent key with other parameters with `KEY_CONFLICT`, as `contracts/api/README.md` says.
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/loadgen/tests/test_conformance.py` passes against the fake, and with `DSY_LOAD_API=127.0.0.1:18081,127.0.0.1:18080` on a deployed `ci` cluster passes against the real API; it skips when the variable is unset.
  - [ ] the null mode sustains more than 5,000 entries per second on the author's host (estimate) with a body of 100,000 entries, recorded in the PR.

### L0.4 Extra tenants and priority classes in the `soak` profile (two PRs, the first is a contract change that needs the captain's read before merge)

- Scope: two PRs of one issue.
  PR 1 is a `contract-change` PR that touches `contracts/` and the one assertion of `packages/broker/tests/test_tenancy.py` that `soak` equals `ci` (`test_load_gives_dev_and_soak_the_ci_figures`), which its figures make false and which `main` cannot carry red (`method.md:90`): give the `soak` profile of `contracts/tenancy/tenancy.yaml` its own figures (it now shares the `ci` anchor), proposed below, add the tenants `steady`, `flood` and `long` to `acme` and `e2e` (five in all) and the priority classes `urgent`, `standard` and `bulk` [proposal], bump `contracts/tenancy/VERSION` from 4 to 5, add the vectors, and update the README table.
  PR 2 is an ordinary PR of lane L0 that opens after PR 1 has merged: it moves the broker topology that follows (the intake queues of the `soak` profile become one per tenant and priority class, 15 queues for five tenants and three classes, and the broker files and tests that render or count them change with it) and checks the broker memory for those 15 queues.
  Lane L0 owns those broker files for PR 2 only, and #7 owns them otherwise.
  The `ci` and `dev` profiles are unchanged, so nothing in the smoke gate or the `ci` cluster moves, except through the one broker `memory` value that the memory criterion of PR 2 may change for every profile.
- Proposed `soak` figures for the captain's read of PR 1, all marked `estimate: true` in the file [proposal, estimate]: reserve interval, open cap, global cap and the class caps `short` and `long` stay at the `ci` values, because the cluster is the same fixed size and #16 sizes them by measurement; the quotas are `acme` and `e2e` as in `ci`, `flood` equal to the global cap so that only the global cap limits it, `steady` at 40 percent of the global cap so that it keeps room beside a flood, and `long` equal to the `long` class cap.
- Revert: the `contracts/broker` memory PR, if one was needed, is reverted first, PR 2 second and PR 1 third, the revert of PR 1 as a `contract-change` PR that restores the files of version 4; PR 1 and PR 2 do not touch `ci` or `dev`, so reverting them leaves the smoke gate and the `ci` cluster unchanged, and the memory PR is the one that changed the broker of every profile.
- PR 1 is labelled `contract-change`, lists the consumer issues (#7, #8, #24, #16 and this epic), and says in its title and the first line of its body that it needs the captain's read before merge.
  A worker raises it and never merges it, and the lanes S, C, K, R and P do not wait for it, because no preset of this epic uses the `soak` tenants.
- Consumes: `contracts/tenancy` v4, `contracts/broker` topology.
- Produces: `contracts/tenancy` v5, read by #16.
- Owns: PR 1 the tenancy files of the L0 row of section 3, PR 2 the broker files that row names for it.
- Needs: L0.3 for the order of the lane; PR 2 needs PR 1 merged.
- Tier: PR 1 T0, PR 2 T1.
- Acceptance criteria:
  - [ ] PR 1: `nix develop -c contracts/tenancy/check.sh contracts/tenancy/tenancy.yaml` exits 0, and `dsy_broker.tenancy.load("soak")` returns the five tenants and three classes in the order of service, and `load("ci")` and `load("dev")` return what they returned before.
  - [ ] PR 1: `dsy-load validate` of a scenario that names tenant `flood` and class `bulk` exits 0 under profile `soak` and exits 1 with `unknown-tenant` under profile `ci` (a vector of S.1 once S.1 has merged).
  - [ ] PR 2: the broker's topology tests and its render check pass for profile `soak` with 15 intake queues, and for `ci` with the same queues as before (`packages/broker/tests/topology/`).
  - [ ] PR 2: a broker rendered for `soak` that recovers 15 intake queues at `max_length` 1,000 and a full `intake.dlq` after a restart is run once (T1, the method of the `memory` row of `contracts/broker/README.md`), and its peak memory and whether the memory alarm fired are pasted in the PR.
    That README's figure of about 160 MiB for four intake queues and the dead-letter queue scales linearly to about 510 MiB for 15, far above the 192 MiB `high_watermark_mib` [estimate until measured].
    The peak must stay under `high_watermark_mib`; because `memory` is one value for every profile, a rise is a separate `contract-change` PR on `contracts/broker` that names this epic and that PR 2 waits for, and the captain's read of the result is recorded in PR 2 before it merges.
  - [ ] `nix develop -c just pre-pr` is green on each PR, the consumer list is in PR 1, and the captain's read is recorded in PR 1 before the merge.

### S.1 Scenario loader and `validate`

- Scope: load YAML or JSON into the L0 models, `dsy-load validate <file>` with one `reason: <code>: <path>: <detail>` line per issue, checks that need the platform's own libraries: the template through `dsy_jobcheck.validate` under the named limits profile, the tenant and classes against the tenancy profile (Q4), the declared class of each tenant against the `class_hint` of the shape it names, a `verify` above 0 against a shape with no aggregate, the job numbers of the selectors of `controls` for overlap, the entry size against the 2,048-byte limit for the largest parameters object, and a scheduled `pause` against a shape whose simulate task sets `checkpoint`.
- Owns: the S row of section 3.
- Needs: L0.3.
- Tier: T0.
- Acceptance criteria:
  - [ ] `dsy-load validate` exits 0 for every valid scenario vector and 1 for every invalid one, naming the code listed beside each invalid vector.
  - [ ] a scenario with tenant `nobody` exits 1 with `unknown-tenant`, and with class `gold` exits 1 with `unknown-priority-class`, both against profile `ci`.
  - [ ] a tenant that names a shape whose critical path bound exceeds 3,600 s and declares class `short` exits 1 with `class-below-hint`.
  - [ ] a tenant that names a shape the scenario does not list exits 1 with `unknown-shape`, and a scenario of two shapes and two tenants, one `short` and one `long`, exits 0.
  - [ ] a scenario with `verify: 1.0` and a shape whose `aggregate` is none exits 1 with `verify-without-aggregate`, and the same scenario with `digest_list` exits 0.
  - [ ] two selectors of `controls` that share a job number exit 1 with `overlapping-selectors`.
  - [ ] a template that `dsy_jobcheck.validate` rejects reports each of its issue codes, not a summary.
  - [ ] a `burst` of more than 100,000 jobs passes `validate` with a warning line `split-into-calls`, and `validate` makes no network call (a test that blocks sockets).
  - [ ] a scenario of 2,001 jobs with `verify: 0.01` exits 1 with `verify-above-scale`, the same scenario with `verify: 0` exits 0, and a scenario of 2,000 jobs with `verify: 1.0` exits 0 (Q1).

### S.2 Shape library

- Scope: a scenario's `shapes`, each a named set of parameters that builds a template: `chains` per job, `level` (0 `echo`, or 1 `cpu_burn`, `mem_hold`, `io_churn`), `aggregate` (none, `digest_list`, `summary_stats`, or an aggregate-only job), `failing_chains` (the number of chains per job whose compile `entry` has no `Run` class, as `failing_second_chain` of `dsy_acceptance.fixtures.jobs` does, with the aggregate's `allow_partial` set, so the job ends `partial` and the aggregate covers the chains that succeeded; it needs an aggregate other than none), `nominal_duration_s` converted to `units` through the calibration catalogue and the pod's CPU, `checkpoint`, the source bundle (a name, a variant count V per D7, built with `dsy_workloads.bundle`), the seed rule D4, and per-job `parameters` through declared placeholders.
- Consumes: `dsy_runtime` catalogue, `dsy_workloads.bundle`, `dsy_acceptance.fixtures.jobs` as a model of a two-chain template (not imported).
- Owns: the S row of section 3.
- Needs: S.1.
- Tier: T0.
- Acceptance criteria:
  - [ ] for each of level 0, level 1, one chain, four chains, with and without aggregate, the built template passes `dsy_jobcheck.validate` under profile `ci` (`tests/scenario/test_shapes.py`).
  - [ ] `nominal_duration_s: 60` at the 250m simulate slot yields `units` within 1 percent of `60 * 677.9 * 0.25`, and the test reads the catalogue and does not copy the rate.
  - [ ] V variants produce V distinct source sha256 values and V compile cache keys, and `V = 1` produces one.
  - [ ] the per-job expected digest of a shape equals `expected_digest(workload, seed, args)` for the seed the entry carries.
  - [ ] a shape of four chains with `failing_chains: 1` passes `dsy_jobcheck.validate`, and its expected summary equals `expected_summary` over the three chains that succeed with the failed chain listed in `missing`.
  - [ ] a template of the library is at most the 1 MiB `max_document_bytes` of profile `ci`, and `validate` says so when a scenario would exceed it.

### S.3 Scenario matrices

- Scope: `points`, a list of named parameter points (arrival rate, jobs per batch, workload size, cache mix V and `verify`), each run in turn with the same seed list, labelled with its name in the ledger and in the annotations.
- Owns: the S row of section 3.
- Needs: S.2.
- Tier: T0.
- Acceptance criteria:
  - [ ] `dsy_loadgen.matrix.points(scenario)` returns one named point per entry of `points`, and two points built from the same scenario share the seed list digest (`tests/scenario/test_matrix.py`); `dsy-load plan` prints one line per point once C.1 has merged.
  - [ ] two points never produce the same batch key (D5), and a resumed run skips the points whose calls all have an `entry` line for every index.
  - [ ] a point that changes the template (workload size) and one that does not (arrival rate) are told apart in the ledger by the template sha256.

### C.1 Arrival processes and `plan`

- Scope: `burst` (one call of N, or the logical batch split by D7), `steady` (a seeded Poisson process of a given rate, or a fixed interval), `ramp` (the rate rises linearly between two rates over a duration), `hold-depth` (D8, which also counts the entries of its own calls that are still being answered, refuses to start (exit 4) when the tenant's depth at the start is above 0 unless `--allow-backlog`, and records the starting depth) with `read_depth(http, tenant, classes) -> int` in `arrival.py`, which sums the cells of the scenario's classes of the `depth` route, and `dsy-load plan`, which prints the schedule and its hash without a network call (for `hold-depth`, the hash covers the policy K, headroom, `poll_s` and `max_call`, because call sizes depend on live depth, and a resumed run reuses the first and last index and the size recorded in each `request` line and never plans a call again).
- Owns: the C row of section 3.
- Needs: L0.3 and S.1.
- Tier: T0.
- Acceptance criteria:
  - [ ] `dsy-load plan x.yaml | sha256sum` for an open-loop scenario (`steady`, `ramp`, `burst`) is identical across two runs and across two hosts for a `steady` and a `ramp` scenario (the replay test, `tests/client/test_arrival_replay.py`).
  - [ ] the planned inter-arrival times of a `steady` schedule of 5 calls per second over 10,000 calls have a mean within 2 percent of the ideal; offsets are integer microseconds from a seeded integer generator, so the hash is the same on every platform.
  - [ ] against a fake with 100 ms of call latency, a `steady` run at the API's limit of 2 calls in flight delays a call that would be a third (it is never dropped), and the lag `sent_at - planned_at` of every call is in the ledger and printed by `summary`.
  - [ ] against a fake that models the commit of a call in chunks, `hold-depth` does not launch a second call while the first is still answering more than `headroom` beyond K.
  - [ ] `hold-depth` against the fake with scripted depths keeps the polled depth at or above K on all but at most 2 consecutive polls, never above K plus `headroom` plus one call, over 200 polls, and never submits above `max_call`.
  - [ ] `read_depth` against the fake returns the sum over the scenario's classes and tolerates an empty `depth` object as 0.
  - [ ] a `burst` of N above 100,000 is split into calls of at most 100,000 by the planner, and `plan` prints each call's size.

### C.2 Submit client

- Scope: write the `run` line and the run directory's `scenario.json` copy (D6) before the first request, record `job_base` in each `request` line, upload each distinct source bundle and index by hash before a batch refers to it (`PUT .../objects/{kind}/{sha256}`, created or already present), send a batch as one NDJSON call while a thread reads the answer lines (D2), write the `request` line before the first byte and each `entry` line as its answer arrives, keep at most `calls_in_flight` calls open per tenant (`arrival.calls_in_flight`, default 1, at most 2, the API's limit), honour `TOO_MANY_CALLS` and `IDLE_TIMEOUT` with a bounded back-off, call the `Observer` hooks, and resume a run (`run --resume <run id>`): calls whose `request` has an `entry` line for every index are skipped, a call with any unanswered index is resent whole with the first index, last index and size of its recorded `request` line, `run --resume` refuses (exit 2) when the scenario hash or a template sha256 differs from the `run` line (a changed file or catalogue gives another manifest hash and `KEY_CONFLICT` on every entry), and a scheduled control action whose `control` line exists is not fired again.
- Owns: the C row of section 3.
- Needs: C.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] against the fake, a 100,000-entry call writes 100,000 `entry` lines whose job ids equal `dsy_keys.job_id(tenant, "<batch key>/<index>")` (`tests/client/test_submit.py`).
  - [ ] a body of 100,000 entries is generated and sent line by line with a peak memory of at most 100 MiB above the baseline (measured with `VmHWM`, the method of the S7 spike).
  - [ ] a client killed with `SIGKILL` after 40,000 answers and then `run --resume` ends with 100,000 `entry` lines, no job with two job ids, and `duplicate` for the 40,000 entries answered before the kill, and the other 60,000 `accepted`.
  - [ ] an answer ending in an `error-line` (a call stopped after it began answering) is recorded as a `call` line `ended` with the code and the call is resent once; the entries answered before it are not resent as new work.
  - [ ] on a deployed `ci` cluster, one 2,000-entry call of a level 0 template returns 2,000 `accepted` and a summary line whose `accepted` is 2,000 (T2, exit test step 4).

### C.3 Duplicate mode

- Scope: `duplicates` in a scenario: `resend` (a fraction of earlier batches sent again unchanged, expecting `duplicate` for every entry with the stored status), and `conflict` (an earlier key sent with different parameters, expecting `rejected` with `KEY_CONFLICT`); the expectation is checked against the answer and a mismatch is an `unexpected` entry.
- Owns: the C row of section 3.
- Needs: C.2.
- Tier: T2.
- Acceptance criteria:
  - [ ] against the fake, a `resend` of a batch of 2,000 entries records 2,000 `duplicate` answers and no new `job_id`.
  - [ ] a `conflict` records `rejected` with reason `KEY_CONFLICT` and changes nothing the ledger counts as accepted.
  - [ ] on a deployed cluster the batch summary `total` is unchanged after a `resend` (T2, exit test step 4).

### C.4 `calibrate`: the client's own ceiling

- Scope: `dsy-load calibrate [--api]`, which drives the null mode of the fake (and, with `--api`, the deployed API with a level 0 template and then cancels what it submitted through `dsy_loadgen.http`) at rising rates until the achieved rate stops rising, and reports entries per second, calls per second, the host CPU and the sample count.
- Owns: the C row of section 3.
- Needs: C.2.
- Tier: T2.
- Acceptance criteria:
  - [ ] `dsy-load calibrate` against the null fake prints `entries_per_s` and `calls_per_s` and writes `calibrate.json`, with the rate series, and exits 0.
  - [ ] the reported ceiling is not above the rate the same run measured on its last 10 s plateau (the test asserts the definition on a scripted series).
  - [ ] `dsy-load calibrate --api` on a deployed `ci` cluster cancels the batch it submitted, and `reconcile` of that run ends clean (T2, exit test step 9).

### K.1 Control commands and scheduled actions

- Scope: `dsy-load control <run> {cancel|pause|resume|terminate}` with a target (`--batch <key>`, `--group <name>` for every call of a group (D5), `--job <id>`, or `--sample <fraction> --seed <n>` over the ledger's accepted jobs), batch control through `POST .../batches/{key}/{action}` and per-job control through `POST .../jobs/{id}/{action}`, and `controls` in a scenario (`at` an offset, an action, and a selector, which is a set of job numbers given as a range or as every k-th job from an offset, so two selectors of a scenario can be made disjoint); a scheduled `cancel`, `terminate` or `pause` targets only jobs of calls that carry no fault and that the batch read shows still `accepted` or `running` when it fires, and a scheduled `resume` takes no selector and resumes the jobs that the ledger shows an earlier scheduled `pause` paused; every call writes a `control` line with the outcome counts (`applied`, `requested`, `noop`, `refused`) and then an `observation` line with the batch counts per status read from `GET .../batches/{key}`.
- Owns: the K row of section 3.
- Needs: L0.3 and S.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] against the fake, a batch `cancel` writes one `control` line whose counts equal the fake's summary line.
  - [ ] against the fake, `control <run> cancel --group <name>` sends one batch control call for each call of the group and writes one `control` line for each (a counting fake).
  - [ ] against the fake, a scheduled `cancel` whose selector also covers jobs of a faulty call and jobs already `succeeded` sends control for neither.
  - [ ] a refused call (`ALREADY_ENDED`, `NOT_PAUSED`) is counted as `refused` with its code and does not stop the run.
  - [ ] a `controls` entry at offset 300 s fires at 300 s plus or minus 1 s of the run clock in a test with an injected clock.
  - [ ] on a deployed cluster, a `cancel` of a batch whose jobs are all at `accepted` ends them `cancelled` and `reconcile` reports them `stopped_expected` (T2, exit test step 5).
  - [ ] on a deployed cluster, a `pause` of a level 1 job with `checkpoint: true` reaches `paused`, and its `resume` reaches `running` and then `succeeded` (T2, exit test step 7); whether a pause of a task without `checkpoint` is refused is run once and its result is written into the PR [unverified].

### K.2 Observers: depth, Prometheus and Grafana

- Scope: `PrometheusSource` (reads `dsy_dispatch_unpublished_jobs`, `dsy_admission_live_jobs`, `dsy_admission_open_jobs` through `dsy_obs.query.prom` on a loopback forward), `Annotator` (`POST /api/annotations` with the credential `state_dir()/grafana.credential`), an `Observer` that the runner calls (`before_run`, `after_run`, `on_control`), the `observation` ledger lines, and the Q2 rule.
  Each observer has a mode in the scenario key `observers`: `off`, or `auto` (use it when reachable, print one warning line and carry on when not; the default for `grafana` and `prometheus` and the value in every preset). There is no mode that refuses a run (Q2).
  `observers.prometheus.wait_published: true` makes `after_run` poll `dsy_dispatch_unpublished_jobs` until it reads 0 on a sample whose timestamp is later than the last `entry` line of the run, and print the seconds it took, accurate to the 30 s scrape interval; the gauge has no tenant label, so unpublished jobs of another tenant or run keep it above 0, and `observers.prometheus.wait_timeout_s` (default 600 [proposal]) ends the wait with a warning and a `note`, and the run ends normally; with no Prometheus it prints the warning, skips the wait and the run ends normally.
- Owns: the K row of section 3.
- Needs: K.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] against a scripted Prometheus whose gauge reads 0 on a sample older than the run's last answer, then 3, then 0, the wait ends on the second 0 and not on the first, and against a gauge that stays at 2 it ends at `wait_timeout_s` with a warning and a `note` and the run exits 0.
  - [ ] with no Prometheus and no Grafana reachable, a scenario with `observers: {prometheus: auto, grafana: auto}` submits its jobs, exits 0, prints one warning line per missing observer and records each as a `note` in the ledger; the same holds for `wait_published: true`, and no input makes the run exit 4 for a missing observer.
  - [ ] with `DSY_OBS=on` and the preset's `grafana: auto`, a run writes an annotation at its start and end and one per control action, each readable at `GET /api/annotations?tags=load` on `127.0.0.1:13000` (T2, exit test step 11, skipped when the stack is off).
  - [ ] an annotation carries no job id, because Grafana annotations are not metric labels and the cardinality rule of the instrumentation contract is about labels only; the test asserts the text holds the run id and the point name.

### R.1 `status` and `summary`

- Scope: `dsy-load status <run>` (one `GET .../batches/{key}` per call, counts per status, the tenant's `depth`, plus the oldest non-terminal age from the ledger's clock; with `--jobs` it also pages `GET .../batches/{key}/jobs` and writes a `job` observation line for each job whose status changed) and `dsy-load summary <run>` (offline, from the ledger alone: calls, entries, accepted, duplicate and rejected counts by reason, the distribution of submit call durations and of entries per second, the distribution of `terminal_at - created_at` over the jobs that a prior `status` or `reconcile` recorded as terminal in `job` lines, with the count of those jobs printed beside it, and the run header), each as a table and with `--json`.
- Owns: the R row of section 3.
- Needs: L0.3.
- Tier: T0.
- Acceptance criteria:
  - [ ] `status` of a ledger built from the fake prints a count per status that sums to the ledger's accepted count and makes one call per batch (a counting fake).
  - [ ] `summary --json` validates against a schema in `contracts/load` and prints the p50, p90, p99 and max of the submit durations over a ledger of 10,000 entries, equal to the values a test computes from the ledger lines.
  - [ ] `summary` makes no network call (a test that blocks sockets); over a ledger whose `job` lines cover 50 of 100 jobs it prints the latency percentiles of those 50 with the count 50, and over a ledger with no `job` line it prints no latency figure and exits 0.
  - [ ] `summary` of a ledger with no `entry` lines exits 0 and prints zero counts, not a traceback.

### R.2 `reconcile`

- Scope: the classes of D11, a `--grace <seconds>` (default 14,400 [proposal], above the 3,600 s `class_threshold_s` so that a healthy `long` class job that sits at `running` for hours is not `stuck`) counted from each job's last observed status change (the time of the earliest `job` observation line that holds its current status, or of the first poll that saw it, which `reconcile` writes as a `job` line), never from the request, and `--wait` (poll until no job is `in_progress`; a job that sits at one status for the whole grace period is `stuck` even when it only waits for admission, so a backlog that admission drains more slowly than the grace needs a larger `--grace`), `--recover` for `unknown` entries, `--verify <fraction>` (Q1) reading the `summary.json` of a sampled set of jobs as the `export` store identity through `dsy_clusterkit` credentials and comparing it with `expected_summary` over the workload, seed and args that `scenario.json` and the `job_base` of each `request` line give for the entry, after checking that the hash of `scenario.json` and the sha256 of each rebuilt template equal those of the `run` line and refusing (exit 2, `scenario-changed`) when they differ, as `--resume` does, refused (exit 2, `verify-above-scale`) when the ledger holds more than `verify_max_jobs` accepted jobs so that a large run is judged by its class counts only, and refused (exit 2, `verify-without-aggregate`) when `scenario.json` holds a shape whose `aggregate` is none, because such a job writes no `summary.json`, and an exit code that is 0 only when `stuck`, `lost`, `duplicated`, `unexpected` and `unknown` are 0.
- Owns: the R row of section 3.
- Needs: R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] against the fake with one scripted `JOB_NOT_FOUND`, `reconcile` reports `lost: 1` and exits 1; with a scripted extra job in the batch counts it reports `duplicated: 1` and exits 1; a job still `running` after the grace period reports `stuck: 1` and exits 1.
  - [ ] a job answered with a job id that differs from the locally computed one is `duplicated`, with both ids in `reconcile.json`.
  - [ ] a ledger cut after a `request` line reports `unknown: <count>` and `--recover` turns each into the state its job page shows.
  - [ ] with a scripted wrong summary, `--verify 1.0` reports the job `unexpected` with the first differing field, and with the right summary reports `completed`.
  - [ ] against a ledger of 2,001 accepted jobs, `reconcile --verify 0.01` exits 2 with `verify-above-scale` and reads no object, and `reconcile` without `--verify` reports the class counts and makes no object read (a counting fake store).
  - [ ] `reconcile --verify 1.0` of a run whose `scenario.json` holds a shape with `aggregate: none` exits 2 with `verify-without-aggregate` and reads no object.
  - [ ] a run directory whose `scenario.json` is edited after the run makes `reconcile --verify` exit 2 with `scenario-changed` and read no object.
  - [ ] with the default grace and an injected clock, a job whose status last changed 14,399 s before the read is `in_progress` and one whose status last changed 14,401 s before is `stuck`, whatever the request time, and `--wait` against a fake whose jobs finish after 28,800 s, changing status at least every 7,200 s, ends at completion with exit 0.
  - [ ] on a deployed cluster, `reconcile` of the smoke run prints `completed: 10` and `lost: 0` and `duplicated: 0` (T2, exit test step 2).

### R.3 Aggregate-only job over a batch

- Scope: `dsy-load aggregate <run>`, which, after the run's batches end, read `results[]` of each finished job, build the index with `build_index`, upload it as kind `index`, and submit an aggregate-only job (one call, one entry) that refers to it; measure the read rate of the N job reads; `--verify` is a switch that takes no fraction, and when the aggregate-only job has succeeded it reads that job's `summary.json` as the `export` identity and compares it with `expected_summary` over the inputs the run directory holds, refused with exit 2 (`verify-above-scale`) for a run with more accepted jobs than `verify_max_jobs`.
- Owns: the R row of section 3.
- Needs: R.2 and C.2.
- Tier: T2.
- Acceptance criteria:
  - [ ] against the fake, the index of 1,000 jobs is sorted by task id, its hash is identical on two runs, and the aggregate-only template passes `dsy_jobcheck.validate` (the validator's `index-and-inputs` and `index-job-not-alone` codes do not fire).
  - [ ] against the fake, `aggregate --verify` over 10 jobs reads one object and exits 0 when the summary is right, and exits 1 naming the first differing field when it is wrong.
  - [ ] the job reads of a 100,000-job batch against the fake run with at most 16 in flight and the achieved reads per second are printed; if the figure puts the 100,000-result case above 30 minutes (estimate) the PR files the `revisit` issue of section 1.2.
  - [ ] on a deployed cluster, an aggregate-only job over the 10 results of the smoke run succeeds and its `summary.json` has `inputs: 10` (T2, exit test step 8).

### P.1 Presets

- Scope: `smoke` (10 level 0 jobs, one call, with a `digest_list` aggregate), `short` (jobs of about 10 minutes of level 1 work, steady), `long` (a few jobs of hours with `checkpoint`), `mixed` (two shapes, a `short` one and a `long` one, each named by its own tenant so that both classes run, with a fraction of calls on the faulty bundle variant, one scheduled pause and resume and one scheduled cancel, each over its own selector of job numbers, the selectors disjoint), `max-load` (hold-depth at a depth above the global cap), and `burst-2k` (one call of 500 level 0 jobs with a `digest_list` aggregate; it began as 2,000, the size of the admission burst of `packages/admission/tests/service/test_memory.py:23`, and was resized to the 3.3 s per job measured in [the re-measurement](21-load-cli-evidence/rerun/README.md)).
  Sizes are estimates from the `ci` caps (decision 10), not final capacity (Q3).
  The `verify` key of each preset is the Q1 value: 1.0 in `smoke`, 0.01 in `burst-2k`, 0 in the other four.
- Owns: the P row of section 3.
- Needs: S, C, K and R.
- Tier: T2.
- Acceptance criteria:
  - [ ] `dsy-load validate` exits 0 for every preset under profile `ci`, and `dsy-load plan` prints each preset's schedule or policy hash (`tests/presets/test_presets.py`, over the six preset files named in lane P and not over a directory glob, so a `characterize-*` or `soak-*` file of #16 is not swept in).
  - [ ] each preset's hash is recorded in the test, so a change to a preset is a visible edit of that test, and the test asserts the `verify` value of each preset and that none above `verify_max_jobs` jobs has `verify` above 0.
  - [ ] `mixed` ends on a deployed cluster with `reconcile` showing `failed_expected` equal to the number of jobs in its faulty calls, `stopped_expected` at most the number of jobs its cancel selected, `stopped_expected` plus `completed` plus `failed_expected` equal to the job total, and `unexpected`, `lost` and `duplicated` at 0 (T2, exit test step 6).
  - [ ] `max-load` on a deployed `ci` cluster keeps the depth reading at or above K (with at most two consecutive polls below) for 120 s (the observation lines show it) and ends with `lost: 0` and `duplicated: 0` (T2, exit test step 10).

### P.2 Runbook, docs and the exit test

- Scope: `docs/runbooks/load-test.md` (how to run each preset, where the ledger is, how to read `reconcile`, the client ceiling, the cluster lock), the load rows of the three docs, and `packages/loadgen/tests/e2e/` holding the T2 checks of the exit test as pytest marked `cluster`, each skipping unless `DSY_LOAD_API` is set.
- Owns: the P row of section 3.
- Needs: P.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `docs/acceptance-ladder.md` level 6 no longer says "not delivered, exits 3", `docs/dev-setup.md` no longer shows the stub output, and `docs/runbooks/validation-matrix.md` no longer says "a stub that exits 3" for `just load-test`; `scripts/check-links.sh` passes.
  - [ ] every command in the runbook is run in the PR and its output pasted.
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/loadgen/tests/e2e -m cluster` with `DSY_LOAD_API` set passes on a deployed `ci` cluster, and each step of section 7 names the test of this module or the command that runs it.

## 5. Order, stubs and spikes

```
L0.1 -> L0.2 -> L0.3 ->  S.1 -> S.2 -> S.3 ----+
                    |    (L0.4 stands apart: PR 1 waits for the captain's read, PR 2 follows it, and no lane waits for either)
                    |     |->  C.1 -> C.2 -> C.3, C.4 +-> P.1 -> P.2
                    |     |->  K.1, K.2 --------------+
                    |->  R.1 -> R.2; R.3 after C.2 ---+
```

- L0 merges first and alone (`method.md:56-58`): L0.1, L0.2 and L0.3 merge in order, and every other lane starts after L0.3.
  L0.4 is the exception: its PR 1 is a contract change that needs the captain's read (Q4), so it is raised with L0.3 and may merge after the other lanes, because no preset of this epic uses the `soak` tenants, and its PR 2, the broker topology, opens after PR 1 has merged.
- Within a lane issues merge in the order shown, and across lanes any order works, except that C.1 and K.1 wait for S.1 (the scenario models) and P waits for S, C, K and R.
- The one stub is `dsy_loadgen.testing.FakeApi`.
  It fakes the dispatch and control API.
  Its contract test is `tests/test_conformance.py` (L0.3), which asserts the same behaviour against the fake and against a deployed API, and the second run is what keeps the fake from drifting: it runs at T2 in the exit test and whenever a contract-change PR touches `contracts/api`.
- #14 and #16 share no live run (Q3): #16 starts when this epic's exit test has passed and the cluster has been reset with `just nuke` then `just up`, and the two epics share only the tool, the scenario format and the six presets.
- Spikes: none gate a lane.
  Two measurements are ordinary acceptance criteria and not spikes: the client ceiling (C.4) and the read rate of 100,000 job reads (R.3).
  S7 already measured the server side of a 100,000-entry call at about 560 entries per second at T1 and about 175 s per call, which bounds what the client can be asked to prove (`docs/delivery/spikes/S7/batch-submit.md`).
- No `revisit` issue blocks a lane today.
  The two gaps of section 1.2 are filed only when a measurement shows the need, and then block the lane that needs them.

## 6. Test delta

| Test | Tier | Added by | Notes |
| --- | --- | --- | --- |
| contract loader and vectors of `contracts/load` | T0 | L0.2 | fails when a vector breaks |
| tenancy loader and vectors (PR 1), broker topology for profile `soak` and the broker memory check (PR 2) | T0, the memory check at T1 | L0.4 | `ci` and `dev` unchanged |
| ledger durability and write-ahead order | T0 | L0.2 | `SIGKILL` and the flush order |
| fake API schema conformance | T0 | L0.3 | every answer line against `contracts/api/schemas` |
| fake and real conformance | T0 on the fake, T2 on the API | L0.3 | marker `cluster`, skips without `DSY_LOAD_API` |
| scenario, shape and matrix tests | T0 | S | `dsy_jobcheck.validate` of every built template |
| arrival replay hash, rate accuracy, hold-depth control | T0 | C.1 | no network |
| submit, resume after a kill, duplicate and conflict | T0 on the fake | C.2, C.3 | the kill test uses a subprocess |
| control and scheduled actions | T0 on the fake | K.1 | injected clock |
| status, summary, reconcile classes, verify | T0 on the fake | R | each class has a scripted case that produces it |
| preset validity and schedule hashes | T0 | P.1 | |
| the exit test checks | T2 | P.2 | marker `cluster` |

New helper scripts: `scripts/load-test.sh` replaces a stub and `contracts/load/check.sh` is the contract loader; no other script.
Tier and shard: the package falls in the last CI shard (`rest`), whose measured unit time is already the longest (`docs/acceptance-ladder.md`, shard table: 327 s), so L0.1 records the added seconds and P.2 names a shard move if the package adds more than 30 s (estimate).
Left untested, and why: the achieved rate of a `steady` scenario against a loaded cluster (the epic's own risk, rate accuracy from a laptop; measured by `calibrate` and #16, not asserted), clock skew between the CLI host and the cluster (the tool uses the ledger's own clock for pacing and the API's `created_at` and `terminal_at` for server-side latency, and never compares the two), and a 2 to 3 day soak (#16).
Mutation efficacy: `reconcile` and the arrival processes are the two modules whose tests must hold under mutation; the weekly pilot of #695 can target them, and the PR of R.2 and C.1 names the one mutant each test is written to kill (class boundary of `lost` and the rate formula).

## 7. Exit test

Run on a clean export of `main`, on a deployed `ci` cluster, by a worker who did not write the lanes (`method.md:109-112`).
Each step names its command, its expected result and its evidence file under `docs/delivery/epics/21-load-cli-evidence/` or the PR.

| # | Command | Expected | Evidence |
| --- | --- | --- | --- |
| 1 | `nix develop -c just load-test validate packages/loadgen/src/dsy_loadgen/presets/smoke.yaml`, then the same with a scenario of tenant `nobody` | exit 0, then exit 1 with `reason: unknown-tenant:` | the two output blocks |
| 2 | `nix develop -c just load-test run smoke --run-id x2`, then `just load-test reconcile x2 --wait --verify 1.0` | `completed: 10` with all 10 summaries equal to their expected ones, `lost: 0`, `duplicated: 0`, `unknown: 0`, exit 0 | `reconcile.json` |
| 3 | `just load-test plan smoke \| sha256sum` twice, then `just load-test run smoke --resume x2` | identical hashes; the resume sends no new request and `reconcile x2` is unchanged | the two hashes and the ledger's line count before and after |
| 4 | with `DSY_OBS=on`, `just load-test run packages/loadgen/tests/e2e/scenarios/resend-2k.yaml --run-id b2` (a burst of 2,000 level 0 jobs, then `duplicates.resend` of the same call, and `observers.prometheus.wait_published: true`) | 2,000 `accepted`, then 2,000 `duplicate`, the batch summary `total` stays 2,000, and the seconds until `dsy_dispatch_unpublished_jobs` reads 0 are printed, accurate to the 30 s scrape interval, and recorded for #518 | the ledger summary and the printed time |
| 5 | with admission scaled to 0, `just load-test run burst-2k --run-id d1`, `just load-test status d1`, `just load-test control d1 cancel --batch <key>`, then `just load-test reconcile d1 --wait`, then admission is scaled back to its replica count and `status d1` shows `depth` 0 | `status` shows 500 at `accepted` and the `depth` observation 500; after the cancel `reconcile` shows `stopped_expected: 500` and `lost: 0`, exit 0 | `status` output and `reconcile.json` |
| 6 | `just load-test run mixed --run-id m1`, then `reconcile m1 --wait` | `failed_expected` equals the jobs of the faulty calls, `stopped_expected` is at most the jobs the cancel selected, and `stopped_expected + completed + failed_expected` equals the job total; `unexpected: 0`, `lost: 0`, `duplicated: 0` | `reconcile.json` |
| 7 | `just load-test run packages/loadgen/tests/e2e/scenarios/pause-resume.yaml` (a level 1 shape with `checkpoint: true` and a scheduled `pause` then `resume`) | the `observation` line after the pause shows a count at `paused`, the one after the resume does not, and the job ends `succeeded` | the ledger excerpt |
| 8 | `just load-test aggregate x2 --verify` | an aggregate-only job over the 10 results ends `succeeded`, and its `summary.json`, read as the `export` identity, has `inputs: 10` | the printed summary |
| 9 | `just load-test calibrate --api` | `entries_per_s` and `calls_per_s` printed and `calibrate.json` written; the submitted batch is cancelled and `reconcile` is clean | `calibrate.json` |
| 10 | `just load-test run max-load` for 5 minutes, then `control <run> cancel --group <name>` and `reconcile --wait` | the depth stayed at or above K, with at most two consecutive polls below, for at least 120 s, `lost: 0`, `duplicated: 0`, every job `stopped_expected` or `completed` | observation lines and `reconcile.json` |
| 11 | with `DSY_OBS=on`, `curl -s 127.0.0.1:13000/api/annotations?tags=load` after step 2 | annotations for run start and run end, text holding the run id | the response |
| 12 | `just load-test run packages/loadgen/tests/e2e/scenarios/call-100k.yaml` (one call of 100,000 level 0 entries), then `just load-test control <run> cancel --batch <key>` | summary line `accepted: 100000`, call time recorded (S7 expects about 175 s at T1), and `reconcile --wait` after the cancel is clean | the summary line and the time |
| 13 | `just load-test run packages/loadgen/tests/e2e/scenarios/kill-resume-20k.yaml --run-id k1`, `kill -9` of the `dsy-load` python process (found with `pgrep -f 'dsy-load run.*k1'`, not the `just`, `uv` or `flock` wrapper) during the call, then `reconcile k1`, then `run ... --resume k1` and `reconcile k1` again | the first `reconcile` reports `unknown` for the unanswered indices, and after the resume `unknown: 0`, `duplicated: 0` | `reconcile.json` copied after each of the two `reconcile` runs |
| 14 | `nix develop -c just pre-pr`, and `nix develop -c just ci --checks` | green | the `== unit tests:` and `== integration tests:` lines |

Step 12 loads Postgres with 100,000 rows on the `ci` preset; it runs last on a cluster that is then nuked (`just nuke`), and is skipped, with the reason written, if S2's footprint for `ci` says the database volume cannot hold it [unverified].

## 8. Parallelism and cost

- Phase 0: 1 worker (L0), about 1.5 days (estimate), plus L0.4, which is small, in two PRs, and waits for the captain's read of PR 1 and of the memory result of PR 2, not for a worker.
- Phase 1: 4 workers in parallel, one each for S, C, K and R, about 2 to 3 days each (estimate).
- Phase 2: 1 worker (P), about 1 day, then the exit test by a different worker, about half a day.
- Host constraints: lanes S, C, K, R and L0 run at T0 and need no cluster; the T2 criteria of L0.3, C.2, C.3, C.4, K.1, K.2, R.2, R.3, P.1 and P.2 and the exit test share the single-owner cluster under `/tmp/dsy-cluster.lock`, so the T2 work is serialized in time (at most one worker at a time holds the cluster) and each T2 criterion is run once per lane before its PR.
- Cost of the depth poll: `depth` counts every `accepted` row of the tenant as a scan, which the code marks as a figure #16 measures (`packages/dispatchapi/src/dsy_dispatchapi/reads.py:140`), so `arrival.poll_s` is a scenario key and `calibrate --api` prints the time of one depth read.
- Time cost of the exit test: steps 2, 3, 5, 6, 7, 10, 12 and 13 each wait on jobs, and step 4 on the reconciler; at admission's measured 10.6 jobs per second on `ci` (issue #518, with the intake queue pinned) 2,000 level 0 jobs take about 190 s (estimate), and the whole exit test measured 2 h 35 min of cluster time in one pytest run on `ci` (`mixed` 75 min, step 12 51 min of which the call was 19 min), see [the evidence](21-load-cli-evidence/README.md#cost); after the fixes of #951 to #956 the module took 1 h 19 min with 3 failed steps, the 100,000-entry call 267 s and `mixed` 47 min, see [the re-measurement](21-load-cli-evidence/rerun/README.md); #945 then resized `burst-2k` to 500 jobs and `mixed` to 20, both from the wall time per job of that session on a fresh cluster with a margin of a quarter, and a later cluster run may allow larger sizes.
- The weekend soak is not part of this epic's cost; it is #16's.

## 9. Closure

- Commit: `c44bf04dbe139d14726549ee7ac8df1a028cd095` on `main`, CI run [47324697235](https://github.com/AndoNorth/disyard/actions/runs/47324697235).
- Exit test: the cluster module passed all 13 steps in each of three runs: 13 passed at `8ea4e18a` (PR #973), 13 passed in 4,001 s and 13 passed in 4,205 s at `dde2b5a9`, see [the final session](21-load-cli-evidence/final/README.md#the-cluster-module-twice-965).
- The measured client ceiling: `calibrate` drives a null server at 20,645.6 entries per second and the deployed API accepts 96.0 entries per second at 0.48 calls per second ([step 9](21-load-cli-evidence/README.md#the-thirteen-steps-of-the-single-run)).
- The read rate of step 8: 114.1 reads per second for the 10 jobs of the aggregate-only job; the 2,000 reads of the final session ran at 600 to 700 reads per second and 100,000 reads took 158.6 s.
- The time of step 4 for #518: 2,000 `accepted` then 2,000 `duplicate` took 193 s in the first full run and 210 s and 184 s in the final session, against the 190 s that admission's 10.6 jobs per second estimates.
- A pause of a task without `checkpoint` is not refused: `control pause` answered `applied=1` and the job reached `paused` ([evidence](21-load-cli-evidence/README.md)).
- Sizes: `burst-2k` is 2,000 jobs, drained in 2,235 s (1.12 s per job) and stated at about 47 min; `mixed` is 20 jobs, 52 s per job, stated at about 22 min. The 1,920 s drain estimate of #958 was wrong, not the code: the simulate pool at 250m averaged 0.89 tasks/s and 1.04 are needed.
- Moved to #16: the weekend soak and the characterization sweeps.
- Left open: duplicate compiles of one bundle, 138 builds in the final session, costing about 5 percent of the drain, are issue #975.

Closure addenda, one dated line each, added after close when a `revisit` child issue is filed against this epic:

- 2026-12-03, #968: the admission pod releases proton deliveries in the container thread and arms `faulthandler`; the segfault of #965 was never reproduced, and 136.8 min of module runs in the final session (208.8 min with PR #973's session) showed no restart, fatal Python error or kernel segfault line.
- 2026-12-03, #969: one insert for the rows of a chunk and one read of each event schema; the 100,000-entry call was accepted in 162.4 s.
- 2026-12-03, #970: the reader pool holds 4 connections and queues reads above that; `appdb` CPU per read fell from about 1.5 ms to about 0.45 ms.
- 2026-12-03, #973: re-measured at `8ea4e18a`, which met #944, #945 and #966 and closed them; #958's drain estimate remained unmet and was corrected here.
