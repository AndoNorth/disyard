# Epic #15: Failure scenarios and recovery - breakdown

Status: draft, all five of the captain's plan questions are settled in section 0; awaiting the captain's review of the spec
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
The revisit issue is a child of #2, labelled `revisit`, is filed with the lane issues and blocks X.3 and A.2 and A.3 (their OOM scenarios, not their other scenarios), and it is listed under Consumes.
The #2 spec gets a dated Closure addendum line when it is filed (`method.md`, revisiting a closed epic).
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
| 13 | Control during an outage | built | `packages/dispatchapi/tests/control/test_retrier.py:106` [read] (a request in an outage is delivered after); `packages/dispatchapi/tests/service/test_database_outage.py` [read]. No 100,000-job kill and resend on the cluster. | E.2 |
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
Numbers of the child issues are filled when the lane issues are filed (section 5).

| From | What | Pinned at | Stub used until it exists |
| --- | --- | --- | --- |
| #2 `deploy/`, `just up`, `scripts/cluster/lock.sh`, `packages/clusterkit` | the cluster, presets `ci` and `soak`, the cluster lock, the pool nodes | preset contract version 5 | none, exists |
| **#2 revisit child (to file)** | `singleProcessOOMKill` on the three pool nodes, so a task that passes its limit is killed alone | the child issue, to be merged before X.3, A.2 and A.3 run their OOM scenarios | none: those scenarios record `not_reachable` until it merges |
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
| #15 lanes, #16 | the scenario contract: catalogue and run record | `contracts/scenario/`: `README.md`, `VERSION`, `check.sh`, `catalogue.schema.json`, `record.schema.json`, `catalogue.yaml`, vectors | a catalogue entry has `id`, `scenario` (one of the 27 names of section 1.1), `injection` (`{tool, target, action}`), `trigger` (an observed state, never a duration), `expected` (a list of outcomes), `invariants` (a subset of `no_job_lost`, `no_job_doubled`, `caps_hold`, `outputs_per_attempt`, `every_admitted_task_ran`, `ckpt_loss_within_interval`), `bound` (`{formula, inputs}`; an input is `{kind: contract, path, key}`, whose key must exist, or `{kind: estimate, value, source}`, a literal that the record flags `estimate: true`), `promise` (true for the cancel and replacement promises; it changes only the report's wording and never fails a run), `preset` (`ci` or `soak`), `tier` (`T1` or `T2`), `obs` (true when the stack must be on), `test` (the pytest node id, or the existing e2e test it wraps); a record has `id`, `expected`, `observed`, `verdict` (`pass`, `fail`, `not_reachable`), `invariants` (a map to booleans), `durations` (`{recovery_s, total_s}`), `bound` (`{value_s, inputs, over}`), `trace_url`, `dashboard_url`, `preset`, `host`, `sha`, `rehearsal`; `check.sh <file> [--as catalogue\|record]` exits 0, 1 with `reason: <code>: <detail>`, 2 usage | 1 |
| #15 lanes, #16, #18 | the injector library | `packages/faults/src/dsy_faults/`, with the interface `Cluster` (the methods a scenario calls: `delete_pod(selector, grace)`, `rollout_restart(deployment)`, `scale(deployment, replicas)`, `node_stop(node)`, `node_start(node)`, `wait_for(state, deadline_s)`, `alerts()`, `annotate(text)`) and a `FakeCluster` that follows it | one contract test file runs against `FakeCluster` in lane 0 and against the real `kubectl` and `docker` wrappers in lane I at T1, so the fake cannot drift | |
| #15 lanes | the T1 kill wrapper | `packages/faults/src/dsy_faults/kill.py` | `kill_at(process, observed)`: starts the service, waits for the observed effect, sends `SIGKILL`, restarts it, returns the effects it saw | |
| #16, the captain | the run record writer and report | `packages/faults/src/dsy_faults/{record,report}.py` | one JSON record per scenario run under the run folder, validated by `contracts/scenario/check.sh`; the report is Markdown with expected beside observed, the bound, `over` flags, and the trace and dashboard links | |
| the captain, #16 | the recipe | `just failures *args` over `scripts/failures.sh` in `just/failures.just` | `-k <id>` runs one catalogue id, and `-k <prefix>_` (a trailing underscore) every id with that prefix; a selector that matches nothing exits 2; exit 0 every selected scenario passed (a `not_reachable` is listed and does not fail), 1 a scenario failed, 2 usage, 3 for the stub, 4 refused: no cluster, the stack off for an `obs` scenario, or the cluster lock not taken in time | |
| the captain, #16, #17 | the guarantees document | `docs/guarantees.md` | each of the four guarantees traced to catalogue ids, each `not held` or `not reachable` item with its revisit link, the 10 drills linked to their scenarios where one exists | |
| operators, #2 | the engine maintenance procedure | `docs/runbooks/engine-maintenance.md` | the steps to take Temporal, the app database or the Temporal database down on purpose, what the platform does for an outage shorter and longer than the 60 s heartbeat timeout, and how to confirm recovery | |
| #16 | the catalogue and library as the soak's disruption source | `contracts/scenario/catalogue.yaml`, `packages/faults` | #16 pins `contracts/scenario` v1 and the `Cluster` interface | |

## 3. Lanes

| Lane | Worker count | Owns (path globs, exclusive) | Issues | Needs |
| --- | --- | --- | --- | --- |
| 0 | 1 | `contracts/scenario/**`; `packages/faults/pyproject.toml`, `packages/faults/src/dsy_faults/{__init__,cluster,fake,errors}.py`, `packages/faults/tests/{test_scenario_contract,test_cluster_contract}.py`, `packages/acceptance/src/dsy_acceptance/failures/__init__.py`, `packages/acceptance/tests/failures/conftest.py`, `docs/glossary.md` for the new rows, `docs/delivery/epics/23-failure-scenarios-evidence/**` as the exit test's folder; `just/failures.just`, the `import` line of the root `justfile`; `scripts/failures.sh` (stub); the `failure` marker of `packages/acceptance/pyproject.toml` and its row in `scripts/lib/tiers.sh`; the glossary rows; the row in `docs/contracts.md`, `docs/architecture/15-contracts.drawio` and its export | 0.1, 0.2, 0.3 | the spec merged |
| I | 1 | `packages/faults/src/dsy_faults/{kube,docker,wait,alerts,annotate,kill}.py`, `packages/faults/tests/{test_kube,test_docker,test_wait,test_alerts,test_annotate,test_kill}.py` | I.1, I.2, I.3 | 0 |
| R | 1 | `packages/faults/src/dsy_faults/{record,report}.py` and their tests; the replacement of `scripts/failures.sh` and the recipe lines of `just/failures.just`; `docs/guarantees.md`, `scripts/check-guarantees.sh` and its test; `docs/runbooks/engine-maintenance.md` and its index line in `docs/runbooks/README.md` | R.1, R.2 | 0; I.2 for R.1's annotations; R.2 needs only 0.3 |
| X | 1 | `packages/acceptance/src/dsy_acceptance/failures/execution/**`, `packages/acceptance/tests/failures/execution/**` | X.1, X.2, X.3, X.4, X.5 | 0, I, R.1; the `oom_kill` revisit for X.3's OOM shape |
| E | 1 | `packages/acceptance/src/dsy_acceptance/failures/engines/**`, `packages/acceptance/tests/failures/engines/**` | E.1, E.2 | 0, I, R.1; R.2 for the maintenance procedure |
| N | 1 | `packages/acceptance/src/dsy_acceptance/failures/intake/**`, `packages/acceptance/tests/failures/intake/**` | N.1, N.2, N.3, N.4 | 0, I (I.3 for N.1, N.2, N.3 and N.4's observed-state waits), R.1 |
| A | 1 | `packages/acceptance/src/dsy_acceptance/failures/artifacts/**` including its fixtures (`heavy_compile`, `heavy_result`), `packages/acceptance/tests/failures/artifacts/**` | A.1, A.2, A.3, A.4 | 0, I, R.1; the `oom_kill` revisit for the OOM scenarios of A.2 and A.3 |
| C | 1 | `packages/acceptance/src/dsy_acceptance/failures/checkpoint/**`, `packages/acceptance/tests/failures/checkpoint/**`, and for C.1 only the body of the kubectl helper in `packages/acceptance/src/dsy_acceptance/checkpoint/**` that #18's lane E wrote | C.1, C.2 | #18 closed; 0, I, R |

Shared-file rules:
- `justfile` is touched once, by lane 0, to add `import 'just/failures.just'` (`method.md:83`); no lane edits it again. `just/acceptance.just` and `just/cluster.just` are not touched.
- `packages/acceptance/pyproject.toml` is touched once, by lane 0, to register the `failure` marker and add the `dsy-faults` dependency; `uv.lock` is rerun with `uv lock` after a rebase and never resolved by hand, and a dependency lands in the PR that needs it.
- `packages/faults` is split by file: lane 0 owns the interface and the fake, I the real wrappers, R the record and report; a file is edited only by the lane in the table, and the package `pyproject.toml` stays with lane 0.
- `contracts/scenario/catalogue.yaml` is written once by 0.1 with every id of section 4; after the pin a scenario lane that finds a wrong field opens a `contract-change` PR touching `contracts/scenario/` only, with a comment that lists the consumer issues (`method.md:62`). A lane never edits the catalogue inside a feature PR.
- `docs/runbooks/alerts.md` belongs to #13 and is not edited; an alert that is missing or late is a `revisit` issue of #13, and the guarantees document records it.
- `docs/runbooks/drills/**` is not edited; the guarantees document links the drills.
- `deploy/**` is not edited by any lane. The kubelet setting is the `revisit` child of #2, and any deploy change a scenario needs is a `revisit` issue of the owning epic.
- Nothing in this epic touches the paths #18 owns: `contracts/checkpoint/**`, `packages/acceptance/src/dsy_acceptance/checkpoint/**` (except lane C's C.1 after #18 closes), `packages/worker/**`, `packages/workflow/**`, `packages/workloads/**`, `scripts/checkpoint-e2e.sh` and `just/acceptance.just` (checked against the [#18 lane table](22-checkpoint-resume.md#3-lanes); the shared files are `docs/contracts.md`, `docs/architecture/15-contracts.drawio` and `uv.lock`, handled as section 0.1 says).

## 4. Issues

One block per issue, in the [lane issue template](../../../.github/ISSUE_TEMPLATE/lane-issue.md).
Replaced by `#NNN` links after filing.
Catalogue ids are `lowercase_with_underscores`, and the ids an issue writes are the ones 0.1 pins.
Done means, for every issue: `nix develop -c just pre-pr` green on the branch (or `just ci --checks` and the named shards when it asks for the full run), the output of the named tests pasted in the PR, the CI `check` job green, and nothing outside Owns and the shared files changed.
For every scenario issue, each scenario's acceptance line is one run of `nix develop -c just failures -k <id>` on a cluster the worker started, whose record file is attached, with the verdict, the bound and its inputs, and the `over` flag read from it.

### 0.1 Contract `contracts/scenario` v1 and the catalogue

- Scope: the empty `packages/faults` package (its `pyproject.toml` and `__init__`), so the contract test has a home, then the schemas, vectors and `check.sh` of section 2, and `catalogue.yaml` holding one entry for each catalogue id of this section: `worker_crash_hard`, `worker_crash_graceful`, `worker_restart`, `lost_completion`, `scheduler_restart`, `memory_unschedulable`, `memory_pending`, `memory_oom`, `flood`, `rollout_workflow_worker`, `rollout_pool_worker`, `node_loss`, `engine_temporal_short`, `engine_temporal_long`, `engine_appdb_short`, `engine_appdb_long`, `engine_tempdb_short`, `engine_tempdb_long`, `control_in_outage`, `api_killed_100k`, `broker_restart`, `intake_redelivery`, `crash_window_manifest`, `_links`, `_rows`, `_answer`, `_publish`, `_receipt`, `_claim`, `_start_ack` and `_grant`, `poison_message` (wraps N4), `poison_replay_terminal`, `poison_previous_major`, `poison_schema_invalid`, `poison_task`, `cancel_single`, `cancel_batch`, `terminate_single`, `terminate_batch`, `store_down`, `store_corrupt`, `compile_oom`, `compile_mirror_down`, `cached_wasm_corrupt`, `compile_killed`, `compile_stampede`, `malformed_block` (wraps N2), `aggregate_input_lost`, `aggregate_oom`, `aggregate_killed`, `bucket_write_role` and, for lane C, `ckpt_worker_kill`, `ckpt_worker_kill_graceful`, `ckpt_fail_at_97_patch_resume`, `ckpt_corrupt_head_fallback`, `ckpt_format_refused`, `ckpt_compressed_30d`, `ckpt_engine_outage`, `ckpt_rollout`, `ckpt_random_kills`, `ckpt_pause_resume`, `ckpt_state_layout_change` (about 62 entries [estimate]). Each entry names its injection, observed-state trigger, expected outcomes, invariants, preset, tier, bound formula with its contract inputs, and the lane issue that implements it. The README states the invariants, the verdicts and the rule that no bound is a typed number.
- Consumes: `contracts/temporal`, `contracts/activity` and `contracts/load` as named in section 2.
- Produces: `contracts/scenario` v1.
- Owns: the lane 0 row.
- Needs: the spec merged.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c contracts/scenario/check.sh contracts/scenario/catalogue.yaml --as catalogue` exits 0, and exits 1 with a `reason:` line for each invalid vector: a missing `trigger`, a `trigger` that is a duration, a `bound` input that names no contract key, an unknown invariant, an unknown scenario name (`packages/faults/tests/test_scenario_contract.py`).
  - [ ] the same command with `--as record` accepts every valid record vector and refuses a record with `verdict: pass` and a false invariant, and one with a `bound.value_s` but no `bound.inputs`.
  - [ ] a test reads every `bound.inputs` key from its contract file and fails when a key does not exist, so a formula cannot name a key that moved (`packages/faults/tests/test_scenario_contract.py`).
  - [ ] every one of the 27 scenario names of section 1.1 has at least one catalogue entry, and every entry names an owning issue of this section.

### 0.2 `packages/faults` skeleton, the `Cluster` interface and the fake

- Scope: the package, the `Cluster` protocol of section 2, a `FakeCluster` that records calls and applies them to an in-memory model of pods, nodes and deployments, and the contract test that every method is exercised and returns the same shapes against the fake; the real wrappers are not written, so `KubeCluster` and `DockerCluster` raise `NotImplementedError` with the owner named in the exit message.
- Consumes: 0.1 for the record and bound types.
- Produces: the interface and the fake.
- Owns: the lane 0 row.
- Needs: 0.1.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/faults/tests/test_cluster_contract.py` passes against `FakeCluster`, with a test per method that `delete_pod` of a missing pod raises the typed `NotFound` and `wait_for` past its deadline raises the typed `DeadlineExceeded` carrying the last state, so a fake that swallows either fails.
  - [ ] the same test runs against the real wrappers in lane I (`-m integration` there) and passes unchanged, so the fake cannot drift (section 5).
  - [ ] `nix develop -c uv run --frozen python -c "import dsy_faults"` imports with no cluster and no docker.

### 0.3 Recipe stub, marker, glossary and the contracts map

- Scope: `scripts/failures.sh` as a stub that exits 3 with `not implemented: owned by lane R` and takes the cluster lock first like `scripts/e2e.sh`, `just/failures.just` with the recipe `failures *args`, the root `justfile` import line, the `failure` marker and its tier row, the glossary rows for catalogue, scenario record, injector and guarantee (separating the scenario of `contracts/load`), the row in `docs/contracts.md` and the diagram `docs/architecture/15-contracts.drawio` with its export.
- Consumes: 0.1, 0.2.
- Produces: the stub and the map row.
- Owns: the lane 0 row.
- Needs: 0.2.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c just failures` exits 3 with `not implemented: owned by lane R`, and `nix develop -c scripts/tiers.test.sh` passes with the new marker.
  - [ ] `nix develop -c scripts/check-contracts-map.sh` passes with the new row, and `nix develop -c scripts/export-diagrams.sh --check` is clean.
  - [ ] a test that runs the stub with the cluster lock held by another process shows exit 4 and no traceback.

### I.1 The kubectl and docker injectors

- Scope: `KubeCluster` (pod delete with a grace period or `--grace-period=0 --force`, rollout restart, scale to zero and back) and `DockerCluster` (stop and start of one kind node, and of the mirror), each refusing a cluster it did not start (`method.md`, lane isolation, rule 5) and taking no action without the cluster lock held.
- Consumes: 0.2, `packages/clusterkit`.
- Produces: the real implementations of the `Cluster` methods.
- Owns: the I row.
- Needs: 0.2.
- Tier: T0 for the argument builders; the tests against real wrappers need a cluster or docker nodes and carry the `failure` marker (T2, on demand), never `integration`, so hosted CI does not run them.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/faults/tests/test_cluster_contract.py packages/faults/tests/test_kube.py -m failure` shows the same contract passing against the real wrappers (`-m failure`, on a cluster the worker started), and a hard pod delete producing a replacement with a new UID.
  - [ ] `test_docker.py` stops and starts one node container and shows its pods Ready again, and refuses a container without the cluster's label.
  - [ ] a call without the lock exits with the typed `LockNotHeld` and runs no command.

### I.2 Waits on observed state, the alert reader and the annotations

- Scope: `wait_for` on the status API, the events, `temporal workflow describe` and Prometheus, each with the deadline that the catalogue entry derives and no sleep; an alert reader of Prometheus's `ALERTS` that returns each firing alert with its start; Grafana annotations for a run (the scenario id and the verdict) and for each disruption (the injection and its end), through the Grafana HTTP API with the credentials `just up` provides.
- Consumes: 0.1, 0.2; `deploy/obs/**` for the endpoints.
- Produces: `wait`, `alerts` and `annotate` modules.
- Owns: the I row.
- Needs: I.1.
- Tier: T0 for the logic; the live reads carry the `failure` marker (T2, on demand).
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/faults/tests/test_wait.py` shows a wait that is satisfied returning at once, one that is not satisfied raising `DeadlineExceeded` with the last state, and a test that fails if the module imports `time.sleep` for a wait (a scan of the module's AST, not of its text).
  - [ ] `test_alerts.py` reads the `DsyWatchdog` alert on a live stack and an empty list when Prometheus is down, and the reader reports the cause.
  - [ ] `test_annotate.py` writes one annotation and reads it back with its tags on the Grafana of `just up`; the annotation is removed after the test.

### I.3 The T1 kill wrapper, and the wraps of the harness restart and `dsy_clusterkit`

- Scope: `kill_at(process, observed)` of section 2, which starts a real service process through `dsy_itest`, waits for the observed effect, sends `SIGKILL`, restarts it and returns what it saw; and thin wrappers that let the existing harness restart (the T1 durability harness) and the container stop and pause of `dsy_clusterkit` and `dsy_itest` be called through the `Cluster` interface, without editing those packages.
- Consumes: I.1, `packages/itest`, `packages/clusterkit`.
- Produces: `kill.py` and the wrappers.
- Owns: the I row.
- Needs: I.1.
- Tier: T1.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/faults/tests/test_kill.py -m integration` shows a child process receiving `SIGKILL` (its exit status is signal 9, not an exception) after a named effect appeared, and the restarted child serving.
  - [ ] a negative case in the same file shows `kill_at` raising `ObservedStateNeverReached` when the effect never appears within its deadline, rather than killing anyway.
  - [ ] no file under `packages/itest/**` or `packages/clusterkit/**` is edited, shown by the PR's file list.

### R.1 The record writer, the report and the recipe

- Scope: `record.py` writes one record per run, validated by `contracts/scenario/check.sh`, with the sha, the host and the preset read from the environment; `report.py` renders the Markdown report (expected beside observed, the bound and its inputs, `over` flags, the links); `scripts/failures.sh` replaces the stub (lock rule, `/readyz` check, `-k`, exit codes of section 2), and a run marks its start and end on Grafana through I.2.
- Consumes: 0.1, I.2.
- Produces: the records, the report and the working recipe.
- Owns: the R row.
- Needs: 0.3, I.2.
- Tier: T0 for the writer and the report, T2 for the recipe.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/faults/tests/test_record.py packages/faults/tests/test_report.py` shows a record written from a real worked example (a recovery of 103 s against a bound of 115 s derived from the contract inputs, not typed) passing the check, a recovery of 140 s marked `over` while the verdict stays `pass`, and a broken invariant forcing `fail`.
  - [ ] the report is refused for a record with `rehearsal: true`, with a message that names it.
  - [ ] `nix develop -c just failures` with no cluster exits 4 and names the endpoint, with no traceback, and `nix develop -c just failures -k nothing_here` exits 2.

### R.2 The guarantees document, its check and the engine maintenance procedure

- Scope: `docs/guarantees.md` tracing the four guarantees to catalogue ids with the drills linked, with each `not held` or `not_reachable` item carrying its revisit link; `scripts/check-guarantees.sh` that fails when an id named in the document is not in `contracts/scenario/catalogue.yaml`, when a guarantee names no id, or, with `--final`, when a catalogue id has no test; `docs/runbooks/engine-maintenance.md` (the procedure of section 2) with an index line in `docs/runbooks/README.md`.
- Consumes: 0.1, the scenarios as they land.
- Produces: the guarantees document, the check and the runbook.
- Owns: the R row.
- Needs: 0.3 only. `scripts/check-guarantees.sh` fails on a catalogue id with no test only with `--final`, which the exit test runs; without it, an id whose test has not landed is printed as `pending` and does not fail, so R.2 can merge before the scenario lanes.
- Tier: T0; the runbook's steps are run once by E.1.
- Acceptance criteria:
  - [ ] `nix develop -c scripts/check-guarantees.sh` exits 0 (printing `pending` ids), `scripts/check-guarantees.sh --final` is run by the exit test, and a test (`scripts/check-guarantees.test.sh`) shows it exiting 1 and naming the id for a document that names an id the catalogue lacks.
  - [ ] each of the four guarantees names at least one id, and each of the 10 drills in `docs/runbooks/drills/README.md` is linked from the id of the scenario it observes where one exists, and listed as `no scenario` otherwise (pool worker down, admission down, state exporter, telemetry collector and Prometheus down are #13's drills).
  - [ ] `nix develop -c scripts/check-links.sh` passes.

### X.1 Worker crash, restart and lost completion

- Scope: `worker_crash_hard` (force delete the pod while an attempt runs), `worker_crash_graceful`, `worker_restart` (rollout restart, `SIGTERM`) and `lost_completion` (kill after the task finished and before it reports, by observing the output object and then the delete, with no test-only hook). Asserts a replacement attempt after the heartbeat timeout, no orphan child, the old attempt fenced when it next heartbeats, outputs scoped per attempt, and the first accepted completion winning.
- Consumes: I.1, I.2, R.1.
- Produces: the catalogue ids above, as tests.
- Owns: the X row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k worker_crash_hard` records `pass` with the recovery time and its derived bound; a recovery over the bound is flagged `over` and does not fail.
  - [ ] `-k worker_crash_graceful` shows the attempt ended `worker_shutdown` and a replacement attempt, and `-k worker_crash_hard` shows the old attempt fenced when it next heartbeats (its completion refused).
  - [ ] `-k worker_restart` shows the attempt ended `worker_shutdown` and the task rerun from its start on the replacement pod, with no process of the old child group left on the node.
  - [ ] `-k lost_completion` first asserts the output object exists and no completion was recorded, then kills; it shows the output object of the first attempt present, a second attempt after the timeout, one accepted completion and the job `succeeded` once.

### X.2 Scheduler restart and flood

- Scope: `scheduler_restart` (delete the placement pod in `dsy-control`; one retried placement call, decisions already in workflow history not asked again) and `flood` (submit far more tasks than the pools run, observe that every admitted task eventually runs in FIFO order within its queue, the live-job caps never exceed their limit, and record the admission wait and the placement time).
- Consumes: I.1, R.1, `dsy-load` for the submit.
- Produces: the ids above.
- Owns: the X row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k scheduler_restart` records `pass`, with the number of placement calls after the restart and the history unchanged for decisions already made.
  - [ ] `-k flood` records the cap, its largest observed value (never above the cap, read from the status), the number of admitted tasks and the number that ran, with the two waits it can read, and records the task-level wait as absent rather than invented; `every_admitted_task_ran` (ran equals admitted) is asserted and fails the run.
  - [ ] the flood size is derived from the pool slots in `deploy/presets/slots/ci.yaml` and printed with it.

### X.3 Memory, three shapes

- Scope: `memory_unschedulable` (a task larger than any pool gets a typed non-retryable verdict at placement), `memory_pending` (a worker pod stuck Pending raises the schedule-to-start alert and a re-schedule, taking at least 30 minutes with the real timeouts), `memory_oom` (a `memory_kill` task passes its limit; with the kubelet setting on it ends `oom_killed` at once, and the job parks after the retries because each pool has one memory class).
- Consumes: I.1, R.1; the `oom_kill` revisit of #2 for the third shape.
- Produces: the ids above.
- Owns: the X row.
- Needs: 0, I, R.1; the revisit merged for `memory_oom`.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k memory_unschedulable` records the typed verdict with no attempt started.
  - [ ] `-k memory_pending` records the schedule-to-start timeout, the re-schedule with its doubled timeout (`contracts/temporal/pools.yaml` header [read]) and the alert if it fires, with a total of at least the `schedule_to_start_s` read from the contract.
  - [ ] `-k memory_oom` shows exit 137 typed `oom_killed` within the attempt and no `heartbeat_timeout`; before the revisit merges it records `not_reachable` with the observed `heartbeat_timeout`, and it never forges the kill.

### X.4 Rollouts with open jobs

- Scope: `rollout_workflow_worker` (deploy a new workflow-worker version while jobs are open: earlier jobs finish on old code, new jobs use new code, nothing wedges) and `rollout_pool_worker`.
- Consumes: I.1, R.1, the worker versioning of #6.
- Produces: the ids above.
- Owns: the X row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k rollout_workflow_worker` records the jobs opened before the rollout `succeeded` on the old build id and a job submitted after on the new one, read from the Temporal describe.
  - [ ] `-k rollout_pool_worker` shows a running task finishing or retrying per the graceful-shutdown rule and the replaced pods ready, with no job lost.
  - [ ] after each scenario the cluster is back to one ready pod per deployment, shown by the record's cleanup field.

### X.5 Node loss on `soak`

- Scope: `node_loss` (`docker stop` one of the two simulate nodes on preset `soak`; the simulate pod moves to the other node, tasks retry, no job lost, then the node starts again). A run on `ci` records `not_reachable` because that preset has one node per pool.
- Consumes: I.1, R.1; `soak` brought up by `just up`.
- Produces: the id above.
- Owns: the X row.
- Needs: 0, I, R.1.
- Tier: T2 on `soak`.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k node_loss` on `soak` records `pass`: the pod Ready on the second node, the in-flight tasks retried, every submitted job terminal and none lost; the bound is derived from the heartbeat timeout, the node-not-ready grace and the pod start.
  - [ ] the same command on `ci` exits 0 with `not_reachable` named in the output.
  - [ ] the node is started again and the record shows both nodes Ready before the run ends.

### E.1 Engine outage

- Scope: Temporal, the app database and the Temporal database each stopped for a time shorter and longer than the 60 s heartbeat timeout (`engine_*_short`, `engine_*_long`); the outage lengths are derived as a fraction below and a multiple above that timeout. Asserts that healthy in-flight tasks are re-run as a new attempt only after the long outage, that nothing re-runs after the short one, that no job is lost or completed twice, that outputs are attempt-scoped, and records the heartbeat-timeout count and whether `DsyHeartbeatTimeoutStorm` fired. Runs the steps of the maintenance procedure.
- Consumes: I.1, I.2, R.1, R.2's procedure.
- Produces: the six ids above.
- Owns: the E row.
- Needs: 0, I, R.1; R.2 for the procedure.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k engine_temporal_long` records the timed-out attempts, a new attempt each, the job `succeeded` once and the invariants true; `-k engine_temporal_short` records zero re-runs.
  - [ ] the same two for `engine_appdb_*` and `engine_tempdb_*`, each recording the outage length and the bound with their inputs.
  - [ ] the record states the number of in-flight tasks that re-ran, measured and not asserted from the epic's "6 of 6".

### E.2 Control during an outage, and the API killed during a 100,000-job call

- Scope: `control_in_outage` (cancel and pause jobs while Temporal is down; the requests are delivered after recovery, no job lost or doubled, slots released only when the job is quiescent) and `api_killed_100k` (kill the dispatch API during a 100,000-job submit call, then resend: no job lost or doubled).
- Consumes: I.1, I.3's kill, R.1.
- Produces: the ids above.
- Owns: the E row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k control_in_outage` shows the control requests applied after Temporal returns and the accepted-jobs count equal before and after.
  - [ ] `-k api_killed_100k` shows the resend accepted with each job once, the count of accepted rows exactly 100,000, and no duplicate key; the elapsed times are recorded for #16.
  - [ ] pausing a running checkpointed task is not asserted here; it is `ckpt_pause_resume` in lane C.

### N.1 Broker restart and admission killed between start and ack

- Scope: `broker_restart` (delete the RabbitMQ pod; running jobs unaffected, an unconfirmed publish leaves the row unpublished and the reconciler republishes it, no job lost or duplicated) and `intake_redelivery` (kill admission between workflow start and ack, observed by the workflow existing and the message still held; the message is redelivered, the second start is a harmless repeat, one workflow exists).
- Consumes: I.1, I.3, R.1.
- Produces: the ids above.
- Owns: the N row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k broker_restart` records `pass` with the republished count and no duplicate job id.
  - [ ] `-k intake_redelivery` shows exactly one workflow for the job id and the broker queue empty after the ack.
  - [ ] the record of each carries the dashboard link of the DLQ and intake panels at the run's time window.

### N.2 Poison: intake variants and the poison task

- Scope: `poison_message` (a catalogue entry wrapping the existing N4 e2e test), `poison_replay_terminal` (replay of a job already terminal is a no-op), `poison_previous_major` and `poison_schema_invalid` (dead-lettered with `UNSUPPORTED_VERSION` or `MALFORMED`, the original message kept, the alert recorded, other jobs unaffected) and `poison_task` (a task that always fails ends the job `failed` with a typed reason after the drain, and is not a dead letter).
- Consumes: R.1, `packages/acceptance` N4, `contracts/events`, the `fault` modes.
- Produces: the ids above.
- Owns: the N row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k poison_` runs the five ids and records `pass` for each, the dead-letter reason code of each intake case and the original body present.
  - [ ] `poison_message` runs the existing test and is not re-implemented; the PR's file list shows no edit to `packages/acceptance/tests/e2e/`.
  - [ ] `poison_task` records zero dead letters and the job `failed`.

### N.3 The crash windows by a real kill

- Scope: the nine `crash_window_*` ids pinned by 0.1, killing the real process with I.3's wrapper at T1 (the dispatch API at each submit step, the reconciler, admission after the claim and between start and ack, the control grant) and, on the cluster, killing the pod on the observed state of the window. Asserts no job is lost, none is started twice, and live-job accounting recovers after the restart.
- Consumes: I.3, R.1.
- Produces: the nine ids, at T1 and T2.
- Owns: the N row.
- Needs: 0, I, R.1.
- Tier: T1 and T2.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/acceptance/tests/failures/intake/test_crash_windows.py -m integration` shows each of the 9 windows hit by a real `SIGKILL` (the child's exit status is signal 9), and the exceptions of the old tests are not what is asserted.
  - [ ] `nix develop -c just failures -k crash_window_` records the 9 cluster runs with the state each kill waited for.
  - [ ] the PR maps each id to its code point; a window the code does not have is reported and changed by a `contract-change` PR touching `contracts/scenario/` only, and is never forged.

### N.4 Cancel and terminate, single and batch

- Scope: `cancel_single`, `cancel_batch`, `terminate_single`, `terminate_batch`, for unstarted and running jobs through the control API: the job row is acted on first, unstarted jobs are never started, running tasks stop within 0.8 times the heartbeat timeout, dependents do not start. The scenario fires on an observed state (an attempt is running), not on an offset.
- Consumes: I.2, R.1, `dsy-load control`.
- Produces: the ids above.
- Owns: the N row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k cancel_` records, for a running job, the time from the request to the task stopping and the promise bound of 0.8 times the heartbeat timeout derived from `contracts/temporal/pools.yaml`, flagged `over` if exceeded and not failing.
  - [ ] a batch run shows no unstarted job started and no dependent started, read from the events.
  - [ ] the control request was issued by the library on the observed state and not by `dsy-load`'s time offsets, shown by the record's trigger field.

### A.1 Object store down and a corrupt object

- Scope: `store_down` (stop object storage while a job runs: retry with backoff, then fail visibly, or re-run the producer) and `store_corrupt` (corrupt an object under a running job: a hash mismatch is non-retryable, or the producer re-runs). Records the alert state of the drill (`object-store-down.md` fired none).
- Consumes: I.1, R.1.
- Produces: the ids above.
- Owns: the A row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k store_down` records the retries with their backoff, the final job state and the alert reader's result.
  - [ ] `-k store_corrupt` shows a flipped byte in an input object producing the non-retryable corruption class with no re-fetch loop.
  - [ ] the object is restored and the store back before the run ends, shown in the record's cleanup field.

### A.2 The compile scenarios

- Scope: `compile_oom` (a heavy-compile fixture built for this issue that reaches memory before hostcall fuel, so the compile pod is killed, typed `compile_oom`, siblings unaffected, other chains drain), `compile_mirror_down` (`compile_dependency_unavailable` retried with backoff as infrastructure, cache hits unaffected, the alert separating it from bad sources), `cached_wasm_corrupt` (a lookup miss, one rebuild, the job completes), `compile_killed` (a force-deleted compile pod: the attempt re-runs from the start, no partial wasm referenced) and `compile_stampede` (100 jobs sharing one new bundle: the number of compile executions is the recorded result).
- Consumes: I.1, R.1, the claim of `packages/artifactindex`; the `oom_kill` revisit for `compile_oom`.
- Produces: the ids above and the heavy-compile fixture.
- Owns: the A row.
- Needs: 0, I, R.1; the revisit for `compile_oom`.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k compile_oom` shows `compile_oom` from exit 137, or records `not_reachable` with the measured peak when the fixture cannot reach it on `ci`.
  - [ ] `-k compile_stampede` records the number of compile executions beside the compile slot count from `deploy/presets/slots/ci.yaml` and asserts it is at most that count, with the rest cache hits.
  - [ ] `-k compile_killed` and `-k cached_wasm_corrupt` show one rebuild and no reference to a partial or corrupt wasm in the index.
  - [ ] `-k compile_mirror_down` shows the mirror stopped and started through I.1, the retried attempts, cache-hit chains finishing unaffected, and the alert separating it from a bad-source failure (or the not-held revisit).
  - [ ] `-k compile_oom` also shows sibling compile pods unaffected, other chains drained and the failing chain ending with a typed reason; `-k cached_wasm_corrupt` ends with the job `succeeded` after one rebuild.

### A.3 The aggregate scenarios

- Scope: `malformed_block` (a catalogue entry wrapping the existing N2 test), `aggregate_input_lost` (a result object that the index lists is deleted or corrupted: one re-fetch, then `ARTIFACT_LOST`, the aggregate not running unless partial results are allowed, in which case the missing input is recorded), `aggregate_oom` (a heavy-result fixture built for this issue, typed `aggregate_oom`, other aggregates unaffected, the job ends failed with a typed reason) and `aggregate_killed` (a force-deleted aggregate pod: the attempt re-runs from the start, the summary is attempt-scoped, no partial summary is referenced).
- Consumes: I.1, R.1, the aggregate index; the `oom_kill` revisit for `aggregate_oom`.
- Produces: the ids above and the heavy-result fixture.
- Owns: the A row.
- Needs: 0, I, R.1; the revisit for `aggregate_oom`.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k aggregate_input_lost` records the re-fetch count 1 and then `ARTIFACT_LOST`, and with partial results allowed the missing input listed.
  - [ ] `-k aggregate_oom` shows `aggregate_oom` or records `not_reachable` with the measured peak, and `-k aggregate_killed` shows a second attempt and one summary.
  - [ ] `malformed_block` runs the existing test and the PR shows no edit to its file; a second run with partial results allowed shows the aggregate running on the rest.
  - [ ] `-k aggregate_oom` also shows other aggregates unaffected and the job ending `failed` with a typed reason.

### A.4 Bucket access by role

- Scope: `bucket_write_role`: a simulate pod's credentials try to write `dsy-components`, which they do not name; the write is refused with a forbidden answer and no object appears.
- Consumes: I.1, R.1, `contracts/store`.
- Produces: the id above.
- Owns: the A row.
- Needs: 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k bucket_write_role` records `pass`: the refused status from the store, no object under the key, and the same call with the right role's credentials succeeding as the control.
  - [ ] the forbidden answer is not retried, shown by one request in the store's log.
  - [ ] the test object written by the control is removed.

### C.1 #18's scenarios through the library

- Scope: replace the body of the kubectl helper that #18's lane E wrote with calls to `dsy_faults`, and register `ckpt_worker_kill`, `ckpt_worker_kill_graceful`, `ckpt_fail_at_97_patch_resume`, `ckpt_corrupt_head_fallback`, `ckpt_format_refused` and `ckpt_compressed_30d` in the catalogue's runner, so they produce records; the scenarios' assertions stay #18's.
- Consumes: #18 closed, I.1, R.1.
- Produces: the six ids as records.
- Owns: the C row.
- Needs: #18 closed, 0, I, R.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k ckpt_` runs the six ids and records the same verdicts that `just checkpoint-e2e` gives.
  - [ ] `nix develop -c just checkpoint-e2e -k worker_kill` still exits 0 after the helper's body moved.
  - [ ] no kubectl command is built in `packages/acceptance/src/dsy_acceptance/checkpoint/**` after the PR, shown by a scan for `kubectl` in that folder.

### C.2 The checkpoint variants: engine outage, rollout, random kills and a changed state layout

- Scope: `ckpt_engine_outage` (Temporal down longer than the heartbeat timeout during a `paced_sim` task: at most one interval plus one heartbeat period lost), `ckpt_rollout`, `ckpt_random_kills` (kills at random observed states of the task, seeded and printed) and `ckpt_pause_resume` (pause a running checkpointed task, with Temporal healthy and then down: the job resumes from its last checkpoint and slots are released only when the job is quiescent) and `ckpt_state_layout_change` (a changed state layout under load: a patch that cannot read the format is refused and the job stays paused, the epic's "lost at most one interval" guarantee holding for the readable format).
- Consumes: C.1, `paced_sim`.
- Produces: the four ids above.
- Owns: the C row.
- Needs: C.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just failures -k ckpt_engine_outage` records the largest lost progress and asserts `ckpt_loss_within_interval`, the bound being one interval plus one heartbeat period read from the checkpoint contract.
  - [ ] `-k ckpt_pause_resume` shows the job resumed from the last checkpoint, with `ckpt_loss_within_interval` true and the slots freed only once quiescent.
  - [ ] `-k ckpt_random_kills` prints its seed, runs the number of kills its catalogue entry derives from the task length and the interval, and records each; the same seed reproduces the same kill states.
  - [ ] `-k ckpt_state_layout_change` shows the refusal and the job paused, and the job succeeding after a patch that reads both formats.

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
  - `scripts/failures.sh` (0.3) exits 3 with the owner named; R.1 replaces it and flips its `STUB` test.
  - `KubeCluster` and `DockerCluster` (0.2) raise `NotImplementedError` with the owner named in the exit message; I.1 replaces them.
- Spikes: none gate a lane. The measurement of how long a node loss takes on `soak`, and whether a heavy fixture reaches its OOM on `ci`, are ordinary acceptance criteria of X.5, A.2 and A.3 and not spikes.
- Revisit issues to file with the lane issues: the child of #2 for `singleProcessOOMKill` (blocks the OOM scenarios of X.3, A.2 and A.3), listed under Consumes. A `revisit` issue for a broken invariant is filed by the run that finds it and holds #15's close.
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

Filled at close.
- Commit: <sha> on `main`, CI run <url>.
- Exit test: <the seven steps, the run folder>.
- What was learned and what moved: the measured recovery times against their derived bounds, every scenario that was `not_reachable` and why, and every `revisit` issue filed (a broken invariant holds this epic's close; a missing alert or a slow recovery does not).
- Architecture note: refined if a guarantee changed a picture, and `scripts/export-diagrams.sh --check` clean.

Closure addenda, one dated line each, added after close when a `revisit` child issue is filed against this epic:
