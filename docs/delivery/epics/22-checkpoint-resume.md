# Epic #18: Checkpoint and resume for long-running jobs - breakdown

Status: approved by the captain (Q3, the pause limit, follows the proposed default meanwhile); the lane issues are filed and lane 0 is in progress
Epic: https://github.com/AndoNorth/disyard/issues/18
Architecture note: `docs/architecture/07-pause-and-resume.drawio` is refined at close (section 9); lane 0 adds the checkpoint contract to `docs/contracts.md` and to `docs/architecture/15-contracts.drawio`
Verifier: none, per `docs/delivery/method.md` (the verifier convention is retired).
Depends on (closed epics): #1, #2, #4, #5, #3, #12, #11, #6, #9, #10, #7, #8, #24, #17 (both passes), #13 and #14.
Not a dependency: #15 and #16 come after this epic, and section 5 names what #15 takes from it.

Evidence marks: `[read]` means read on `main` at `ab95f0c5` on 2026-12-04 while preparing this spec, and nothing was executed beyond read-only commands.
`[proposal]` marks a figure, a name or a shape that this spec chooses and a lane pins, and that a measurement or the captain can change.
`[estimate]` marks a figure that the first measured run or #16 replaces.
The epic issue body was read on 2026-12-04 and has no comments.
It was written before #6, #8, #10, #12 and #24 were built, so where the body and the landed code or a pinned contract disagree, the landed code and the contract win, and section 1.1 lists each case.
Method: [docs/delivery/method.md](../method.md).
Models: [docs/delivery/epics/21-load-cli.md](21-load-cli.md) and [docs/delivery/epics/11-workers.md](11-workers.md).
Numbering: files 15 and 16 are unused and 21 is the load CLI, so this file is 22; #15 then takes 23 and #16 takes 24.
The number is a position and not the epic number, as in the sibling specs.
Tiers as in the sibling specs: T0 host Python with no runtime, T1 containers through `dsy_itest`, T2 the cluster from `just up` plus `scripts/tilt/run.sh ci` on preset `ci`.
Every command takes `nix develop -c`, every Python command also takes `uv run --frozen`, and every T2 command runs under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 ...`.

## 0. Decisions for the captain (max 5)

Four questions were put to the captain.
Three are settled and one is open.
The lanes build on the settled answers, and lane R follows the default of Q3 until the captain answers it in the spec review.

### 0.1 Settled by the captain's answers

**Q1 (settled). Segments of up to 6 hours, each its own activity; continue-as-new deferred.**
The limits profile caps an attempt at 48 hours (`contracts/job/limits.yaml:14`, `max_run_timeout_s: 172800`) and a job at 7 days (`max_job_duration_days: 7`), so the soak's 60-hour paced job cannot be one attempt.
Within the 7-day limit even 1-hour segments make about 1,200 history events, under the 10,000 budget (`max_history_events`), so continue-as-new is not needed [estimate, W.1 measures it].
Jobs longer than 7 days are out of scope, and so is the continue-as-new readiness spike.
Not chosen: segments plus continue-as-new after a spike, and one activity per attempt with the 48-hour cap raised.

**Q2 (settled). A patch that cannot read the checkpoint format is refused with a typed reason, the job stays paused, and the patch must also read the old format.**
There is no resume option that restarts the task and no converter step.
The way out of a format that moved is to cancel and resubmit, which gives up that task's progress.
Not chosen: a resume option that restarts the task from its beginning, and a converter step.

**Q4 (settled). The newest two checkpoints of a running task, as built; no milestones.**
`checkpoint_keep` stays 2 (`contracts/artifact/retention.yaml:12`).
A state that is bad for two checkpoints means starting over, and that is accepted.
Not chosen: one milestone per 24 hours of progress.

(The numbering follows the plan the captain answered: Q3 is the open question below.)

**Report defaults (changeable in this review).**
The captain asked for the report's defaults to stand unless changed in the spec review, and they are recorded here as settled-unless-changed:
- `paced_sim` checkpoints every 10 minutes, and a segment is 6 hours, both in real time; the compressed run scales both by its pace, with the floor of section 0.3 (estimates). Lost work after a hard kill is at most one checkpoint interval plus one heartbeat period (section 0.3), and 0 after a graceful stop.
- An infrastructure failure costs the guest budget nothing. Its cap of 10 (`packages/workflow/src/dsy_workflow/budgets.py:16`) counts only failures with no new checkpoint between them, so the compressed run's 30 kills do not exhaust it.
- A deterministic guest failure on a checkpointed task pauses the job, as built, which is the epic's scripting-bug case.
- The format check runs in the worker, not the workflow: the task input names the build info of the module, and the worker verifies the checkpoint and compares its format with the formats that build info reads before it starts the guest. The refused resume still places and starts one attempt, which ends as `checkpoint_format_unreadable` before any guest runs, and the job pauses again with the checkpoint kept. A manifest-only patch keeps the module and needs no check.
- #18 proves its goal with its own cluster tests that use plain `kubectl`. #15 later moves the kill helper into its injector library and adds the engine outage, rollout and random-kill variants.
- No checkpoint-cost spike: `paced_sim` checkpoints are kilobytes, lane K records upload times, and #16 characterizes them.
- One independent read-only review stands in for the four spec review agents that `docs/delivery/method.md:50` names, because no agent definitions exist in this repository.
- A real 30-day job stays out of scope because of the 7-day job limit; the compressed run proves 30 days.

### 0.2 Open: Q3, how long a job may stay paused (the pause limit)

**The captain could not decide this yet and wrote**, in the plan answer:

> in this workload, we dispatch a job, and we expect it to be executed in its period, if its paused we dont expect it to be paused for longer than its expected to run. but if its expected to run for 14 days, we can likely pause it for a week or 2 weeks. its likely that it expires or is no longer relevant by that 2 week deadline. its difficult for me to make a call right now.

So the plan's three options (a 60-day net with an alert at day 30, a 14-day net with an alert at day 10, or ending the job failed at day 13) are not chosen, and no number is settled.
The words give a rule of shape, not a number: a pause lasts no longer than the job's expected run, and about two weeks is the most the captain would hold.

**Proposed default [proposal]:**
1. The pause limit of a job is the longest `run_timeout_s` among its checkpointed simulate tasks, never less than 1 day and never more than 13 days.
   `run_timeout_s` stands in for the expected run because the job document has no other expected-run field [read] (`packages/jobdoc/src/dsy_jobdoc/models.py:274`).
   A job expected to run 6 hours may pause 1 day, a 3-day job 3 days, and any job longer than 13 days pauses 13 days.
2. An alert fires at half the limit (`DsyPausedHalfLimit`, lane R), beside the two that exist (`DsyJobPausedNeedsAttention` at 1 hour and `DsyResumeWaiting` at 30 minutes, `deploy/obs/prometheus/rules/admission.yaml:48-65`).
3. At the limit the workflow ends the job `failed` with the reason `pause-expired`, so it frees its open-cap place and its checkpoints start the terminal clock of `contracts/artifact/retention.yaml`.
   A job whose owner wants it kept resumes it before the limit.
4. The ceiling of 13 days sits under the 14-day safety net of the checkpoint bucket (`contracts/state/retention.yaml:8`), which already says a checkpoint outlives a full-length run followed by a pause of the same length.
   The net counts from the creation of each object, and a job drains its independent branches before it pauses, so the newest checkpoint of a task that failed on day 1 can be 6 days old when the job pauses on day 7.
   So the deadline is the earlier of two times: the pause start plus the limit, and 13 days after the creation of the oldest newest-checkpoint among the paused tasks.
   The one day between 13 and 14 days covers clock skew [estimate].
   The default changes no retention number and does not reopen the 14-day net of the state storage spec (#3, question 1).
   W.5 reads the creation time from the checkpoint row and the reference [unverified: the row's field name is confirmed in W.5].
   A resume that falls back to an older checkpoint (W.3) may find it expired and then runs the task from its start, which is the third step of the fallback.

What the default gives up: a job expected to run longer than 13 days cannot pause longer than 13 days, which the 7-day job limit already makes impossible today, and a job that is paused on purpose for longer than its expected run is ended.
If the captain wants no automatic end, point 3 becomes an alert only and issue W.5 is dropped; if the captain wants a longer net, lane R raises `windows.dsy-checkpoints.expire_after_days` and the ceiling with it.
Either change is small, because the limit is one number in one place (`contracts/state/retention.yaml`, read by W.5 and R.2).

**Flag for the captain's review:** the captain will realign this in the spec review if needed.
Lane R and issues W.5 and R.2 follow the default above meanwhile, and they are the only issues that depend on Q3.
No other lane waits for the answer.

### 0.3 Defaults that depart from the plan's report

These were found while writing the spec, and each is open to change in the review.
- **The compressed run floors the real checkpoint interval at 10 seconds, the heartbeat period.** The workflow sees a checkpoint only through the heartbeat details or the end of an attempt (`taskpath.py:225`), and the worker beats every 10 s (`HEARTBEAT_EVERY_S`, `packages/worker/src/dsy_worker/activity.py:44`), so after a hard kill an interval below 10 s recovers nothing more and only adds uploads.
  At a pace of about 2,160 [estimate, E.3 sets it] 30 simulated days take about 20 minutes of compute and a 6-simulated-hour segment takes 10 s, so each segment holds one checkpoint, about 120 in all.
  Indexing is per segment and per attempt end, so the history is about 120 segments of about 7 events, 120 indexed checkpoints of about 4 events and about 29 kills of about 10 events, near 1,600 events against the 10,000 budget [estimate, W.1 and E.3 measure it].
- **Lost work is at most one interval plus one heartbeat period, not one interval.** After a hard kill the workflow recovers the reference from the last heartbeat that arrived, and Temporal can also hold a heartbeat back to throttle it [unverified for the SDK version in use; K.2 measures it], so a checkpoint written after the last delivered beat is lost with the kill.
  A graceful stop loses nothing, because the final checkpoint is uploaded inside the 75 s grace and carried by the failure details.
  The epic's "at most one interval" holds for a checkpoint interval of 10 minutes within one heartbeat period of 10 s, and the tests assert the bound with the heartbeat period added.
- **A task's `run_timeout_s` is its whole run across segments, and the validator's critical path counts it once.** `critical_path_timeout_bound_s` is `run_timeout_s * (1 + retries)` (`packages/plan/src/dsy_plan/stats.py:41`) and `dsy_jobcheck.limits` refuses a bound above `max_job_duration_days` (`packages/jobcheck/src/dsy_jobcheck/limits.py:76`), so a 60-hour task with 3 retries would be refused at 10 days.
  For a checkpointed task the bound becomes `run_timeout_s + retries * segment_s` [proposal], because a retry resumes from a checkpoint and repeats at most one segment; each segment activity is capped by `max_run_timeout_s`.
  This is part of the job contract bump of lane 0, which therefore also edits those two files and the profile models for that PR only.
- **A guest learns its interval from `/in/input.json`, and a segment ends by the stop marker.** The input has exactly `args`, `seed` and `workload` today (`contracts/workload/README.md:36`), so the workload bump adds an optional `checkpoint` object with `interval_s`.
  The worker raises the stop marker when `segment_s` of run time has passed, the guest writes a last checkpoint and exits with a new exit class `stopped` (the workload bump), and the activity returns that reference as the end of the segment; the workflow then starts the next segment.
- **The daily kill of the compressed run is a graceful pod delete, with one hard kill in ten.** A hard kill is found by the 60 s heartbeat timeout (`contracts/temporal/pools.yaml:8-25`) and costs a minute each, which 29 of would use the hour.
- **The lane issues number 17, plus 3 of lane E and 3 of lane 0, 23 in all, not about 16.** The plan's figure left out lane E and lane 0.

## 1. Goal and non-goals

Goal, from the epic: a long job survives a mid-run failure without losing completed work.
It resumes from its last checkpoint instead of restarting, including after a task exhausts its retry limit.
Design case: a 30-day power-profile simulation that fails on day 29 because of a scripting bug must not lose 29 days of progress.
When retries run out the job pauses and keeps its work, an operator patches the module, and the task resumes from the last checkpoint.

Non-goals, and where they go:
- Transparent snapshots of a running WebAssembly instance, and checkpoints of compile and aggregate tasks: a rerun is acceptable (a finished compile is a cache hit and an aggregate is a native task over finished results). Not deferred, excluded by the epic.
- Continue-as-new and jobs longer than 7 days: deferred, no epic owns them (Q1).
- A converter step or a restart-the-task resume option for a moved checkpoint format: excluded (Q2).
- Milestone checkpoints: excluded (Q4).
- Engine outage, rollout and random-kill variants of the scenarios, and the kill-injector library: #15, which takes spec file 23.
- Characterization of checkpoint cost and size, and the 60-hour paced soak: #16, which takes spec file 24.
- A real 30-day job: out of scope because of the 7-day job limit; the compressed run proves 30 simulated days.

### 1.1 State of the epic's 12 detail issues on `main`

Checked at `ab95f0c5` [read].
Three are built by earlier epics, five are partial, and four are missing.

| # | Detail issue | State | Evidence on `main` and the gap |
| --- | --- | --- | --- |
| 1 | Checkpoint contract v1 | missing | The guest contract has only `HEARTBEAT` lines (`contracts/workload/README.md:36`). wasmtime gets only `/in` and `/out` (`packages/runtime/src/dsy_runtime/command.py:75`). There is no `contracts/checkpoint/`. |
| 2 | Worker checkpoint wrapper | missing | Heartbeat and failure details hard-code `checkpoint=None` (`packages/worker/src/dsy_worker/activity.py:144,150,185`). `resume_checkpoint` is read and `pools/simulate.py` never uses it. On `SIGTERM` the attempt fails as `worker_shutdown` with no checkpoint (decision D10 of the workers spec). |
| 3 | Checkpoint storage and projection row | built | `write_checkpoint`, `verify_checkpoint` and `prune_plan` (`packages/artifactclient/src/dsy_artifactclient/checkpoint.py:61-150`); keys by attempt and segment (`contracts/artifact/layout.yaml:31-34`); event `task.checkpoint.committed` 1.0. Gaps carried by other issues: its `sequence` is always 0 (`taskpath.py:721`, W.2), and checkpoint writes send no `if-none-match` guard (K.2). |
| 4 | Segmented long tasks and the retry loop | partial | One `run_task` activity per attempt; no segment or continue-as-new code. The history budget fails a job at `max_history_events` 10,000 (`contracts/job/limits.yaml:16`). |
| 5 | Failure classification, budgets and caps | partial | Guest and infrastructure budgets are apart, infrastructure 10 (`budgets.py:16`). Every resume resets all budgets (`budgets.py:57-59`) and there is no crash-loop rule. No class for a failed upload, a malformed line or an unreadable format. |
| 6 | Paused state | built | Reasons `operator`, `retries-exhausted`, `resume-compile-failed` (`result.py:15`); cancel while paused (`job.py:192-199`). Gaps: `job.paused` carries no reason; a plain cancel from today's worker lands as `withdrawn` and the task restarts (`taskpath.py:330-335`). Both go to W.4. |
| 7 | Resume through the control API | built | `contracts/api/control.yaml:77-85`; the patch path (`packages/dispatchapi/src/dsy_dispatchapi/patch.py:42-104`); resumes served first in class (`packages/admission/src/dsy_admission/policy.py:169-171`). Gap: the typed refusal reason of Q2 (lane 0 api bump, C.1). |
| 8 | Resume with changed code | partial | A patched source recompiles (`ready.py:76-92`). The patch check leaves formats to the checkpoint contract (`packages/jobpatch/src/dsy_jobpatch/check.py:99-100`). A refused patch only logs and re-pauses (`job.py:271-274`). Format check and typed refusal go to W.4. |
| 9 | Missing or corrupt checkpoint recovery | partial | `CHECKPOINT_CORRUPT` drops the head, then `ARTIFACT_LOST` (`failures.py:103-106`); no start-of-task step. W.3. |
| 10 | Retention reaper | partial | The reaper keeps 2 for a running job (`contracts/artifact/retention.yaml:12`). A paused job is kept only until the 14-day bucket expiry (`contracts/state/retention.yaml:8`). Q4 keeps this as built; R.1 proves it and ties the pause limit to it. |
| 11 | Time-compressed run | missing | No `paced_sim`: the workloads are `echo`, `sum_squares`, `hash_chain`, `noop`, `cpu_burn`, `mem_hold`, `io_churn` and `fault`. The `long` preset is a 2-hour `cpu_burn` with the flag set and nothing written. G.2, C.2 and E.3. |
| 12 | Scenario set | missing | Acceptance C1 pauses a 35 s `cpu_burn` job with no checkpoint. Nothing real exists to kill and resume. C.3 and lane E. |

Other gaps the lanes close: the activity vectors name a data object `state.bin` and a `pi` workload that does not exist (lane 0, 0.2); `dsy_state_checkpoint_age_seconds` (`contracts/instrumentation/metrics.yaml:376`) has no alert rule (R.2).

### 1.2 Where the epic body is overtaken

| Epic body says | Landed code and contracts say | Spec follows |
| --- | --- | --- |
| Workflow history over 30 days: 6-hour segments make about 840 events | The budget is 10,000 events and the limits are 7 days a job and 48 hours an attempt; a 30-day job does not exist | The limits; 30 days is proved by the compressed run |
| Open question: a pause time limit | #3 set a 14-day safety net and an alert at 1 hour; no limit | Q3, open, with a default |
| Open question: retention numbers N and M | N is 2 (`checkpoint_keep`), no M | Q4: N = 2, no M |
| Retention: never delete for a running or paused job | A running task keeps its newest 2 checkpoints and the reaper prunes the rest (`checkpoint_keep`), a paused job keeps all until the bucket expiry | The built rule (Q4) |
| A paused job releases its slot; a resume waits at the front of its class | Built by #8 (`policy.py:169-171`) | Nothing to build |
| `operator_interrupt` and the final checkpoint are the worker's | #10 moved both here (decision D9 of the workers spec) | Lane K |
| The worker takes a final checkpoint in the shutdown grace | The grace is 75 s and covers one upload (`terminationGracePeriodSeconds`, decision D10 of the workers spec) | K.4 fits the final checkpoint in it |

## 2. Interfaces

### Consumes (each pinned to a version)

| From | What | Pinned at | Stub used until it exists |
| --- | --- | --- | --- |
| #12 `contracts/artifact`, `dsy_artifactclient.checkpoint` | checkpoint key layout, `write_checkpoint`, `verify_checkpoint`, `prune_plan`, retention windows, the 64 MiB object cap | artifact contract version 6 | none, exists |
| #11 `contracts/workload` | guest contract, `build-info.json`, exit classes, the `HEARTBEAT` line | version 3, and version 4 once lane 0 bumps it | none, exists |
| #6 `contracts/temporal` | status query, resume signal | version 6, and version 7 once lane 0 bumps it | none, exists |
| #6 `contracts/activity` | task input, task result, failure details, heartbeat, failure class table | version 3, and version 4 once lane 0 bumps it | none, exists |
| #4 `contracts/events` | `task.checkpoint.committed` 1.0, `job.paused` | version 6, and version 7 once lane 0 bumps it | none, exists |
| #5 `contracts/job` | `checkpoint` flag and `run_timeout_s` of a simulate task, limits profiles | version 4, and version 5 once lane 0 bumps it | none, exists |
| #24 `contracts/api` | control table, reason codes, the patch path of resume | version 3, and version 4 once lane 0 bumps it | none, exists |
| #3 `contracts/state` | retention windows of the safety net, job and checkpoint rows | version 7 | none, exists |
| #13 `contracts/instrumentation` | `dsy_state_checkpoint_age_seconds`, `dsy_admission_paused_jobs`, `dsy_admission_resumes_waiting` | version 9, and version 10 once lane 0 adds the metrics of section 2 | none, exists |
| #6 `packages/workflow/corpus/` | recorded `JobWorkflow` histories and the replay rule | corpus v3 | none, exists; lane W records v4 |
| #10 `packages/worker`, `packages/runtime` | the simulate pool, the child group, the 75 s grace | on `main` | none, exists |
| #14 `dsy-load` | scenario schema, `control` commands, presets | load contract version 1 | none, exists |
| #17 `packages/acceptance`, `just/acceptance.just` | the C1 test and the recipe module | on `main` | none, exists |
| #2 `deploy/` and `just up` | the cluster, `kubectl`, the object store | on `main` | none, exists |

### Produces (each pinned precisely)

| To | What | Where it lives (path) | Shape (schema file, signature, exit codes, key names) | Version |
| --- | --- | --- | --- | --- |
| #11 guests, #10, #6, #15, #16 | the checkpoint contract | `contracts/checkpoint/`: `README.md`, `VERSION`, `check.sh`, `line.schema.json`, `meta.schema.json`, `layout.yaml`, vectors | mounts `/ckpt` (read-write, one attempt's scratch) and `/resume` (read-only, the restored checkpoint, absent when none); the stderr line `CHECKPOINT <sequence> <progress> <path> <sha256> <format_version>` as JSON after the word, with `sequence` counting from 1 per attempt, `progress` a number in [0, 1], `path` relative to `/ckpt`, `sha256` the hex digest of the object, `format_version` a positive integer; the atomic rename rule (write `<name>.tmp` in `/ckpt`, flush, rename to `<name>`, then print the line, so a line never names a file that can be half written); the cooperative stop marker `/ckpt/.stop` that the worker creates and a guest polls between units of work, finishing with a last checkpoint and the exit class `stopped` [proposal]; the interval travels as `checkpoint.interval_s` in `/in/input.json` and the segment length as `segment_s` in the task input; `check.sh <file> [--as line\|meta]` exits 0, 1 with `reason: <code>: <detail>`, 2 usage | 1 |
| #11, #10, #6 | the workload bump: build info declares the checkpoint formats a module reads and writes, the input carries the interval, and a stopped guest has an exit class | `contracts/workload/build-info.schema.json`, `input.schema.json`, `exit-classes.yaml` | `checkpoint_formats: {reads: [int], writes: [int]}`, absent for a module that does not checkpoint; optional `checkpoint: {interval_s: int}` in the input; exit class `stopped` | 4 |
| #6, #10, #13 | the activity bump: failure classes for a failed upload, a malformed line and an unreadable format, and the segment in the task input | `contracts/activity/failure-classes.yaml`, `task-input.schema.json` | `checkpoint_upload_failed`, `checkpoint_line_malformed` and `checkpoint_format_unreadable`, each with its charge to a budget (infrastructure for the first, guest for the second, none for the third, which pauses); `segment_s` and `checkpoint_interval_s` on the input of a checkpointed simulate task | 4 |
| #4, #3, #13, #24 | the events bump: `job.paused` carries its reason, and the end reason `pause-expired` is listed | `contracts/events/schemas/` | `reason` in the `job.paused` data, one of `operator`, `retries-exhausted`, `resume-compile-failed`, `checkpoint-format-unreadable`, `checkpoint-lost`; `task.checkpoint.committed` `sequence` is the contract's sequence of the indexed checkpoint | 7 |
| #5, #6, #14 | the job bump: interval and segment per checkpointed simulate task, and the whole-task run timeout | `contracts/job/schemas/`, `limits.yaml`, `limits.schema.json` | `checkpoint_interval_s` and `segment_s` on a simulate task whose `checkpoint` is true, with defaults 600 and 21,600 [proposal]; `run_timeout_s` of a checkpointed task capped by `max_job_duration_days`, each segment by `max_run_timeout_s` | 5 |
| #24, #14, #15 | the api bump: a typed refusal reason for a resume whose patch cannot read the checkpoint format | `contracts/api/reasons.yaml`, `control.yaml` | `CHECKPOINT_FORMAT_UNREADABLE`, the job stays `paused` | 4 |
| #6, #24, #13 | the temporal bump: the status query shows the pause reasons and the last refusal | `contracts/temporal/status-query.schema.json` | `pause_reason` (it exists, `status-query.schema.json:174`) takes the two new values, and a `last_refusal` field holds the refusal code [proposal] | 7 |
| #13 | the instrumentation additions, pinned in lane 0 so K and W emit names the catalogue already holds | `contracts/instrumentation/metrics.yaml` | `dsy_worker_checkpoint_upload_seconds` (histogram), `dsy_worker_checkpoint_upload_failures_total`, `dsy_workflow_checkpoint_fallbacks_total{to}` and `dsy_workflow_pause_half_limit_total` | 10 |
| #15, #16 | the workload `paced_sim` | `packages/workloads/src/dsy_workloads/paced_sim.py` and its catalogue entry | params `sim_seconds`, `pace`, `duty_pct`, `seed`, with the interval from the input of the workload bump; duty below 5 percent in real time, an integer percent because an argument is never a float [proposal]; one checkpoint of a few kilobytes per interval holding the progress and the state digest; exits with the same result a straight run gives | |
| #15, #16 | the evidence recipe | `just checkpoint-e2e *args` over `scripts/checkpoint-e2e.sh`, tests in `packages/acceptance/src/dsy_acceptance/checkpoint/` | exit 0 when every scenario passes, 3 for a stub, 4 when the cluster is not up | |
| #15 | the scenarios, as named test ids | the `checkpoint` e2e module of lane E | the six scenario ids of section 5 | |

## 3. Lanes

| Lane | Worker count | Owns (path globs, exclusive) | Issues | Needs |
| --- | --- | --- | --- | --- |
| 0 | 1 | `contracts/checkpoint/**`; for the bumps in 0.2, `contracts/{workload,activity,events,job,api,temporal,instrumentation}/**`, the model files that generate them (`packages/runtime/src/dsy_runtime/models.py`, `packages/workflow/src/dsy_workflow/models.py`, `packages/jobdoc/src/dsy_jobdoc/{models,profile,plan_models,loader}.py`, `packages/plan/src/dsy_plan/stats.py`, `packages/jobcheck/src/dsy_jobcheck/limits.py`, the event models of `packages/events/` and `packages/events/src/dsy_events/build.py`, `packages/dispatchapi/src/dsy_dispatchapi/models.py`, `packages/plan/src/dsy_plan/compiler.py`, `packages/workflow/src/dsy_workflow/{contract,failures,result}.py`, `packages/compat/src/dsy_compat/vectors.py`) and their generated schemas, golden files and contract tests (including those of `packages/{jobexamples,jobpatch,plan,jobcheck,workflow,runtime,events}`, and `packages/eventstore/tests/test_insert_events.py`, which counts the golden events), the build info check of `packages/runtime/src/dsy_runtime/contract.py`, `packages/plan/README.md`, the consumer cells of the job, temporal, api and instrumentation rows of `docs/contracts.md`, the histogram panels of the new upload metric in `deploy/obs/grafana/dashboards/characterization.json`, for that PR only; `packages/runtime/src/dsy_runtime/checkpoint_models.py`, `packages/runtime/tests/{test_checkpoint_contract,test_checkpointing_guest_conformance}.py`; the stubs `packages/runtime/src/dsy_runtime/testing/{__init__,checkpointing_guest}.py` and `packages/kernel/src/dsy_kernel/checkpoint.py` (stub), with their tests `packages/kernel/tests/{test_checkpoint_stub,test_stubs}.py` and `packages/acceptance/tests/test_checkpoint_e2e_stub.py`; `scripts/checkpoint-e2e.sh` and the `checkpoint-e2e` lines of `just/acceptance.just`; the contract row of `docs/contracts.md`; `docs/architecture/15-contracts.drawio` and its svg; the vector fixes under `contracts/activity/vectors/**` and the two checkpoint vectors of `contracts/artifact/vectors/**` | 0.1, 0.2, 0.3 | the spec merged |
| G | 1 | `packages/workloads/**`, `packages/kernel/**`, `packages/compile/src/dsy_compile/build.py` for G.3 only, and the `paced_sim` entry of `packages/runtime/src/dsy_runtime/catalogue.yaml` for G.2 only | G.1, G.3, G.2 | 0 |
| K | 1 | `packages/worker/**`, `packages/runtime/**` except the lane 0 files above | K.1, K.2, K.3, K.4 | 0 |
| W | 1 | `packages/workflow/**` except the lane 0 model files above, `packages/workflow/corpus/**` | W.1, W.2, W.3, W.4, W.5 | 0 |
| C | 1 | `packages/loadgen/**` except `packages/loadgen/src/dsy_loadgen/presets/characterize-*.yaml` and `presets/soak-*.yaml`, which belong to [#16](https://github.com/AndoNorth/disyard/issues/16) (lanes P and S of its [spec](24-characterization-soak.md)), `packages/acceptance/src/dsy_acceptance/e2e/control.py`, `packages/acceptance/tests/e2e/test_control.py` and the patched-bundle test beside it | C.1, C.2, C.3 | 0; G.2 for C.2; G.2, K.4 and W.4 for C.3 |
| R | 1 | `packages/artifactreaper/**`, `contracts/artifact/retention.yaml` and `contracts/state/retention.yaml` after the pin, `deploy/obs/prometheus/rules/checkpoint.yaml`, `deploy/obs/prometheus/rules/tests/checkpoint.yaml`, `docs/runbooks/alerts.md` | R.1, R.2 | 0 |
| E | 1 | `packages/acceptance/src/dsy_acceptance/checkpoint/**`, `packages/acceptance/tests/checkpoint/**`, the replacement of the `scripts/checkpoint-e2e.sh` stub, `docs/delivery/epics/22-checkpoint-resume-evidence/**` | E.1, E.2, E.3 | G.2, K.4 and W.3 for E.1; K.3, W.4 and C.1 for E.2; W.5 for E.3 |

Shared-file rules:
- `justfile` is not touched. The `checkpoint-e2e` recipe lives in `just/acceptance.just`, which belongs to #17; lane 0 adds only its recipe lines and lane E changes only those lines afterwards, because a new module needs an `import` line in the root `justfile` (`method.md:83`).
- `uv.lock` is rerun with `uv lock` after a rebase and never resolved by hand; `paced_sim` and the worker wrapper add no dependency, and a dependency lands in the PR that needs it.
- `deploy/versions.yaml` is not touched.
- Lane 0 edits the model files of lanes K and W for its bump PR (0.2) only; that `contract-change` PR lists the consumer issues of each of the seven bumps, and the owning lane rebases on it. After lane 0 merges the files belong to their lane.
- `contracts/artifact/retention.yaml` and `contracts/state/retention.yaml` belong to #12 and #3; under the default of Q3 lane R changes neither number and only adds tests, and a change to them after the captain's answer is a `contract-change` PR that lane R opens.
- `packages/workflow/corpus/**` is recorded once, by the last workflow issue that changes the workflow (W.5), and replayed by every other issue; a lane issue that changes workflow code before W.5 records its history under a branch name and does not merge it, and W.5 owns the merge.
- `packages/runtime/src/dsy_runtime/catalogue.yaml` is written by `python -m dsy_runtime.calibrate --write` and never by hand (its header), so G.2 adds the `paced_sim` entry by that command and K does not edit the file.
- Every workflow change of W.1 to W.5 sits behind its own `workflow.patched` marker, so a history recorded before it still replays; W.5 records corpus v4 once.
- `docs/architecture/07-pause-and-resume.drawio` is refined at close and belongs to the closing worker.

## 4. Issues

The 23 lane issues are filed from the approved spec, labelled `epic:18`, `lane:<x>` and `tier:T<n>`, and are sub-issues of [#18](https://github.com/AndoNorth/disyard/issues/18).
Each issue holds its scope, owned paths, acceptance criteria and needs, in the [lane issue template](../../../.github/ISSUE_TEMPLATE/lane-issue.md), and the issue is the source of truth after filing.
Done means, for every issue: `nix develop -c just pre-pr` green on the branch (or `just ci --checks` and the named shards when it asks for the full run), the output of the named tests pasted in the PR, the CI `check` job green, and nothing outside Owns and the shared files changed.

| Issue | Lane | Title | Needs |
| --- | --- | --- | --- |
| #982 | 0 | 0.1 Contract `contracts/checkpoint` v1 | the spec merged. |
| #983 | 0 | 0.2 The contract bumps: workload 4, activity 4, events 7, job 5, api 4, temporal 7, instrumentation 10 | 0.1 #982 for the format field names. |
| #984 | 0 | 0.3 The stubs and the recipe | 0.2 #983. |
| #985 | G | G.1 Kernel helpers for the atomic write and the line | lane 0. |
| #987 | G | G.2 `paced_sim` | G.1 #985, G.3 #986. |
| #986 | G | G.3 The formats a module reads and writes | lane 0. |
| #988 | K | K.1 Mounts and the line parser | lane 0. |
| #989 | K | K.2 Upload first, then heartbeat; the reference in failure details; the guard; the metrics | K.1 #988. |
| #990 | K | K.3 Verify and restore the resume checkpoint | K.1 #988. |
| #991 | K | K.4 The final checkpoint: a pause cancel, the stop marker and `SIGTERM` | K.2 #989, K.3 #990. |
| #992 | W | W.1 Segments, one activity each | lane 0. |
| #993 | W | W.2 Indexing per segment, real sequence numbers and the infrastructure cap | W.1 #992. |
| #994 | W | W.3 Fallback: the previous checkpoint, then the start of the task, then a typed pause | W.2 #993. |
| #995 | W | W.4 The format refusal, the reason on `job.paused` and the withdrawn path | W.3 #994. |
| #996 | W | W.5 The pause limit and corpus v4 (follows the default of Q3) | W.4 #995. |
| #997 | C | C.1 Patched resume in the load CLI | lane 0. |
| #998 | C | C.2 The `long` preset on `paced_sim` | G.2 #987. |
| #999 | C | C.3 Acceptance C1 finishes from a checkpoint and resumes a patched bundle | G.2 #987, C.1 #997, W.4 #995, K.4 #991. |
| #1000 | R | R.1 The retention rules proven, and the pause limit tied to them | lane 0. |
| #1001 | R | R.2 Alert rules and metrics | lane 0. |
| #1002 | E | E.1 The evidence harness and the worker kill | G.2 #987, K.4 #991, W.3 #994. |
| #1003 | E | E.2 Patch and resume, corrupt head, unreadable format | E.1 #1002. |
| #1004 | E | E.3 The compressed run: 30 simulated days in under an hour | E.2 #1003. |

## 5. Order, stubs and spikes

```
spec merged -> 0.1 -> 0.2 -> 0.3 ->  G.1 -> G.3 -> G.2 --------------+
                              |->  K.1 -> K.2 -> K.3 -> K.4 -------+
                              |->  W.1 -> W.2 -> W.3 -> W.4 -> W.5 +-> E.1 -> E.2 -> E.3
                              |->  R.1, R.2
                              |->  C.1; C.2 after G.2; C.3 after G.2, C.1, K.4, W.4
E.1 needs G.2, K.4, W.3; E.2 adds K.3, W.4, C.1; E.3 adds W.5
```

- Lane 0 merges first and alone (`method.md:57`): lane 0 is three PRs, one per issue, 0.1, 0.2 (all seven bumps in one `contract-change` PR) and 0.3, and they merge in order, and every other lane starts after 0.3.
- Within a lane issues merge in the order shown, and across lanes any order works, except where an issue names a `Needs`.
- Lane E starts as its `Needs` column says, so E.1 can start before W.4 and W.5 merge, and it is the only lane that needs the cluster for most of its time.
- Stubs, each with a conformance test that runs against the stub and against the real thing:
  - `FakeCheckpointingGuest` (0.3) fakes a guest that follows the checkpoint contract; `packages/runtime/tests/test_checkpointing_guest_conformance.py` runs against it in lane 0 and against the built `paced_sim` component at T1 in G.2, so the fake cannot drift. K and W use the fake until G.2 merges.
  - `dsy_kernel.checkpoint` (0.3) is a stub that raises `NotImplementedError`; G.1 replaces it and its test is the contract's vectors.
  - `scripts/checkpoint-e2e.sh` (0.3) exits 3 with the owner named; E.1 replaces it and flips its `STUB` test.
- Spikes: none gate a lane (section 0.1 defers the continue-as-new readiness spike, and the checkpoint-cost spike is #16's).
  Two measurements are ordinary acceptance criteria and not spikes: the history count of a 60-hour task (W.1) and the wall time of the compressed run (E.3).
- No `revisit` issue blocks a lane today.
- What #15 takes from this epic (spec file 23): the six scenario ids of lane E as the base of its cases, namely `worker_kill`, `fail_at_97_patch_resume`, `corrupt_head_fallback`, `format_refused`, `compressed_30d` and the graceful-delete variant of `worker_kill`; the `kubectl` helper of E.1, which #15 moves into its injector library; and the open variants this epic does not build: an engine outage, a rollout, random kills and a changed state layout under load.
  What #16 takes (spec file 24): `paced_sim` as the soak's guest, the upload-time records of K.2, the soak's 60-hour job and its use of two simulate slots, and whether the store's day-based expiry fires at all.

## 6. Test delta

| Test | Tier | Added by | Notes |
| --- | --- | --- | --- |
| checkpoint contract loader and vectors | T0 | 0.1 | fails when a vector breaks |
| the seven contract bumps: loaders and new vectors | T0 | 0.2 | old vectors keep passing |
| fake guest and `paced_sim` conformance | T0, T1 | 0.3, G.2 | one test, two runs |
| atomic write and line | T0 | G.1 | includes a `SIGKILL` subprocess case |
| `paced_sim` resume, stop and digest | T0 | G.2 | 5 seeds |
| mounts, parser, restore, interrupt, shutdown | T0, T1 | K.1 to K.4 | the signal tests use a subprocess |
| segments, budgets, fallback, format refusal, pause limit | T0 | W.1 to W.5 | on the workflow harness |
| replay corpus v4 | T0 | W.5 | v1 to v3 replay unchanged |
| patched resume in the load CLI | T0 on the fake, T2 | C.1 | |
| C1 from a checkpoint and a patched bundle | T2 | C.3 | marker `cluster` |
| retention and the derived ceiling | T0, T1 | R.1 | no number typed in the test |
| alert rules | T0 | R.2 | `promtool test rules` |
| the scenarios | T2 | E.1 to E.3 | marker `cluster` |

New helper scripts: `scripts/checkpoint-e2e.sh` and `contracts/checkpoint/check.sh`; no other script.
Tier and shard: the checkpoint tests of lane E need the cluster and are outside the unit and integration tiers; the other packages already sit in their shards (`scripts/ci-shards.sh`), and the issues name a shard move only if one package adds more than 30 s [estimate].
Left untested, and why: engine outage, rollout and random kills (#15), the cost and size of a checkpoint for a multi-day real task (#16), a job longer than 7 days (excluded by Q1), and a real 30-day run (excluded by the limits).
Mutation efficacy: the budget rule of W.2 (the count of failures between checkpoints) and the fallback chain of W.3 are the two modules whose tests must hold under mutation; the weekly pilot of #695 can target them, and the PR of each names the one mutant its test is written to kill.

## 7. Exit test

Run on a clean export of `main`, on a deployed `ci` cluster, by a worker who did not write the lanes (`method.md:68`, `method.md:113`).
Each step names its command, its expected result and its evidence file under `docs/delivery/epics/22-checkpoint-resume-evidence/` or the PR.
The scenario steps are lane E's own tests, so the exit test runs lane E on the export.

| # | Command | Expected | Evidence |
| --- | --- | --- | --- |
| 1 | `nix develop -c contracts/checkpoint/check.sh` over every vector of `contracts/checkpoint/vectors/`, then `scripts/check-contracts-map.sh` and `scripts/export-diagrams.sh --check` | valid vectors exit 0, invalid exit 1 with a `reason:` line, the map and diagrams clean | the three output blocks |
| 2 | `nix develop -c just checkpoint-e2e -k worker_kill` | job `succeeded`; at most one interval plus one heartbeat period of progress lost after a hard kill; 0 lost after a graceful delete | the printed progress values and the events excerpt |
| 3 | `nix develop -c just checkpoint-e2e -k fail_at_97` | `paused` with `retries-exhausted`, then `succeeded` after the patched resume, from a checkpoint at progress at least 0.96 | the status reads before and after |
| 4 | `nix develop -c just checkpoint-e2e -k corrupt_head` | the fallback counter `to="previous"` is 1 and the job `succeeded` | the metric read |
| 5 | `nix develop -c just checkpoint-e2e -k format_refused` | `paused`, `checkpoint-format-unreadable`, `CHECKPOINT_FORMAT_UNREADABLE` in the status, nothing started; `succeeded` after a patch that reads both formats | the status reads |
| 6 | `nix develop -c just checkpoint-e2e -k compressed_30d` | 30 simulated days in under 3,600 s, at least 29 kills, `succeeded`, digest equal to the straight run's, history under `max_history_events` | the run record |
| 7 | `nix develop -c just e2e -k c1` and `just load-test validate packages/loadgen/src/dsy_loadgen/presets/long.yaml` | C1 finishes from a checkpoint and the patched-bundle test ends `succeeded`; the preset validates | the test output |
| 8 | `nix develop -c promtool test rules deploy/obs/prometheus/rules/tests/checkpoint.yaml` | pass | the output |
| 9 | `nix develop -c just pre-pr`, and `nix develop -c just ci --checks` | green | the `== unit tests:` and `== integration tests:` lines |

Steps 2 to 7 run under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1`, one at a time, on a cluster the worker started with `just up` and stops with `just nuke` afterwards.

## 8. Parallelism and cost

All figures are estimates.
- Phase 0: 1 worker (lane 0), about 1.5 days; the three PRs are reviewed in turn and a PR waits for review, not for a worker.
- Phase 1: 5 workers in parallel, one each for G, K, W, R and C (C.2 and C.3 start when G.2 merges), about 2 to 3 days each; K and W are the longest.
- Phase 2: 1 worker (lane E), about 1 day of work and a few hours of cluster time, then the exit test by a different worker, about half a day.
- Host constraints: lanes 0, G, K, W, R and C run at T0 and T1 and need no cluster except for the T2 criteria of C.3 and lane E; those share the single-owner cluster under `/tmp/dsy-cluster.lock`, so the T2 work is serialized in time and each T2 criterion is run once per lane before its PR.
- Cost of the compressed run: 2,592,000 simulated seconds at a pace of 2,160 are about 20 minutes of compute, plus about 45 seconds per kill for 29 kills (the pod restart and the warm-up, decision D4 of the workers spec), plus the first backoff step of 10 s each, plus about 90 seconds more for each of the 3 hard kills (the 60 s heartbeat timeout): about 52 minutes against the 60-minute pass line, which is tight; E.3 may raise the pace to gain compute time and may not weaken the line.
- Cost of the soak slot: the 60-hour paced job of #16 holds one of the two simulate slots for 60 hours, and #16 weighs that.
- Lane issues: 17, plus 3 of lane E and 3 of lane 0, 23 in all.

## 9. Closure

Status: closed. All nine steps of the exit test have passed, and every acceptance criterion of E.3 is asserted. Steps 1 to 6, 8 and 9 passed on 11 December, and steps 6 and 7 were rerun on 18 December after DISY-30 and DISY-48 merged.
- Commit: `c615c6af` on `main`, the clean clone the exit test ran on; the CI run of this closure PR is the green run on `main` that follows its merge.
- Exit test: run on 11 December on the shared `ci` cluster with observability on, by a worker who did not write the lanes. The nine steps and their output are in [exit-test.md](22-checkpoint-resume-evidence/exit-test.md). Steps 2 to 6 passed live (`worker_kill` 730 s, `fail_at_97` 621 s, `corrupt_head` 793 s, `format_refused` 648 s, `compressed_30d` 2,811 s, 29 kills of which 3 hard, 121 attempts, 1,865 history events of 10,000, the digest equal to the straight run's). The first `compressed_30d` run, on the same tree, took 2,627 s; the 60-minute line holds with room, and section 8's 52 minute estimate was high by about 5 to 25 minutes of cluster time.
- Step 7, first run: `just e2e -k c1` stopped at the smoke gate because the node-reader DaemonSet's requests put the obs node 1m and 4 Mi over its budget (DISY-30). Past the gate C1 passed in 2 of 3 runs; the failed run read a paused status with no checkpoint row (DISY-31).
- Step 7, rerun on 18 December: passed. The smoke gate read 11 ok and C1 passed in 177 s.
- E.3's criterion on the largest lost progress and the unspent infrastructure cap was not asserted at first. `compressed_30d` now asserts both: on 18 December it read 29 kills, the largest lost progress 0.0047 of the job against 0.0583 allowed, and 10 of 10 infrastructure retries left, in 2,712 s. The loss is read from the commit time of the checkpoint resumed from, because heartbeat progress always equals the checkpoint; see [e3-compressed-run.md](22-checkpoint-resume-evidence/e3-compressed-run.md).
- What was learned and what moved: the format check is the worker's, not the workflow's (the refused resume starts one attempt that ends `checkpoint_format_unreadable` before any guest runs and keeps the checkpoint); a one-segment job holds no indexed checkpoint before a corrupt head, so `corrupt_head` runs in 2 minute segments; Q3 was built as its proposed default: the longest `run_timeout_s` of a checkpointed simulate task, between 1 and 13 days. Under rootless Docker every kind node and the user's programs share one inotify instance count, which the default of 128 cannot hold (1024 works).
- Architecture note: `docs/architecture/07-pause-and-resume.drawio` refined with segments, the two kept checkpoints, the fallback chain and the worker's format check; `scripts/export-diagrams.sh --check` is clean.

Closure addenda, one dated line each, added after close when a `revisit` child issue is filed against this epic:
