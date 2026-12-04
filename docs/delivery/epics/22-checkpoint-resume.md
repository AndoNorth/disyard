# Epic #18: Checkpoint and resume for long-running jobs - breakdown

Status: draft, three of the captain's four plan questions are settled in section 0 (Q1, Q2, Q4) and one (Q3, the pause limit) is open with a proposed default; awaiting the captain's review of the spec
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
- The format check runs in the workflow after the resume compile and before the checkpointed task runs again. A manifest-only patch keeps the module and needs no check.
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

Other gaps the lanes close: the activity vectors name a data object `state.bin` and a `pi` workload that does not exist (lane 0, 0.3); `dsy_state_checkpoint_age_seconds` (`contracts/instrumentation/metrics.yaml:376`) has no alert rule (R.2).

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
| #15, #16 | the workload `paced_sim` | `packages/workloads/src/dsy_workloads/paced_sim.py` and its catalogue entry | params `sim_seconds`, `pace`, `duty_cycle`, `seed`, with the interval from the input of the workload bump; duty cycle below 0.05 in real time [proposal]; one checkpoint of a few kilobytes per interval holding the progress and the state digest; exits with the same result a straight run gives | |
| #15, #16 | the evidence recipe | `just checkpoint-e2e *args` over `scripts/checkpoint-e2e.sh`, tests in `packages/acceptance/src/dsy_acceptance/checkpoint/` | exit 0 when every scenario passes, 3 for a stub, 4 when the cluster is not up | |
| #15 | the scenarios, as named test ids | the `checkpoint` e2e module of lane E | the six scenario ids of section 5 | |

## 3. Lanes

| Lane | Worker count | Owns (path globs, exclusive) | Issues | Needs |
| --- | --- | --- | --- | --- |
| 0 | 1 | `contracts/checkpoint/**`; for the bumps in 0.2, `contracts/{workload,activity,events,job,api,temporal,instrumentation}/**`, the model files that generate them (`packages/runtime/src/dsy_runtime/models.py`, `packages/workflow/src/dsy_workflow/models.py`, `packages/jobdoc/src/dsy_jobdoc/{models,profile,plan_models}.py`, `packages/plan/src/dsy_plan/stats.py`, `packages/jobcheck/src/dsy_jobcheck/limits.py`, the event models of `packages/events/`, `packages/dispatchapi/src/dsy_dispatchapi/models.py`) and their generated schemas and contract tests, for those PRs only; `packages/runtime/src/dsy_runtime/checkpoint_models.py`, `packages/runtime/tests/{test_checkpoint_contract,test_checkpointing_guest_conformance}.py`; the stubs `packages/runtime/src/dsy_runtime/testing/checkpointing_guest.py` and `packages/kernel/src/dsy_kernel/checkpoint.py` (stub); `scripts/checkpoint-e2e.sh` and the `checkpoint-e2e` lines of `just/acceptance.just`; the contract row of `docs/contracts.md`; `docs/architecture/15-contracts.drawio` and its svg; the vector fixes under `contracts/activity/vectors/**` | 0.1, 0.2, 0.3 | the spec merged |
| G | 1 | `packages/workloads/**`, `packages/kernel/**`, `packages/compile/src/dsy_compile/build.py` for G.3 only, and the `paced_sim` entry of `packages/runtime/src/dsy_runtime/catalogue.yaml` for G.2 only | G.1, G.3, G.2 | 0 |
| K | 1 | `packages/worker/**`, `packages/runtime/**` except the lane 0 files above | K.1, K.2, K.3, K.4 | 0 |
| W | 1 | `packages/workflow/**` except the lane 0 model files above, `packages/workflow/corpus/**` | W.1, W.2, W.3, W.4, W.5 | 0 |
| C | 1 | `packages/loadgen/**`, `packages/acceptance/src/dsy_acceptance/e2e/control.py`, `packages/acceptance/tests/e2e/test_control.py` and the patched-bundle test beside it | C.1, C.2, C.3 | 0; G.2 for C.2; G.2, K.4 and W.4 for C.3 |
| R | 1 | `packages/artifactreaper/**`, `contracts/artifact/retention.yaml` and `contracts/state/retention.yaml` after the pin, `deploy/obs/prometheus/rules/checkpoint.yaml`, `deploy/obs/prometheus/rules/tests/checkpoint.yaml`, `docs/runbooks/alerts.md` | R.1, R.2 | 0 |
| E | 1 | `packages/acceptance/src/dsy_acceptance/checkpoint/**`, `packages/acceptance/tests/checkpoint/**`, the replacement of the `scripts/checkpoint-e2e.sh` stub, `docs/delivery/epics/22-checkpoint-resume-evidence/**` | E.1, E.2, E.3 | G.2, K.4 and W.3 for E.1; K.3, W.4 and C.1 for E.2; W.5 for E.3 |

Shared-file rules:
- `justfile` is not touched. The `checkpoint-e2e` recipe lives in `just/acceptance.just`, which belongs to #17; lane 0 adds only its recipe lines and lane E changes only those lines afterwards, because a new module needs an `import` line in the root `justfile` (`method.md:83`).
- `uv.lock` is rerun with `uv lock` after a rebase and never resolved by hand; `paced_sim` and the worker wrapper add no dependency, and a dependency lands in the PR that needs it.
- `deploy/versions.yaml` is not touched.
- Lane 0 edits the model files of lanes K and W for its bump PRs only; each bump is a `contract-change` PR that lists its consumer issues, and the owning lane rebases on it. After lane 0 merges the files belong to their lane.
- `contracts/artifact/retention.yaml` and `contracts/state/retention.yaml` belong to #12 and #3; under the default of Q3 lane R changes neither number and only adds tests, and a change to them after the captain's answer is a `contract-change` PR that lane R opens.
- `packages/workflow/corpus/**` is recorded once, by the last workflow issue that changes the workflow (W.5), and replayed by every other issue; a lane issue that changes workflow code before W.5 records its history under a branch name and does not merge it, and W.5 owns the merge.
- `packages/runtime/src/dsy_runtime/catalogue.yaml` is written by `python -m dsy_runtime.calibrate --write` and never by hand (its header), so G.2 adds the `paced_sim` entry by that command and K does not edit the file.
- Every workflow change of W.1 to W.5 sits behind its own `workflow.patched` marker, so a history recorded before it still replays; W.5 records corpus v4 once.
- `docs/architecture/07-pause-and-resume.drawio` is refined at close and belongs to the closing worker.

## 4. Issues

One block per issue, in the [lane issue template](../../../.github/ISSUE_TEMPLATE/lane-issue.md).
Replaced by `#NNN` links after filing.
Done means, for every issue: `nix develop -c just pre-pr` green on the branch (or `just ci --checks` and the named shards when it asks for the full run), the output of the named tests pasted in the PR, the CI `check` job green, and nothing outside Owns and the shared files changed.

### 0.1 Contract `contracts/checkpoint` v1

- Scope: the mounts, the `CHECKPOINT` line, the atomic rename rule, the stop marker, the format version and the interval and segment fields, as pinned in section 2, with `dsy_runtime.checkpoint_models` generating `line.schema.json` and `meta.schema.json`, `contracts/checkpoint/{README.md,VERSION,check.sh}`, `layout.yaml` (the mount points and the marker name, so no lane retypes them), valid and invalid vectors, and a loader test that fails when a vector breaks.
- Consumes: `contracts/artifact` v6 for the 64 MiB cap and the key layout, `contracts/workload` v3 for the guest rules.
- Produces: `contracts/checkpoint` v1.
- Owns: the lane 0 row.
- Needs: the spec merged.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c contracts/checkpoint/check.sh contracts/checkpoint/vectors/line/valid/<each>.json` exits 0 for every valid vector and 1 with a `reason:` line for every invalid one, among them a line with a `sequence` of 0, a `progress` above 1, an absolute `path`, a `sha256` of the wrong length and a missing `format_version` (`packages/runtime/tests/test_checkpoint_contract.py`).
  - [ ] `nix develop -c uv run --frozen python -m dsy_runtime.gen --check` exits 0, and exits 1 naming the file when a model changes without a regenerated schema.
  - [ ] `nix develop -c scripts/check-contracts-map.sh` passes with the new row and `scripts/export-diagrams.sh --check` is clean.

### 0.2 The contract bumps: workload 4, activity 4, events 7, job 5, api 4, temporal 7, instrumentation 10

- Scope: the seven bumps of section 2, one `contract-change` PR each and each touching `contracts/` and its generating model only, each with a comment that lists the consumer issues; the job bump includes the whole-task `run_timeout_s` rule of section 0.3 and the `limits` validator change, and the events bump lists `pause-expired` as an end reason that W.5 emits.
  The metric names are pinned in section 2 so K.2, W.3 and W.5 emit names the catalogue already holds.
- Consumes: the seven contracts at the versions of section 2.
- Produces: the seven new versions.
- Owns: the lane 0 row.
- Needs: 0.1 for the format field names.
- Tier: T0.
- Acceptance criteria:
  - [ ] for each of the seven bumps `nix develop -c contracts/<name>/check.sh` passes on every old vector except where the vector names a field the bump removes, and the new vectors cover each added field (the existing contract test of each owner package).
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/jobcheck packages/plan packages/workflow/tests/test_loader.py` shows a simulate task with `checkpoint: true`, `run_timeout_s` of 216,000 (60 hours) and `retries` of 3 accepted under profile `ci`, and the same task with `checkpoint: false` refused with the existing run-timeout error.
  - [ ] every `VERSION` file reads the bumped number and `docs/contracts.md` lists the consumers, checked by `nix develop -c scripts/check-contracts-map.sh`.

### 0.3 The vector fixes, the stubs and the recipe

- Scope: rename the data object `state.bin` of the activity vectors to a name the checkpoint layout owns, and replace the `pi` workload (which the registry does not have) by `paced_sim`, so every vector parses against the registry; `FakeCheckpointingGuest` (a native process that follows the contract: writes `/ckpt` files by atomic rename, prints the line, polls the marker, reads `/resume`), `dsy_kernel.checkpoint` as a stub that raises `NotImplementedError` with the owner named in the exit message and not in a comment, and `scripts/checkpoint-e2e.sh` as a stub that exits 3 with `not implemented: owned by lane E`.
- Consumes: 0.1 and 0.2.
- Produces: the two stubs and the recipe stub, each with its conformance test.
- Owns: the lane 0 row.
- Needs: 0.2.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/test_activity_contract.py packages/workflow/tests/test_drift.py` passes, and a vector that names a workload the registry lacks fails the test (the test fails without the rename, run once against the old vectors).
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/runtime/tests/test_checkpointing_guest_conformance.py` shows the fake guest's output passing `contracts/checkpoint/check.sh` for every line and file it writes; lane G makes the same test pass against `paced_sim`, so the stub cannot drift (section 5).
  - [ ] `nix develop -c just checkpoint-e2e` exits 3 with `not implemented: owned by lane E`.

### G.1 Kernel helpers for the atomic write and the line

- Scope: `dsy_kernel.checkpoint`: write a file to `<name>.tmp`, flush, rename it to `<name>` and print the `CHECKPOINT` line on stderr; read `/resume`; poll the stop marker; all pure and deterministic, with the digest from `dsy_kernel.digest`.
- Consumes: `contracts/checkpoint` v1.
- Produces: the real `dsy_kernel.checkpoint` (replaces the stub).
- Owns: `packages/kernel/**`.
- Needs: lane 0.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/kernel/tests/test_checkpoint.py` shows every line the helper prints passing `check.sh`, and a `SIGKILL` between the write and the rename leaves no file that a `CHECKPOINT` line names (a subprocess test).
  - [ ] the helper exposes no state of its own: two calls with the same inputs print the same line (asserted by the test).

### G.2 `paced_sim`

- Scope: the workload of section 2: a deterministic state machine over `sim_seconds` of simulated time at `pace`, a low duty cycle (it sleeps most of the interval, so many instances fit a 250m slot), a checkpoint each `checkpoint.interval_s` of real time read from its input, resume from `/resume` when present, the stop marker, and a result equal to a straight run's. It is the guest of the 60-hour soak (#16) and of the compressed run.
- Consumes: G.1, G.3 for the formats it declares, `contracts/workload` v4.
- Produces: the workload and its catalogue entry in `dsy_runtime`'s registry, written by `python -m dsy_runtime.calibrate --write`, which K and the validator read.
- Owns: `packages/workloads/**`, `packages/kernel/**`, the `paced_sim` catalogue entry.
- Needs: G.1, G.3.
- Tier: T0 for the logic, T1 for the component.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workloads/tests/test_paced_sim.py` shows a run stopped at 40 percent and restarted from its checkpoint ending with the same digest as an uninterrupted run, for 5 seeds.
  - [ ] the same test run with the marker set shows the exit class `stopped` and a final checkpoint whose `progress` equals the progress at the stop.
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/runtime/tests/test_checkpointing_guest_conformance.py` passes against the built component (T1), the second run of the conformance test of 0.3.
  - [ ] the duty cycle measured over 60 s of `cpu` time is below the declared 0.05, recorded in the PR (an estimate that #16 characterizes).

### G.3 The formats a module reads and writes

- Scope: the compile path writes `checkpoint_formats` into `build-info.json` from a declaration in the source bundle, and the source bundle of a fixture module declares the formats; G.2 then makes `paced_sim` declare reads and writes of format 1.
- Consumes: `contracts/workload` v4.
- Produces: the field in every build info a checkpointing module compiles to.
- Owns: `packages/workloads/**`, `packages/compile/src/dsy_compile/build.py` for this issue only.
- Needs: lane 0.
- Tier: T1.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/compile/tests -k checkpoint_formats` shows a bundle declaring `reads: [1], writes: [1]` producing a build info that passes `contracts/workload/check.sh`, and a bundle with no declaration producing one without the field.
  - [ ] a declaration of `reads: []` for a module that checkpoints is refused at compile with a typed error (the test names the code).

### K.1 Mounts and the line parser

- Scope: mount `/ckpt` read-write and `/resume` read-only into the wasmtime command (`command.py:75` adds `--dir` pairs), a scratch directory per attempt, and a parser of the guest's stderr that separates `HEARTBEAT` lines, `CHECKPOINT` lines and everything else, rejecting a malformed line as `checkpoint_line_malformed`.
- Consumes: `contracts/checkpoint` v1, `contracts/activity` v4.
- Produces: the parser and the mounts.
- Owns: `packages/runtime/**`, `packages/worker/**`.
- Needs: lane 0.
- Tier: T0, with one T1.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/runtime/tests/test_command.py -k ckpt` shows the argv holding `/ckpt` read-write and `/resume` read-only and a guest with no checkpoint flag getting neither.
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/runtime/tests/test_checkpoint_parser.py` shows each invalid vector of `contracts/checkpoint` classified, and a line split across two reads parsed once.
  - [ ] the wasmtime version in use (`nix/wasm-tools.nix`) offers a read-only directory option, confirmed by a run that fails if the option is absent [unverified until K.1 runs it]; a guest that writes to `/resume` is refused by the mount (a T1 test with the fake guest in a container, expected error text recorded).

### K.2 Upload first, then heartbeat; the reference in failure details; the guard; the metrics

- Scope: on a parsed line the worker verifies the file against the line's digest, uploads it with `write_checkpoint` with an `if-none-match` guard, and only then heartbeats the reference, so a pointer never names a missing object (`activity.py:144,150`); failure details carry the latest uploaded reference instead of `checkpoint=None` (`activity.py:185`); a failed upload is `checkpoint_upload_failed`; upload time and failures are recorded under the metric names of R.2.
- Consumes: K.1, `dsy_artifactclient.checkpoint`.
- Produces: heartbeat and failure details that carry a reference.
- Owns: `packages/worker/**`.
- Needs: K.1.
- Tier: T0, with T1 for the store.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/worker/tests/test_checkpoint_wrapper.py` shows the order store write then heartbeat for each line, with a fake store that records the order and a store that fails the write producing no heartbeat reference and the class `checkpoint_upload_failed`.
  - [ ] a second write of the same key is refused by the guard and the worker treats it as already uploaded when the digest matches and as `checkpoint_upload_failed` when it does not (T1 against the object store, the tested products' known behaviour of `contracts/store`).
  - [ ] a guest failure after two checkpoints produces failure details whose reference is the second.
  - [ ] a worker killed with `SIGKILL` 3 s after the second upload leaves a heartbeat reference that is the second or the first, and the PR records which, and the delay between an upload and the beat that carries it, as the lost-work bound of section 0.3 (T1).

### K.3 Verify and restore the resume checkpoint

- Scope: when the task request carries `resume_checkpoint`, download it, verify its digest and format version against the build info's `reads`, place it at `/resume`, and run the guest; a bad digest is `CHECKPOINT_CORRUPT` and a format it cannot read is `checkpoint_format_unreadable`, both before the guest starts (`resume_checkpoint` is read today and `pools/simulate.py` never uses it).
- Consumes: K.1, `contracts/workload` v4.
- Produces: restore on resume.
- Owns: `packages/worker/**`, `packages/runtime/**`.
- Needs: K.1.
- Tier: T0 and T1.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/worker/tests/test_resume.py` shows the guest starting with `/resume` present and holding the stored bytes, a tampered object giving `CHECKPOINT_CORRUPT` with the guest never started, and a format outside `reads` giving `checkpoint_format_unreadable` with the guest never started.
  - [ ] the same test run against the component of G.2 (T1) shows a resumed run finishing with the straight run's digest.

### K.4 The final checkpoint: a pause cancel, the stop marker and `SIGTERM`

- Scope: on a cancel that is a pause, create the stop marker, wait for the guest's last checkpoint within a bounded time (`operator_interrupt` is raised once it is uploaded and the heartbeat has carried it), and the same marker ends a segment when `segment_s` of run time has passed, with the guest's `stopped` exit read as the segment's end; on `SIGTERM`, do the same inside the 75 s grace (`terminationGracePeriodSeconds`), leaving the marker's wait to the grace less the upload (estimate) and failing the attempt as `worker_shutdown` carrying the reference; add the interrupts case to `activity_contract` on `dsy-simulate` (`interrupts=None` today, decision D9 of the workers spec).
- Consumes: K.2, `contracts/activity` v4.
- Produces: `operator_interrupt` and the final checkpoint.
- Owns: `packages/worker/**`.
- Needs: K.2, K.3.
- Tier: T0, T1 for the signal.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/worker/tests/test_interrupt.py` shows a pause cancel ending with `operator_interrupt` and a reference whose `progress` equals the guest's last, and a guest that ignores the marker being stopped by the child-group kill after the bound with the previous reference kept.
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/worker/tests/test_shutdown.py` shows a `SIGTERM` to the worker process ending the attempt as `worker_shutdown` within 75 s with a final reference (a subprocess test with the fake guest).
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/worker/tests -k activity_contract` runs the interrupts case and passes.
  - [ ] a run with `segment_s` of 2 s and a fake guest ends its attempt after about 2 s with the `stopped` class and a reference at the segment's progress, and a second attempt from that reference ends the task.

### W.1 Segments, one activity each

- Scope: a checkpointed simulate task runs as segments of `segment_s`, each its own `run_task` activity that starts from the previous segment's last reference and ends when the guest reaches the segment's progress or the task's end; the per-segment run timeout is `segment_s` plus a margin [proposal]; the history cost per segment and per checkpoint is added to the history budget (`history_events_per_task`, `history_events_per_retry`); continue-as-new is not built.
- Consumes: the job and activity bumps (lane 0), K.2 for references.
- Produces: the segment loop in `taskpath.py` under a `workflow.patched` marker.
- Owns: `packages/workflow/**`.
- Needs: lane 0.
- Tier: T0 on the workflow harness.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/harness -k segments` shows a 60-hour task on the harness's simulated clock running as 10 segments, each starting from the previous reference.
  - [ ] the same test asserts the history length of the 60-hour task stays under `max_history_events`, and prints the count (the estimate of 1,200 events at 1-hour segments in section 0.1 is checked for 1-hour and 6-hour segments).
  - [ ] a job whose history would pass the budget with the planned segments is failed by the existing history check and not by a new rule.

### W.2 Indexing per segment, real sequence numbers and the infrastructure cap

- Scope: `task.checkpoint.committed` carries the contract's sequence of the indexed checkpoint and the segment (`taskpath.py:721` writes 0 today); the infrastructure budget counts only failures with no new checkpoint between them, its backoff (`infra_backoff_s`, doubling from 10 s) restarts when a new checkpoint arrives, and a resume resets only the guest budget (`budgets.py:57-59` resets all today), so a crash loop with no progress ends and a run with steady progress does not; each new failure class is charged as the activity bump says.
- Consumes: W.1, `contracts/activity` v4.
- Produces: the new budget rule.
- Owns: `packages/workflow/**`.
- Needs: W.1.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/test_budgets.py` shows 30 infrastructure failures, each followed by a new checkpoint, leaving the cap of 10 unspent, and 11 in a row with none ending the task as `infrastructure_exhausted` (the existing class name is kept).
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/test_result.py -k checkpoint` shows each indexed checkpoint's event carrying the guest's sequence (7 for a seventh checkpoint, not 0) and its segment index.
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/test_failures.py -k checkpoint_class` shows `checkpoint_upload_failed` charged to the infrastructure budget, `checkpoint_line_malformed` to the guest budget and `checkpoint_format_unreadable` pausing the job with no charge.
  - [ ] the backoff after a failure that follows a new checkpoint is the first step (10 s) every time, shown for 5 failures in a row each preceded by a checkpoint.
  - [ ] a resume resets the guest budget and not the infrastructure counter, shown by the same test.

### W.3 Fallback: the previous checkpoint, then the start of the task, then a typed pause

- Scope: `CHECKPOINT_CORRUPT` and `ARTIFACT_LOST` drop the head, then try the previous one, then run the task from its start, and only when that also fails (a start-of-task failure of the same task) pause with the reason `checkpoint-lost` (`failures.py:103-106` goes from the head to `ARTIFACT_LOST` today and ends the task); each fallback increments `dsy_workflow_checkpoint_fallbacks_total{to}`.
- Consumes: W.2, K.3.
- Produces: the fallback chain.
- Owns: `packages/workflow/**`.
- Needs: W.2.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/test_failures.py -k fallback` shows head corrupt resuming from the previous, both corrupt running from the start, and a start-of-task failure after that pausing with `checkpoint-lost`.
  - [ ] a task that has never checkpointed and fails deterministically ends the job failed, as the epic's rule says (the existing test, unchanged).

### W.4 The format refusal, the reason on `job.paused` and the withdrawn path

- Scope: after the resume compile, read the new component's `checkpoint_formats.reads` and the stored checkpoint's format and, when the module cannot read it, keep the job paused with the reason `checkpoint-format-unreadable` and the `CHECKPOINT_FORMAT_UNREADABLE` refusal of the api bump, instead of logging and re-pausing (`job.py:271-274`, the log at `job.py:296`); `job.paused` carries its reason; a plain cancel of a checkpointed task during a pause lands as an interrupted attempt that keeps its reference and not as `withdrawn` (`taskpath.py:330-335`), so the task does not restart.
- Consumes: W.3, K.3, the events and api bumps.
- Produces: the refusal and the reason.
- Owns: `packages/workflow/**`.
- Needs: W.3.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/workflow/test_job.py -k format` shows a patched source whose build info reads only format 2, over a checkpoint of format 1, leaving the job `paused` with the reason, no task run, and the refusal readable through the status query.
  - [ ] a patched source whose build info reads formats 1 and 2 resumes, and a manifest-only patch resumes with no format check.
  - [ ] `job.paused` events carry `operator`, `retries-exhausted`, `resume-compile-failed`, `checkpoint-format-unreadable` and `checkpoint-lost` in the five cases (`test_result.py`).
  - [ ] a pause during a checkpointed task leaves the task `ready` with its reference, and the next resume starts it from that reference (the case that restarts today).

### W.5 The pause limit and corpus v4 (follows the default of Q3)

- Scope: a paused job waits with timers set from its deadline of section 0.2 (the paused wait has no timer today, `job.py:192-196`): at half the deadline it increments `dsy_workflow_pause_half_limit_total`, and at the deadline it ends `failed` with `pause-expired`; a resume or end before then cancels them; then record corpus v4 over the workflow as changed by W.1 to W.5 and the rules of its `README.md`.
  If the captain removes the automatic end, this issue shrinks to the corpus.
- Consumes: W.4, `contracts/state/retention.yaml`.
- Produces: the limit and the history corpus.
- Owns: `packages/workflow/**`, `packages/workflow/corpus/**`.
- Needs: W.4.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/workflow/test_job.py -k pause_limit` shows a job whose longest `run_timeout_s` is 6 hours paused for 1 day ending `failed` with `pause-expired`, a job of 20 days (under the `permissive` profile, which allows it) paused for 13 days, a task whose newest checkpoint is 6 days old at the pause ending its job 7 days later and not 13, the counter incremented once at half the deadline, and a resume at half the limit cancelling the timers.
  - [ ] a derived test shows the ceiling (13 days) plus one day under the `dsy-checkpoints` expiry read from `contracts/state/retention.yaml`, and fails when either number moves alone (the number is not typed in the test).
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/workflow/tests/replay` replays the v1 to v3 histories unchanged and the new v4 histories, and a determinism break fails it (run once with a deliberately reordered step, see it fail, restore).

### C.1 Patched resume in the load CLI

- Scope: `dsy-load control <run> resume --patch <template>` posts a resume with a patched manifest as the api allows, the ledger records the patch and its answer, and a typed refusal is recorded as the outcome of the `control` line; no new command and no change to `contracts/load`.
- Consumes: `contracts/api` v4, `contracts/load` v1.
- Produces: the flag and a scenario action `resume_patched`.
- Owns: `packages/loadgen/**`.
- Needs: lane 0.
- Tier: T0 on the fake API, T2 in the exit test.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/loadgen/tests/control -k patch` shows the request body with the patched manifest reference and a `control` line holding its sha256.
  - [ ] a scripted refusal (`CHECKPOINT_FORMAT_UNREADABLE`) is recorded as the outcome of the `control` line and the command exits 0, since a refused resume leaves the job paused as asked.
  - [ ] the fake API of #14 passes its conformance test against the api bump (`packages/loadgen/tests/test_conformance.py`).

### C.2 The `long` preset on `paced_sim`

- Scope: the `long` preset runs `paced_sim` with `checkpoint: true` instead of a 2-hour `cpu_burn` with the flag set and nothing written; the soak presets of #16 stay #16's.
- Consumes: G.2, `contracts/load` v1.
- Produces: the changed preset.
- Owns: `packages/loadgen/**`.
- Needs: G.2.
- Tier: T0 for validation, T2 in the exit test.
- Acceptance criteria:
  - [ ] `nix develop -c just load-test validate packages/loadgen/src/dsy_loadgen/presets/long.yaml` exits 0, and `plan` produces the same schedule hash twice (`packages/loadgen/tests/presets`).
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/loadgen/tests/presets` shows every task of the preset passing `dsy_jobcheck.validate` with the job bump.

### C.3 Acceptance C1 finishes from a checkpoint and resumes a patched bundle

- Scope: acceptance C1 (today a 35 s `cpu_burn` job that pauses with no checkpoint) uses `paced_sim`, pauses, resumes and ends `succeeded` from the stored checkpoint, and a second test patches the source bundle and resumes it; both read the checkpoint rows through the public API and the store, as the smoke gate does.
- Consumes: G.2, C.1, W.4 for the patched resume.
- Produces: the two tests at pass 2 of #17.
- Owns: `packages/acceptance/**` named in section 3.
- Needs: G.2, C.1, W.4, K.4.
- Tier: T2.
- Acceptance criteria:
  - [ ] `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 nix develop -c just e2e -k c1` shows the job `paused` after the control pause with a checkpoint row, then `succeeded` after the resume with a result equal to `dsy_kernel.expected` and the resumed attempt's start `progress` equal to the checkpoint's (the real values are read, not recomputed by the code under test).
  - [ ] the patched-bundle test ends `succeeded` after a resume with a bundle that changes the workload's code and not its format, and shows the compile cache miss then the checkpoint restore.

### R.1 The retention rules proven, and the pause limit tied to them

- Scope: tests, not new numbers, under the defaults of Q4 and Q3: the reaper keeps the newest 2 checkpoints of a running task and all of those of a paused job (a paused status has no entry in `contracts/artifact/retention.yaml`); the first terminal clock starts at `terminal_at`; the pause limit ceiling is derived from the bucket expiry.
- Consumes: `contracts/artifact` v6, `contracts/state` v7.
- Produces: the tests, and a `contract-change` PR only if the captain moves a number.
- Owns: `packages/artifactreaper/**` and the two retention files after the pin.
- Needs: lane 0.
- Tier: T0, T1 for the store.
- Acceptance criteria:
  - [ ] `nix develop -c uv run --frozen python -m pytest packages/artifactreaper/tests -k checkpoint` shows 5 checkpoints of a running task pruned to 2 and 5 of a paused job kept whatever their age below the bucket expiry.
  - [ ] the derived ceiling test of W.5 and this issue agree on one source, and the reaper window of each terminal status is at most the bucket expiry (the existing rule of `retention.yaml`, shown by its own test).

### R.2 Alert rules and metrics

- Scope: alert rules in `deploy/obs/prometheus/rules/checkpoint.yaml` on `dsy_state_checkpoint_age_seconds` (older than 3 intervals [proposal]), `dsy_worker_checkpoint_upload_failures_total`, `dsy_workflow_checkpoint_fallbacks_total` and `dsy_workflow_pause_half_limit_total`, tested with `promtool`, and the runbook lines; R.2 also checks how the stack loads rule files so the new file is picked up.
- Consumes: the metric names of section 2, which lane 0 added to `contracts/instrumentation` v10.
- Produces: the rules.
- Owns: the R row.
- Needs: lane 0.
- Tier: T0.
- Acceptance criteria:
  - [ ] `nix develop -c promtool test rules deploy/obs/prometheus/rules/tests/checkpoint.yaml` passes with a series that crosses each threshold and one that does not.
  - [ ] each rule has an entry in `docs/runbooks/alerts.md` with its anchor (`nix develop -c scripts/check-links.sh`).

### E.1 The evidence harness and the worker kill

- Scope: `packages/acceptance/src/dsy_acceptance/checkpoint/` with a `kubectl` helper (delete a pod gracefully or with `--grace-period=0`, wait for its replacement), a job builder over `paced_sim`, and the first scenario: a worker kill loses at most one interval plus one heartbeat period; `scripts/checkpoint-e2e.sh` replaces the stub (lock rule of `method.md:95`, `/readyz` check, exit codes of section 2).
- Consumes: G, K and W merged.
- Produces: the module, the recipe and the helper that #15 later moves.
- Owns: the E row.
- Needs: G.2, K.4, W.3.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just checkpoint-e2e -k worker_kill` exits 0: a hard kill at about 50 percent of a 10-minute job, the job `succeeded`, and the progress at the first resumed attempt is at most one interval plus one heartbeat period below the guest's progress at the kill (both read from the events).
  - [ ] the same scenario with a graceful pod delete shows the final checkpoint equal to the guest's progress, so lost work is 0.
  - [ ] `nix develop -c just checkpoint-e2e` with no cluster exits 4 and names the endpoint, with no traceback.

### E.2 Patch and resume, corrupt head, unreadable format

- Scope: three scenarios: fail at 97 percent then patch and resume (a `fault` injected in a patched-out branch of `paced_sim`, the job pauses `retries-exhausted`, the source is patched, the resume finishes from the 97-percent checkpoint); a corrupt head falls back (the head object is overwritten in the store, the resume falls back to the previous one); an unreadable format is refused (a patch whose build info reads only a newer format, the job stays `paused`).
- Consumes: E.1, W.4, C.1.
- Produces: the scenarios `fail_at_97_patch_resume`, `corrupt_head_fallback`, `format_refused`.
- Owns: the E row.
- Needs: E.1.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just checkpoint-e2e -k fail_at_97` shows the job `paused` with reason `retries-exhausted` and a checkpoint at progress at least 0.96, then `succeeded` after the patched resume, with the resumed attempt's start progress equal to that checkpoint and total guest time below 15 percent of a straight run [estimate].
  - [ ] `nix develop -c just checkpoint-e2e -k corrupt_head` shows the fallback counter `to="previous"` incremented by 1 and the job `succeeded`.
  - [ ] `nix develop -c just checkpoint-e2e -k format_refused` shows the job `paused` with `checkpoint-format-unreadable` and the api status holding `CHECKPOINT_FORMAT_UNREADABLE`, no task started after the refusal, and the job `succeeded` after a patch that reads both formats.

### E.3 The compressed run: 30 simulated days in under an hour

- Scope: one `paced_sim` job of 30 simulated days at a pace set by the first measurement (about 2,160 [estimate]), the real checkpoint interval floored at 10 seconds (section 0.3), segments of 6 simulated hours, one pod kill at each simulated day boundary (29 kills between day 1 and day 30), graceful except one in ten, which is hard; the run records wall time, the number of kills, checkpoints, history events and the largest lost progress.
- Consumes: E.2.
- Produces: the proof of the epic's design case.
- Owns: the E row and the evidence folder.
- Needs: E.2.
- Tier: T2.
- Acceptance criteria:
  - [ ] `nix develop -c just checkpoint-e2e -k compressed_30d` ends `succeeded` in under 3,600 s with a result equal to the straight run's digest (computed by `dsy_kernel` for the same seed, not by the run).
  - [ ] the run records at least 29 kills, none of them ending the task, with the infrastructure cap unspent (shown by the budget in the status read), and the largest lost progress of any kill at most one interval plus one heartbeat period (about 20 s of real time, the bound of section 0.3).
  - [ ] the history of the job stays under `max_history_events`, and the count is printed.
  - [ ] if the first run exceeds the hour, the PR records the time per kill and the pace used, and the spec's section 8 is corrected; the pass line is not weakened.

## 5. Order, stubs and spikes

```
spec merged -> 0.1 -> 0.2 -> 0.3 ->  G.1 -> G.3 -> G.2 --------------+
                              |->  K.1 -> K.2 -> K.3 -> K.4 -------+
                              |->  W.1 -> W.2 -> W.3 -> W.4 -> W.5 +-> E.1 -> E.2 -> E.3
                              |->  R.1, R.2
                              |->  C.1; C.2 after G.2; C.3 after G.2, C.1, K.4, W.4
E.1 needs G.2, K.4, W.3; E.2 adds K.3, W.4, C.1; E.3 adds W.5
```

- Lane 0 merges first and alone (`method.md:57`): 0.1, 0.2 (seven PRs, each a `contract-change`) and 0.3 merge in order, and every other lane starts after 0.3.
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
- Phase 0: 1 worker (lane 0), about 1.5 days; the seven bump PRs are small and a bump waits for review, not for a worker.
- Phase 1: 5 workers in parallel, one each for G, K, W, R and C (C.2 and C.3 start when G.2 merges), about 2 to 3 days each; K and W are the longest.
- Phase 2: 1 worker (lane E), about 1 day of work and a few hours of cluster time, then the exit test by a different worker, about half a day.
- Host constraints: lanes 0, G, K, W, R and C run at T0 and T1 and need no cluster except for the T2 criteria of C.3 and lane E; those share the single-owner cluster under `/tmp/dsy-cluster.lock`, so the T2 work is serialized in time and each T2 criterion is run once per lane before its PR.
- Cost of the compressed run: 2,592,000 simulated seconds at a pace of 2,160 are about 20 minutes of compute, plus about 45 seconds per kill for 29 kills (the pod restart and the warm-up, decision D4 of the workers spec), plus the first backoff step of 10 s each, plus about 90 seconds more for each of the 3 hard kills (the 60 s heartbeat timeout): about 52 minutes against the 60-minute pass line, which is tight; E.3 may raise the pace to gain compute time and may not weaken the line.
- Cost of the soak slot: the 60-hour paced job of #16 holds one of the two simulate slots for 60 hours, and #16 weighs that.
- Lane issues: 17, plus 3 of lane E and 3 of lane 0, 23 in all.

## 9. Closure

Filled at close.
- Commit: <sha> on `main`, CI run <url>.
- Exit test: <the nine steps, the run record>.
- What was learned and what moved, including the answer to Q3 and any figure of section 0.3 that a measurement changed.
- Architecture note: `docs/architecture/07-pause-and-resume.drawio` refined, `scripts/export-diagrams.sh --check` clean.

Closure addenda, one dated line each, added after close when a `revisit` child issue is filed against this epic:
