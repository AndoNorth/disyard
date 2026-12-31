# Epic #15: Failure scenarios and recovery - breakdown

Status: approved by the captain; the lane issues are filed and lane 0 is in progress
Epic: https://github.com/AndoNorth/disyard/issues/15
Architecture note: none yet; lane 0 adds the scenario contract to `docs/contracts.md` and to `docs/architecture/15-contracts.drawio`, and the closing worker refines `docs/architecture/01-system-context.drawio` only if a guarantee changes its picture (section 9)
Verifier: none, per `docs/delivery/method.md` (the verifier convention is retired).
Depends on (closed epics): #1, #2, #3, #4, #5, #6, #7, #8, #9, #10, #11, #12, #24, #17 (both passes), #13 and #14.
Not a closed dependency: #18 is open, and only lane C waits for it (section 0.1, overlap).

Evidence marks: `[read]` means read on `main` at `4d7d31a2` on 2026-12-04 while preparing this spec, and nothing was executed beyond read-only commands.
`[proposal]` marks a figure, a name or a shape that this spec chooses and a lane pins, and that a measurement or the captain can change.
`[estimate]` marks a figure that the first measured run or #16 replaces.
`[plan]` marks a fact the plan task recorded from its own reading of `main`, which this spec carries and the lane issues re-read before they build on it.
The epic issue body was read on 2026-12-04 and has no comments.
It was written before #6, #8, #10, #12 and #24 were built, so where the body and the landed code or a pinned contract disagree, the landed code and the contract win, and section 1.2 lists each case.
Method: [docs/delivery/method.md](../method.md).
Models: [docs/delivery/epics/22-checkpoint-resume.md](22-checkpoint-resume.md), [docs/delivery/epics/21-load-cli.md](21-load-cli.md) and [docs/delivery/epics/17-acceptance-smoke.md](17-acceptance-smoke.md).
Numbering: files 15 and 16 are unused, 21 is the load CLI and 22 is checkpoint and resume, so this file is 23 and #16 takes 24.
The number is a position and not the epic number, as in the sibling specs.
Tiers as in the sibling specs: T0 host Python with no runtime, T1 containers through `dsy_itest`, T2 the cluster from `just up` plus `scripts/tilt/run.sh ci` on preset `ci`, or on preset `soak` where a scenario says so.
Every command takes `nix develop -c`, every Python command also takes `uv run --frozen`, and every T2 command runs under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 ...`.

## 0. Decisions for the captain (max 5)

Five questions were put to the captain in the plan, and all five are settled.
The lanes build on the settled answers, and no question is left open for this review.
The review can still change any answer or any default, and section 0.2 says what each change would cost.

### 0.1 Settled by the captain's answers

**pause_point (settled). No hook in the product: a test wrapper kills the real process at each of the 9 crash windows at T1, and cluster runs kill on an observed state.**
Today 0 of the 9 windows are hit by a real process kill [plan]. Six are reached by a raised exception at T1: the 5 submit steps of #24 (`packages/dispatchapi/tests/publish/test_publish.py:97-130` [read]) and the failure after the claim in admission (`packages/admission/tests/core/test_intake.py:564` [read]). Three are never reached: the manifest step, the start and ack step, and the control grant, which sees only a graceful restart [plan].
Lane I builds the wrapper (I.3): a test process that runs the real service as a child, waits until the window's observable effect is present (a row, an event, a confirmed publish), sends `SIGKILL`, restarts the child and lets the test assert the invariants.
The 9 windows are, in the code: the dispatch API submit steps `manifest`, `links`, `rows`, `answer`, `publish` and `receipt` (6), admission after its `claim` and at `start_ack` (2), and the control `grant` (1) [proposal, names from `packages/dispatchapi/tests/publish/test_publish.py` and the admission code]. The five from `links` to `receipt` and the admission `claim` are the 6 reached by an exception today; `manifest`, `start_ack` and `grant` are the 3 never reached.
No pause point ships in the dispatch API, the reconciler or admission, so no revisit of #24 or #8 is needed.
What this gives up: on the cluster a window is hit by an observed state and not by an exact line of code, so a kill can land a step early or late; the T1 run is the exact one, and the cluster run proves the same invariants against the real pods.
Not chosen: a guarded pause point in the product (exact on the cluster, but it adds hooks to two closed epics and two revisits), and keeping #24's raised exceptions as the only injection (no real kill, 6 of 9).

**bounds (settled). Invariants fail a run, and every recovery time is recorded beside a bound derived from the contracts and flagged when over it.**
The invariants are: no accepted job is lost, no job is started or completed twice, the live-job caps hold, and outputs are scoped per attempt, plus two the epic's guarantees need to be checkable: `every_admitted_task_ran` (the flood and every outage end with each admitted task run) and `ckpt_loss_within_interval` (a checkpointed task loses at most one checkpoint interval plus one heartbeat period, the bound of the #18 spec; lane C only).
A recovery time over its bound is flagged `over` in the record and the report and does not fail the run.
The worker crash bound is about 115 s: the 60 s heartbeat timeout (`contracts/temporal/pools.yaml:8-25` [read]), plus a first infrastructure backoff of 10 s [plan], plus about 45 s for the pod restart and warm-up [estimate, plan].
The 60 s is a contract key; the 10 s and the 45 s are in no contract that I found, so the catalogue carries them as `estimate` inputs with their source, and a measured run replaces them (or a `contract-change` moves them into a contract key).
No bound is typed in a test: each catalogue entry holds a formula that names its inputs, and the record stores the inputs, flagged `estimate` where they are, next to the value.
A broken invariant becomes a `revisit` issue of the epic that owns the behaviour, and it holds #15's close (section 9).
Not chosen: the epic's two timed promises also failing a run (cancel within 0.8 times the heartbeat timeout, replacement within its bound), and every bound failing a run past 1.5 times, which on a shared host turns noise into failures.

**where (settled). All scenarios run on demand on the desktop, as decided for the e2e.**
No hosted runner job deploys the platform (#17 question 9, and decision 22 of epic #13, recorded as D19 of the [observability spec](18-observability.md)), and this epic adds none.
Estimate: 26 scenario rows (about 52 catalogue ids) in about 5 h on preset `ci`, and node loss in about 1 h on preset `soak` [estimate, the exit test replaces both].
The T0 tests of the faults package and the contract run in CI like every other package.
Not chosen: a nightly job on preset `ci` with the observability stack off running about 6 fast scenarios for about 40 minutes a night, with alerts unchecked.

**oom_kill (settled). Turn on `singleProcessOOMKill` on the three pool nodes through a revisit issue of #2, so a task that passes its memory limit is killed alone.**
As built (the kubelet default, a group kill) a task that passes its limit kills the whole worker container, and the workflow sees `heartbeat_timeout` about 60 s later with no reason [plan].
With the setting on, the child exits 137, the worker lives and the attempt ends at once with the typed class `oom_killed`, so the three OOM classes (`oom_killed`, `compile_oom`, `aggregate_oom`) and their alert can be proven.
The captain left this to #15 on 2026-11-15 (question 3 of the [workers spec](11-workers.md)); nothing sets it today [plan].
The revisit issue ([#1006](https://github.com/AndoNorth/disyard/issues/1006)) is a child of #2, labelled `revisit`, is filed with the lane issues and blocks X.3 and A.2 and A.3 (their OOM scenarios, not their other scenarios), and it is listed under Consumes.
The #2 spec got a dated Closure addendum line when it was filed (`method.md`, revisiting a closed epic).
Not chosen: keeping the whole-pod kill and re-typing the OOM expectations as a heartbeat timeout.

**overlap (settled). #15's scenario lanes build alongside #18, and only lane C waits for #18 to close.**
This is the fourth overlap of epics that `method.md` allows only with a reason in section 5, and the reason is there: the two epics share no file (section 3 names the paths of each, with the three exceptions in the next sentence), and the cluster lock serialises the cluster time they both need.
The exceptions are `docs/contracts.md`, `docs/architecture/15-contracts.drawio` with its export, and `uv.lock`, which both lane 0s touch by adding one row, one diagram element and one lock entry each; whichever lane 0 merges second rebases and reruns `scripts/export-diagrams.sh`, and `uv lock` is rerun and never resolved by hand.
Lane 0 is contracts and stubs, so it builds once this spec merges either way.
Not chosen: building #15 after #18 closes, which is the method's one-epic order and which would start #16 later.

### 0.2 Defaults the spec states (changeable in this review)

- **Every injection waits on an observed state and every wait has a deadline derived from the contracts, with no sleeps.**
  A wait that passes its deadline fails the scenario with the last observed state in the record. If the review wants a fixed pause anywhere, it names the scenario.
- **Scenarios use the real timeouts.** The heartbeat timeout is 60 s and the schedule-to-start timeout 1,800 s (`contracts/temporal/pools.yaml` [read]), so the Pending-pod scenario takes at least 30 minutes, and no shortened rehearsal is mixed into a result, because a short heartbeat timeout makes outage re-runs likelier than the real setting.
  A rehearsal is allowed while a lane builds, and its record carries `rehearsal: true` and is refused by the report.
- **A missing alert or a slow recovery becomes a `revisit` issue that does not hold #15's close.** The guarantees document records it as `not held`, with the issue link. Only a broken invariant holds the close.
- **A heavy fixture that cannot reach its OOM on `ci` records the measured peak as `not_reachable`, never a faked kill.** The record must carry the measured peak and the reason, and a `not_reachable` is itself a failure once the revisit of #2 has merged, so the cases cannot hide a broken setting. The verdict is neither pass nor fail, and the guarantees document names the scenario as not proven on that preset.
- **The 10 manual drills stay the observable half of level 5**, each linked to its scenario in the guarantees document where one exists (`docs/runbooks/drills/README.md` [read]), and none is deleted.
- **One independent read-only review stands in for the four spec review agents** that `docs/delivery/method.md:50` names, because no agent definitions exist in this repository (`.claude/agents` holds nothing [read]).
- **The scenario files are named `catalogue`, and the load CLI's scenario files are not.**
  `contracts/load/scenario.schema.json` [read] is a load plan; `contracts/scenario/` is a failure case. The two names stay as the epics chose them, the README of `contracts/scenario` says so in its first lines, and the glossary row (lane 0, 0.3) separates them.
- **Lane C migrates #18's kubectl helper, not lane I.** The plan had lane I take in the E.1 helper of #18, but under the overlap answer that helper does not exist while lane I builds. Lane I writes the kubectl injectors first, and lane C replaces the helper's body with calls to them once #18 closes.

## 1. Goal and non-goals

Goal, from the epic: show, with scripted and repeatable runs, how the platform behaves when parts of it fail, and record what it guarantees.
Each scenario states an expected outcome, runs against a quiet cluster, and records the observed outcome next to it.
The documented guarantees are: no accepted job is lost, every admitted task eventually runs, a task's effects are idempotent per attempt, and a long checkpointed task loses at most one checkpoint interval.

Non-goals, and where they go:
- The behaviours under test (#6 to #10, #18), load generation (#14), soak orchestration (#16) and acceptance (#17). Excluded by the epic, and #17 keeps the one canonical poison and failure checks.
- Network partition and latency chaos, and a chaos operator in the cluster. Excluded by the epic.
- `paced_sim` characterization, the upload times of the checkpoint wrapper, the 60-hour job and whether the store's day-based expiry fires: #16, which takes spec file 24.
- A CI job that runs scenarios (section 0.1, where).
- Changing the behaviour a scenario finds wrong. A broken invariant, a missing alert or a slow recovery is a `revisit` issue of the owning epic, and this epic records it.

### 1.1 State of the epic's 27 scenarios on `main`

Checked at `4d7d31a2` [read] unless marked [plan].
Counted by the epic's 27 table rows: 2 run on the cluster, 20 are built and tested at T0, T1 or by a manual drill but not scripted on the cluster, and 5 are blocked by a gap.
"Built" means the recovery behaviour exists and a test or drill shows it; none of these has a catalogue entry, an injector or a record today (no injector library, record format, catalogue or guarantees document exists [plan]).

| # | Scenario | State | Evidence on `main` and the gap | Lane, issue |
| --- | --- | --- | --- | --- |
| 1 | Worker crash mid-task | built | `packages/workflow/tests/workflow/test_retry.py:58` (a fake `Die` on a dev server) [plan]; manual cluster runs in [the workers spec](11-workers.md) and [the workflow spec](08-workflow-engine.md) [plan]. No cluster script. | X.1 |
| 2 | Worker restart | built | `packages/worker/tests/service/test_service.py:110,133,165` [plan]; a graceful `SIGTERM` fails the attempt as `worker_shutdown` with no final heartbeat, by design (decision D10 of the workers spec). | X.1 |
| 3 | Engine outage longer than the heartbeat timeout | blocked | No injector, no Postgres or Temporal outage test and no maintenance procedure [plan]. `docs/runbooks/drills/temporal-down.md` [read] scales `temporal-frontend` to 0 and records alerts, not job outcomes. | E.1 |
| 4 | Scheduler restart | built | `packages/workflow/tests/workflow/test_retry.py:169` [plan]; the scheduler is the placement pod in `dsy-control`. | X.2 |
| 5 | Broker restart | built | `packages/broker/tests/suite/test_restart_isolated.py:29,55` [read] (messages and held deliveries survive a restart); `packages/dispatchapi/tests/publish/test_publish.py:325` [read] (reconnect after the broker is unavailable); drill `broker-down.md` [read]. | N.1 |
| 6 | Intake redelivery | built | `packages/admission/tests/core/test_start.py:93` [read] (an already started workflow is a duplicate). Not reached by a real kill between start and ack. | N.1 |
| 7 | Controller crash windows | built | 6 of 9 windows reached by a raised exception at T1, 3 never reached; 0 by a real kill (section 0.1). SIGTERM mid-call at `packages/dispatchapi/tests/service/test_process.py:87` [plan]. | N.3 |
| 8 | Poison intake message | running | N4 in `packages/acceptance/tests/e2e/test_negative_intake.py` [plan], dead-lettered with a reason; drill `dead-letter.md` [read]. Variants (previous major, schema-invalid, replay of a terminal job) are not scripted. | N.2 |
| 9 | Poison task | built | `packages/workflow/tests/test_failures.py:154,165` [read] (guest budget and infrastructure cap exhausted); a short task ends the job `failed` with a typed reason. No cluster script. | N.2 |
| 10 | Lost completion | built | `packages/workflow/tests/workflow/test_retry.py:91` (a fake `Zombie`) [plan]; manual runs in the workers spec [plan]. | X.1 |
| 11 | Insufficient memory, three shapes | blocked | Larger than any pool: a placement verdict at T0 only. Pending pod: the 30-minute re-schedule is nowhere scripted. Exceeds its limit: `singleProcessOOMKill` is set nowhere, so the attempt ends `heartbeat_timeout` (section 0.1, oom_kill). The OOM test `packages/worker/tests/runner/test_runner.py:214` [read] reads the cgroup fact on a host, not the cluster. | X.3 |
| 12 | Cancellation | built | `packages/workflow/tests/workflow/test_control.py:108,150` [read] (cancel in flight, terminate); acceptance N5 cancels before admission [plan]; `dsy-load control` fires at time offsets only, never on an observed state [plan]. | N.4 |
| 13 | Control during an outage | built | `packages/dispatchapi/tests/control/test_retrier.py:124` [read] (a request in an outage is delivered after); `packages/dispatchapi/tests/service/test_database_outage.py` [read]. No 100,000-job kill and resend on the cluster. | E.2 |
| 14 | Artifact unavailable or corrupt | built | `packages/artifactclient/tests/test_client.py:117,137` [read] (a flipped or truncated byte is corrupt, then lost), `test_faults_isolated.py` [read]; drill `object-store-down.md` [read] fired no alert. | A.1 |
| 15 | Compile out of memory | blocked | `packages/compile/tests/test_limits.py:251` [read] classifies exit 137 as `compile_oom` at T0, but a heavy-compile bundle runs out of hostcall fuel at 2.5 MiB of source first and ends `compile_failed` (`packages/compile/src/dsy_compile/heavy.py:18-22` [read]). No fixture reaches memory first. | A.2 |
| 16 | Package index outage | built | `compile_dependency_unavailable` is classified and retried as infrastructure (`packages/workflow/tests/test_failures.py`, `packages/compile/tests/test_build.py` [read]). No mirror-down injection. | A.2 |
| 17 | Cached wasm corrupt or missing | built | Hash verification at the cache lookup is built in `packages/artifactindex` and `packages/artifactclient` [plan]. No scripted corruption. | A.2 |
| 18 | Compile worker killed mid-build | built | A killed attempt re-runs from the start (the retry loop); no compile-pod kill exists [plan]. | A.2 |
| 19 | Compile stampede | built | One compile per bundle with a claim on its cache key (`packages/artifactindex/tests/test_claim.py`, `packages/workflow/tests/workflow/test_claim.py:115,206` [read]). No 100-job run counts compile executions. | A.2 |
| 20 | Malformed result block | running | N2 in `packages/acceptance/tests/` (`test_negatives.py` [read] holds `aggregate_parse_failed`) [plan]; the `fault` mode `bad_block` (`fault.py:87-96` [read]). | A.3 |
| 21 | Aggregate input lost | built | `ARTIFACT_LOST` after one re-fetch is covered at T1 (`packages/artifactclient/tests/test_aggregate.py`, `test_aggregate_store.py` [read]). No cluster script. | A.3 |
| 22 | Aggregate out of memory | blocked | `aggregate_oom` is classified at T0 [plan]; no heavy-result bundle exists and the kubelet setting is off (section 0.1). | A.3 |
| 23 | Aggregate worker killed mid-run | built | The retry loop re-runs the aggregate; no aggregate-pod kill exists [plan]. | A.3 |
| 24 | Bucket access by role | built | A forbidden credential is refused and never retried (`packages/artifactclient/tests/test_client.py:168`, `test_faults_isolated.py:118` [read]); no scripted write of a simulate pod into `dsy-components`. | A.4 |
| 25 | Worker rollout with open jobs | built | `packages/workflow/tests/versioning/test_versioning.py` and the harness rollout [plan]; `packages/admission/tests/drive/test_drive.py` restarts admission [read]. No cluster rollout with open jobs. | X.4 |
| 26 | Node loss | blocked | No node-loss helper [plan]. `ci` has one node per pool, and `soak` has two simulate nodes but every pool Deployment has one replica with a `Recreate` strategy (`deploy/workers/pool.star:131-132` [read]), so a lost node's pod can only move to the other node on `soak`. | X.5 |
| 27 | Flood | built | Caps and class order are tested in `packages/admission/tests/test_policy.py` [read]. No task-level queue-wait metric exists (admission wait and placement time do) [plan]. | X.2 |

Blocked by a gap, as the plan counted them: engine outage (3), compile OOM (15), aggregate OOM (22), memory in three shapes (11) and node loss (26).
The other two states: 2 running (8, 20) and 20 built.

### 1.2 Where the epic body is overtaken

| Epic body says | Landed code and contracts say | Spec follows |
| --- | --- | --- |
| Memory: "one escalation to a larger class if one exists, then the job parks" | Each pool has one memory class (`packages/workflow/src/dsy_workflow/placement.py:82-86` [read], `packages/placement/src/dsy_placement/policy.py:10` [read]), so there is no larger class and two OOMs in a row park the job | The landed code: the scenario asserts the park after the retries |
| Exit 137 classified `oom_killed` | Under the kubelet default the worker dies with its child and the workflow sees `heartbeat_timeout` | The `oom_kill` answer: the kubelet setting through a revisit of #2 |
| Worker restart: "final heartbeat flushed" | None by design (decision D10 of the workers spec); #18's K.4 adds one for checkpointed tasks | The scenario asserts a short task reruns from its start and a checkpointed task takes #18's final checkpoint (lane C) |
| Engine outage: "the heartbeat-timeout alert fires" | `DsyHeartbeatTimeoutStorm` needs more than 5 timeouts per queue in 15 minutes (`deploy/obs/prometheus/rules/pools.yaml:23-24` [read]), and `ci` holds one task per pool | The scenario asserts the timeout count and records whether the alert fired; a missing alert is a not-held revisit |
| Engine outage: "measured 6 of 6" | No source in this repository | Not asserted; the first run measures it |
| Crash windows are "injected in #24" | #24 raises exceptions at 5 submit steps and admission raises one after its claim, all at T1; no window is hit by a real process kill | The `pause_point` answer: lane I's kill wrapper |
| Compile OOM: a "heavy-compile bundle that exceeds the compile pod limit" | Hostcall fuel runs out at 2.5 MiB of source first (`packages/compile/src/dsy_compile/heavy.py:18-22` [read]), a `compile_failed` | A.2 builds a fixture that reaches memory before fuel |
| Node loss: "pods rescheduled" | `ci` has one node per pool; `soak` has two simulate nodes, every pool runs one pod | The scenario runs on `soak` and expects the simulate pod on the second node |
| Flood: "queue wait is recorded" | No task-level queue-wait metric; admission wait and placement time exist | X.2 records those two and does not add a metric |
| "Checkpoint specific scenarios are owned by #18 and run with this library" | #18 builds its six scenarios with plain `kubectl` and hands them to #15 ([#18 spec, section 5](22-checkpoint-resume.md#5-order-stubs-and-spikes)) | Lane C moves them onto the library |
| Open questions: pause point, hard bounds, CI | Settled in section 0 | Section 0 |

## 2. Interfaces

### Consumes (each pinned to a version)

Open `revisit` child issues of earlier epics that block this epic's lanes are listed here too.
The `revisit` child of #2 is [#1006](https://github.com/AndoNorth/disyard/issues/1006).

| From | What | Pinned at | Stub used until it exists |
| --- | --- | --- | --- |
| #2 `deploy/`, `just up`, `scripts/cluster/lock.sh`, `packages/clusterkit` | the cluster, presets `ci` and `soak`, the cluster lock, the pool nodes | preset contract version 5 | none, exists |
| **#2 revisit child [#1006](https://github.com/AndoNorth/disyard/issues/1006)** | `singleProcessOOMKill` on the three pool nodes, so a task that passes its limit is killed alone | the child issue, to be merged before X.3, A.2 and A.3 run their OOM scenarios | none: those scenarios record `not_reachable` until it merges |
| #6 `contracts/temporal`, `contracts/activity` | timeouts, retry policies, failure classes, the status query | the versions on `main` at the pin | none, exists |
| #9 `contracts/temporal/pools.yaml`, #2 `deploy/presets/slots/ci.yaml` | `heartbeat_s` 60, `schedule_to_start_s` 1,800; the pool slot counts (which live in the slots file, not in `pools.yaml`) that the flood and stampede formulas read | on `main` | none, exists |
| #7 `contracts/broker`, `packages/broker` | the delivery limit, DLQ reason codes, confirms, replay | on `main` | none, exists |
| #4 `contracts/events` | event types and major versions for the poison cases | on `main` | none, exists |
| #3 `contracts/state`, `contracts/store` | per-bucket credentials for the access scenario, the job and outbox rows | on `main` | none, exists |
| #12 `contracts/artifact`, `packages/artifactclient`, `packages/artifactindex` | hash verification, `ARTIFACT_LOST`, the compile claim | on `main` | none, exists |
| #11 `packages/workloads`, `packages/compile`, `packages/aggregate` | the `fault` modes (`exit_nonzero`, `trap`, `memory_cap`, `memory_kill`, `hang`, `slow_start`, `fail_late`, `bad_block`), the compile and aggregate exit classes | on `main` | none, exists |
| #13 `contracts/instrumentation`, `deploy/obs/**` | DLQ depth, attempts, alert rules, Grafana, Prometheus, Tempo | on `main` | none, exists |
| #14 `dsy-load`, `contracts/load` | submit, cancel, pause, resume, terminate, poison submit | load contract version 1 | none, exists |
| #24 `contracts/api`, `packages/dispatchapi` | submit and control routes, the 100,000-job call | on `main` | none, exists |
| #17 `packages/acceptance`, `scripts/e2e.sh`, `just/acceptance.just` | the harness, the two e2e scenarios (N2, N4), the recipe module | on `main` | none, exists |
| #8 `packages/admission` | the crash windows after the claim, the circuit breaker, live-job recovery | on `main` | none, exists |
| #10 `packages/worker` | crash versus graceful shutdown, `PR_SET_PDEATHSIG`, exit classes | on `main` | none, exists |
| #18 `contracts/checkpoint`, `just checkpoint-e2e`, `dsy_acceptance.checkpoint` | the six scenario ids, the kubectl helper, `paced_sim` (lane C only) | checkpoint contract version 1, once lane 0 of #18 merges | none for lanes 0 to A; lane C waits for #18 to close |
| `docs/runbooks/drills/` | the 10 manual drills | on `main` | none, exists |

No `revisit` child of #24 or #8 is consumed, because the `pause_point` answer adds no pause point to the product.

### Produces (each pinned precisely)

| To | What | Where it lives (path) | Shape (schema file, signature, exit codes, key names) | Version |
| --- | --- | --- | --- | --- |
| #15 lanes, #16 | the scenario contract: catalogue and run record | `contracts/scenario/`: `README.md`, `VERSION`, `check.sh`, `catalogue.schema.json`, `record.schema.json`, `catalogue.yaml`, vectors | a catalogue entry has `id`, `scenario` (one of the 27 names of section 1.1), `injection` (`{tool, target, action}`), `trigger` (an observed state, never a duration), `expected` (a list of outcomes), `invariants` (a subset of `no_job_lost`, `no_job_doubled`, `caps_hold`, `outputs_per_attempt`, `every_admitted_task_ran`, `ckpt_loss_within_interval`), `bound` (`{formula, inputs}`; an input is `{kind: contract, path, key}`, whose key must exist, or `{kind: estimate, value, source}`, a literal that the record flags `estimate: true`), `promise` (true for the cancel and replacement promises; it changes only the report's wording and never fails a run), `preset` (`ci` or `soak`), `tier` (`T1` or `T2`), `obs` (true when the stack must be on), `test` (the pytest node id, or the existing e2e test it wraps); a record has `id`, `expected`, `observed`, `verdict` (`pass`, `fail`, `not_reachable`), `invariants` (a map to booleans), `durations` (`{recovery_s, total_s}`), `bound` (`{value_s, inputs, over}`), `trace_url`, `dashboard_url`, `preset`, `host`, `sha`, `rehearsal`; `check.sh <file> [--as catalogue\|record]` exits 0, 1 with `reason: <code>: <path>: <detail>`, 2 usage | 1 |
| #15 lanes, #16, #18 | the injector library | `packages/faults/src/dsy_faults/`, with the interface `Cluster` (the methods a scenario calls: `delete_pod(selector, grace)`, `rollout_restart(deployment)`, `scale(deployment, replicas)`, `node_stop(node)`, `node_start(node)`, `wait_for(state, deadline_s)`, `alerts()`, `annotate(text)`) and a `FakeCluster` that follows it | one contract test file runs against `FakeCluster` in lane 0 and against the real `kubectl` and `docker` wrappers in lane I at T1, so the fake cannot drift | |
| #15 lanes | the T1 kill wrapper | `packages/faults/src/dsy_faults/kill.py` | `kill_at(process, observed)`: starts the service, waits for the observed effect, sends `SIGKILL`, restarts it, returns the effects it saw | |
| #16, the captain | the run record writer and report | `packages/faults/src/dsy_faults/{record,report}.py` | one JSON record per scenario run under the run folder, validated by `contracts/scenario/check.sh`; the report is Markdown with expected beside observed, the bound, `over` flags, and the trace and dashboard links | |
| the captain, #16 | the recipe | `just failures *args` over `scripts/failures.sh` in `just/failures.just` | `-k <id>` runs one catalogue id, and `-k <prefix>_` (a trailing underscore) every id with that prefix; a selector that matches nothing exits 2; exit 0 every selected scenario passed (a `not_reachable` is listed and does not fail), 1 a scenario failed or left a job open, 2 usage, 3 for the stub, 4 refused: no cluster, the stack off for an `obs` scenario, or the cluster lock not taken in time, 128 plus the signal's number for a run stopped by SIGINT, SIGTERM or SIGHUP; after each scenario's test, however it ended, every batch it submitted is cancelled until none of its jobs is open | |
| the captain, #16, #17 | the guarantees document | `docs/guarantees.md` | each of the four guarantees traced to catalogue ids, each `not held` or `not reachable` item with its revisit link, the 10 drills linked to their scenarios where one exists | |
| operators, #2 | the engine maintenance procedure | `docs/runbooks/engine-maintenance.md` | the steps to take Temporal, the app database or the Temporal database down on purpose, what the platform does for an outage shorter and longer than the 60 s heartbeat timeout, and how to confirm recovery | |
| #16 | the catalogue and library as the soak's disruption source | `contracts/scenario/catalogue.yaml`, `packages/faults` | #16 pins `contracts/scenario` v1 and the `Cluster` interface | |

## 3. Lanes

| Lane | Worker count | Owns (path globs, exclusive) | Issues | Needs |
| --- | --- | --- | --- | --- |
| 0 | 1 | `contracts/scenario/**`; `packages/faults/pyproject.toml`, `packages/faults/src/dsy_faults/{__init__,cluster,fake,errors,kube,docker,scenario,bounds,contract,gen,testing}.py` (`kube.py` and `docker.py` are stubs that lane I replaces, and `testing.py` holds `ClusterContract` for lane I to subclass), `packages/faults/README.md`, `packages/faults/tests/{test_scenario_contract,test_cluster_contract}.py`, `packages/acceptance/src/dsy_acceptance/failures/__init__.py`, `packages/acceptance/tests/failures/conftest.py`, `packages/acceptance/tests/{test_failures_stub,test_lock_exit,test_wheel}.py` (the stub, its lock row and the dependency set), `docs/dev-setup.md` and `docs/acceptance-ladder.md` for the recipe and tier rows, `docs/glossary.md` for the new rows, `docs/delivery/epics/23-failure-scenarios-evidence/**` as the exit test's folder; `just/failures.just`, the `import` line of the root `justfile`; `scripts/failures.sh` (stub); the `failure` marker of the root `pyproject.toml`, the `failure` tier of `scripts/lib/tiers.sh` with `scripts/tiers.test.sh`, and the `dsy-faults` dependency and workspace source; the glossary rows; the row in `docs/contracts.md`, `docs/architecture/15-contracts.drawio` and its export | 0.1, 0.2, 0.3 | the spec merged |
| I | 1 | `packages/faults/src/dsy_faults/{kube,docker,wait,alerts,annotate,kill}.py`, `packages/faults/tests/{test_kube,test_docker,test_wait,test_alerts,test_annotate,test_kill}.py`, and after 0.2 merges the real-wrapper subclasses and the owner test of `packages/faults/tests/test_cluster_contract.py` | I.1, I.2, I.3 | 0 |
| R | 1 | `packages/faults/src/dsy_faults/{record,report}.py` and their tests; the replacement of `scripts/failures.sh` and the recipe lines of `just/failures.just`, and the removal of `packages/acceptance/tests/test_failures_stub.py`; `docs/guarantees.md`, `scripts/check-guarantees.sh` and its test; `docs/runbooks/engine-maintenance.md` and its index line in `docs/runbooks/README.md` | R.1, R.2 | 0; I.2 for R.1's annotations; R.2 needs only 0.3 |
| X | 1 | `packages/acceptance/src/dsy_acceptance/failures/execution/**`, `packages/acceptance/tests/failures/execution/**` | X.1, X.2, X.3, X.4, X.5 | 0, I, R.1; the `oom_kill` revisit for X.3's OOM shape |
| E | 1 | `packages/acceptance/src/dsy_acceptance/failures/engines/**`, `packages/acceptance/tests/failures/engines/**` | E.1, E.2 | 0, I, R.1; R.2 for the maintenance procedure |
| N | 1 | `packages/acceptance/src/dsy_acceptance/failures/intake/**`, `packages/acceptance/tests/failures/intake/**` | N.1, N.2, N.3, N.4 | 0, I (I.3 for N.1, N.2, N.3 and N.4's observed-state waits), R.1 |
| A | 1 | `packages/acceptance/src/dsy_acceptance/failures/artifacts/**` including its fixtures (`heavy_compile`, `heavy_result`), `packages/acceptance/tests/failures/artifacts/**` | A.1, A.2, A.3, A.4 | 0, I, R.1; the `oom_kill` revisit for the OOM scenarios of A.2 and A.3 |
| C | 1 | `packages/acceptance/src/dsy_acceptance/failures/checkpoint/**`, `packages/acceptance/tests/failures/checkpoint/**`, and for C.1 only the body of the kubectl helper in `packages/acceptance/src/dsy_acceptance/checkpoint/**` that #18's lane E wrote | C.1, C.2 | #18 closed; 0, I, R |

Shared-file rules:
- `justfile` is touched once, by lane 0, to add `import 'just/failures.just'` (`method.md:83`); no lane edits it again. `just/acceptance.just` and `just/cluster.just` are not touched.
- `packages/acceptance/pyproject.toml` and the root `pyproject.toml` are touched once, by lane 0, to register the `failure` marker (root) and add the `dsy-faults` dependency and source; a slot count in a bound is read from `nodes[role=simulate].count` of `deploy/presets/ci.yaml`; `uv.lock` is rerun with `uv lock` after a rebase and never resolved by hand, and a dependency lands in the PR that needs it.
- `packages/faults` is split by file: lane 0 owns the interface and the fake, I the real wrappers, R the record and report; a file is edited only by the lane in the table, and the package `pyproject.toml` stays with lane 0.
- `contracts/scenario/catalogue.yaml` is written once by 0.1 with every id of issue 0.1 ([#1007](https://github.com/AndoNorth/disyard/issues/1007)); after the pin a scenario lane that finds a wrong field opens a `contract-change` PR touching `contracts/scenario/` only, with a comment that lists the consumer issues (`method.md:62`). A lane never edits the catalogue inside a feature PR.
- `docs/runbooks/alerts.md` belongs to #13 and is not edited; an alert that is missing or late is a `revisit` issue of #13, and the guarantees document records it.
- `docs/runbooks/drills/**` is not edited; the guarantees document links the drills.
- `deploy/**` is not edited by any lane. The kubelet setting is the `revisit` child of #2, and any deploy change a scenario needs is a `revisit` issue of the owning epic.
- Nothing in this epic touches the paths #18 owns: `contracts/checkpoint/**`, `packages/acceptance/src/dsy_acceptance/checkpoint/**` (except lane C's C.1 after #18 closes), `packages/worker/**`, `packages/workflow/**`, `packages/workloads/**`, `scripts/checkpoint-e2e.sh` and `just/acceptance.just` (checked against the [#18 lane table](22-checkpoint-resume.md#3-lanes); the shared files are `docs/contracts.md`, `docs/architecture/15-contracts.drawio` and `uv.lock`, handled as section 0.1 says).

## 4. Issues

The 25 lane issues are filed from the approved spec, labelled `epic:15`, `lane:<x>` and `tier:T<n>`, and are sub-issues of [#15](https://github.com/AndoNorth/disyard/issues/15), with the `revisit` child of #2 ([#1006](https://github.com/AndoNorth/disyard/issues/1006)).
Each issue holds its scope, owned paths, acceptance criteria and needs, in the [lane issue template](../../../.github/ISSUE_TEMPLATE/lane-issue.md), and the issue is the source of truth after filing.
Catalogue ids are `lowercase_with_underscores`, and the ids an issue writes are the ones 0.1 pins.
Done means, for every issue: `nix develop -c just pre-pr` green on the branch (or `just ci --checks` and the named shards when it asks for the full run), the output of the named tests pasted in the PR, the CI `check` job green, and nothing outside Owns and the shared files changed.
For every scenario issue, each scenario's acceptance line is one run of `nix develop -c just failures -k <id>` on a cluster the worker started, whose record file is attached, with the verdict, the bound and its inputs, and the `over` flag read from it.

| Issue | Title | Needs |
| --- | --- | --- |
| [#1007](https://github.com/AndoNorth/disyard/issues/1007) | 0.1 Contract `contracts/scenario` v1 and the catalogue | the spec merged |
| [#1008](https://github.com/AndoNorth/disyard/issues/1008) | 0.2 `packages/faults` skeleton, the `Cluster` interface and the fake | 0.1 |
| [#1009](https://github.com/AndoNorth/disyard/issues/1009) | 0.3 Recipe stub, marker, glossary and the contracts map | 0.2 |
| [#1010](https://github.com/AndoNorth/disyard/issues/1010) | I.1 The kubectl and docker injectors | lane 0 |
| [#1011](https://github.com/AndoNorth/disyard/issues/1011) | I.2 Waits on observed state, the alert reader and the annotations | I.1 |
| [#1012](https://github.com/AndoNorth/disyard/issues/1012) | I.3 The T1 kill wrapper, and the wraps of the harness restart and `dsy_clusterkit` | I.1 |
| [#1013](https://github.com/AndoNorth/disyard/issues/1013) | R.1 The record writer, the report and the recipe | 0.3, I.2 |
| [#1014](https://github.com/AndoNorth/disyard/issues/1014) | R.2 The guarantees document, its check and the engine maintenance procedure | 0.3 only |
| [#1015](https://github.com/AndoNorth/disyard/issues/1015) | X.1 Worker crash, restart and lost completion | lane 0, lane I, R.1 |
| [#1016](https://github.com/AndoNorth/disyard/issues/1016) | X.2 Scheduler restart and flood | lane 0, lane I, R.1 |
| [#1017](https://github.com/AndoNorth/disyard/issues/1017) | X.3 Memory, three shapes | lane 0, lane I, R.1, and the revisit [#1006](https://github.com/AndoNorth/disyard/issues/1006) for `memory_oom` |
| [#1018](https://github.com/AndoNorth/disyard/issues/1018) | X.4 Rollouts with open jobs | lane 0, lane I, R.1 |
| [#1019](https://github.com/AndoNorth/disyard/issues/1019) | X.5 Node loss on `soak` | lane 0, lane I, R.1 |
| [#1020](https://github.com/AndoNorth/disyard/issues/1020) | E.1 Engine outage | lane 0, lane I, R.1, R.2 |
| [#1021](https://github.com/AndoNorth/disyard/issues/1021) | E.2 Control during an outage, and the API killed during a 100,000-job call | lane 0, lane I, R.1 |
| [#1022](https://github.com/AndoNorth/disyard/issues/1022) | N.1 Broker restart and admission killed between start and ack | lane 0, lane I, R.1 |
| [#1023](https://github.com/AndoNorth/disyard/issues/1023) | N.2 Poison: intake variants and the poison task | lane 0, lane I, R.1 |
| [#1024](https://github.com/AndoNorth/disyard/issues/1024) | N.3 The crash windows by a real kill | lane 0, lane I, R.1 |
| [#1025](https://github.com/AndoNorth/disyard/issues/1025) | N.4 Cancel and terminate, single and batch | lane 0, lane I, R.1 |
| [#1026](https://github.com/AndoNorth/disyard/issues/1026) | A.1 Object store down and a corrupt object | lane 0, lane I, R.1 |
| [#1027](https://github.com/AndoNorth/disyard/issues/1027) | A.2 The compile scenarios | lane 0, lane I, R.1, and the revisit #1006 for `compile_oom` |
| [#1028](https://github.com/AndoNorth/disyard/issues/1028) | A.3 The aggregate scenarios | lane 0, lane I, R.1, and the revisit #1006 for `aggregate_oom` |
| [#1029](https://github.com/AndoNorth/disyard/issues/1029) | A.4 Bucket access by role | lane 0, lane I, R.1 |
| [#1030](https://github.com/AndoNorth/disyard/issues/1030) | C.1 #18's scenarios through the library | #18 closed, lane 0, lane I, R.1 |
| [#1031](https://github.com/AndoNorth/disyard/issues/1031) | C.2 The checkpoint variants: engine outage, rollout, random kills and a changed state layout | C.1 |

## 5. Order, stubs and spikes

```
spec merged -> 0.1 -> 0.2 -> 0.3 -> I.1 -> I.2 -> I.3
                                 |            |-> R.1 -> (X, E, N, A scenario issues)
                                 |-> R.2 (needs 0.3 only)
                                 #18 closed -> C.1 -> C.2
exit test after all of the above
```

- Lane 0 merges first and alone (`method.md:57`): 0.1, 0.2 and 0.3 merge in order, and every other lane starts after 0.3.
- Within a lane issues merge in the order shown, and across lanes any order works, except where an issue names a `Needs`.
- The scenario lanes X, E, N and A start when 0, lane I and R.1 are merged, because each acceptance line runs `just failures -k <id>` and reads a record; they do not wait for R.2. Lane I and R.1 merge in about the first 3 days, and the scenario lanes write their T0 logic against `FakeCluster` meanwhile.
- The overlap with #18 (the answer of section 0.1) is a fourth overlap beyond the three `method.md` allows, with the reason stated here: lanes I to A share no file with #18 and lane 0 shares only the files named in section 0.1 (section 3), lane 0 is contracts and stubs, and lane C is the only lane that needs #18 closed.
  The cluster is single-owner, so scenario runs of #15 and the T2 runs of #18 share `/tmp/dsy-cluster.lock` and queue.
- Stubs, each with a conformance test that runs against the stub and against the real thing:
  - `FakeCluster` (0.2) fakes the kubectl and docker wrappers; `packages/faults/tests/test_cluster_contract.py` runs against it in lane 0 and against the real wrappers at T1 in I.1, so the fake cannot drift. Scenario lanes use the fake for their T0 logic.
  - `scripts/failures.sh` (0.3) exits 3 with the owner named; R.1 replaces it and removes its test.
  - `KubeCluster` and `DockerCluster` (0.2) raise `NotImplementedError` with the owner named in the exit message; I.1 replaces them.
- Spikes: none gate a lane. The measurement of how long a node loss takes on `soak`, and whether a heavy fixture reaches its OOM on `ci`, are ordinary acceptance criteria of X.5, A.2 and A.3 and not spikes.
- Revisit issues filed with the lane issues: [#1006](https://github.com/AndoNorth/disyard/issues/1006), the child of #2 for `singleProcessOOMKill` (blocks the OOM scenarios of X.3, A.2 and A.3), listed under Consumes. A `revisit` issue for a broken invariant is filed by the run that finds it and holds #15's close.
- What #15 takes from #18 (the [#18 spec, section 5](22-checkpoint-resume.md#5-order-stubs-and-spikes)): the six scenario ids (`worker_kill`, `fail_at_97_patch_resume`, `corrupt_head_fallback`, `format_refused`, `compressed_30d` and the graceful-delete variant of `worker_kill`, here `ckpt_*`), its E.1 kubectl helper, and the four variants it does not build (an engine outage, a rollout, random kills, a changed state layout under load): lane C.
  What #15 leaves to #16, which takes spec file 24: `paced_sim` as the soak's guest, the upload times, the 60-hour job and the store's expiry, and the disruption timetable over this epic's `Cluster` interface.
- Where the plan said otherwise, the changes are in section 0.2 (lane C migrates the helper) and section 1.1 (the state counts are carried from the plan and rechecked).

## 6. Test delta

| Test | Tier | Added by | Notes |
| --- | --- | --- | --- |
| scenario contract loader, vectors and bound inputs | T0 | 0.1 | fails when a vector breaks or a bound names a key that moved |
| `Cluster` contract against the fake and the real wrappers | T0, T1 | 0.2, I.1 | one test, two runs |
| the kubectl and docker injectors | T1 | I.1 | a throwaway kind cluster |
| waits, alert reader, annotations | T0, T1 | I.2 | the no-sleep scan reads the AST |
| the kill wrapper | T1 | I.3 | a real `SIGKILL`, exit status 9 |
| record writer and report | T0 | R.1 | a worked example from the contracts |
| guarantees check | T0 | R.2 | `scripts/check-guarantees.test.sh` |
| the 9 crash windows by a real kill | T1 | N.3 | replaces the raised exceptions as the proof, which stay |
| the scenarios | T2 | X, E, N, A, C | marker `failure`, tier row in `scripts/lib/tiers.sh` |

New helper scripts: `scripts/failures.sh`, `scripts/check-guarantees.sh`, `contracts/scenario/check.sh`; no other script.
Tier and shard: the T2 scenarios need the cluster and are outside the unit and integration tiers; `packages/faults` sits in a shard (`scripts/ci-shards.sh`), and the issues name a shard move only if the package adds more than 30 s [estimate].
Left untested, and why: network partition and latency chaos (excluded by the epic), a CI run of the scenarios (section 0.1, where), a node loss on preset `ci` (one node per pool), the alert for a short outage (it cannot fire at the real timeouts), and #16's soak criteria.
Mutation efficacy: the bound formula of 0.1 and the verdict rule of R.1 are the two places where a wrong number would make a result look right; the weekly pilot of #695 can target them, and the PR of each names the one mutant its test is written to kill.

## 7. Exit test

Run on a clean export of `main`, on a deployed `ci` cluster and then a `soak` cluster, by a worker who did not write the lanes (`method.md:68`).
Each step names its command, its expected result and its evidence file under the PR or `docs/delivery/epics/23-failure-scenarios-evidence/` [proposal].
The scenario steps are the lanes' own tests, so the exit test runs the whole catalogue on the export.

| # | Command | Expected | Evidence |
| --- | --- | --- | --- |
| 1 | `nix develop -c contracts/scenario/check.sh contracts/scenario/catalogue.yaml --as catalogue`, `scripts/check-contracts-map.sh` and `scripts/export-diagrams.sh --check` | the catalogue valid, the map and diagrams clean | the output blocks |
| 2 | `nix develop -c scripts/check-guarantees.sh` and `scripts/check-links.sh` | exit 0, every id in the guarantees document exists | the output |
| 3 | `nix develop -c just up`, then `nix develop -c just failures` on preset `ci` with the observability stack on | every catalogue id except `node_loss` and the `ckpt_` ids that need #18 passes or is `not_reachable`; none `fail`; about 5 h [estimate] | the run folder of records and the Markdown report |
| 4 | `nix develop -c just failures -k node_loss` on preset `soak` | `pass`; about 1 h with bring-up [estimate] | the record |
| 5 | `nix develop -c just failures -k ckpt_` | the six #18 ids and the four variants pass, after #18 closed | the records |
| 6 | the report of steps 3 to 5 | each flagged `over` and each `not_reachable` has a `revisit` link in `docs/guarantees.md`; no invariant false | the report and the guarantees document |
| 7 | `nix develop -c just pre-pr`, and `nix develop -c just ci --checks` | green | the `== unit tests:` and `== integration tests:` lines |

Steps 3 to 5 run under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1`, one at a time, on a cluster the worker started with `just up` and stops with `just nuke` afterwards.
The run is announced to the other lanes first, because it holds the cluster for hours (`scripts/e2e.sh` says the same of its loop).

## 8. Parallelism and cost

All figures are estimates.
- Phase 0: 1 worker (lane 0), about 1.5 days.
- Phase 1: lane I first, about 2 days; R, X, E, N and A then run in parallel, 5 workers, about 2 to 4 days each, and the cluster lock serialises their T2 runs.
- Phase 2: lane C after #18 closes, 1 worker, about 1 day plus a few hours of cluster time; then the exit test by a different worker, about 6 h on `ci` and 1 h on `soak`.
- Host constraints: the cluster is single-owner. A scenario run holds it for minutes to 30 minutes (the Pending-pod scenario), so six workers share one cluster and each T2 criterion is run once per issue before its PR. The preset `soak` is a separate bring-up and does not run at the same time as `ci`.
- Cost of a clean `ci` pass: 26 scenarios in about 5 h, of which the Pending-pod scenario is at least 30 minutes and each engine outage about 5 to 10 minutes of waiting for the long case (60 s timeout plus recovery) [estimate].
- Lane issues: 25 (0: 3, I: 3, R: 2, X: 5, E: 2, N: 4, A: 4, C: 2), plus the one `revisit` child of #2.

## 9. Closure

- Commit: the merge of the exit-test change on `main`.
- Exit test: steps 1 and 2 passed; step 3 ran the whole catalogue on `ci` with observability on, one id at a time with the open jobs cancelled between ids, because the intake scenarios leave jobs behind (the cause is filed as DISY-86); step 4 ran `node_loss` on `soak`, passing in 364.5 s against the corrected bound of 455 s; step 5 ran the eleven `ckpt_` ids, all passing; step 6 is the tables of [the guarantees document](../../guarantees.md#not-held-or-not-reachable); step 7 is in the pull request. The records are summarised in [23-failure-scenarios-evidence](23-failure-scenarios-evidence/README.md).
- What was learned and what moved: all 63 ids have a record, 59 pass and 4 are `not_reachable` (`node_loss` counted once, as its `soak` pass), none failed and no invariant is false. Eight passes ran over their bound and one more (`node_loss`) ran over its first estimate; each has a `revisit` issue, listed in the guarantees document. The first estimate of `node_grace_s`, 40 s, left out the 300 s not-ready and unreachable tolerations that the API server's DefaultTolerationSeconds admission plugin adds to every pod, so `node_loss` was bounded at 155 s and takes 365 s. Its 40 s node-monitor grace was the default before Kubernetes 1.32, and the cluster's v1.35 waits 50 s, so the catalogue now holds 350 s and bounds `node_loss` at 465 s. The `crash_window_*` scenarios submitted 1,050 jobs at a platform rate of about 0.2 jobs per second, so they could not end in their window (fixed by sizing them to cancel once each job has its workflow). A scenario run in sequence can leave state that fails its neighbour: a corrupt object store after `store_down`, and dead letters after a poison run.
- Architecture note: refined if a guarantee changed a picture, and `scripts/export-diagrams.sh --check` clean.

Closure addenda, one dated line each, added after close when a `revisit` child issue is filed against this epic:
