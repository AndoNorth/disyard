# Guarantees

What the platform promises when parts of it fail, and the failure scenarios that observe each promise.
Every id below is an entry of [contracts/scenario/catalogue.yaml](../contracts/scenario/catalogue.yaml), the scenario contract of [contracts/scenario](../contracts/scenario/README.md), and `scripts/check-guarantees.sh` fails when one is not there.
A scenario holds a guarantee when its run record has `verdict: pass`; the run is `just failures -k <id>`, see the [scenario contract](../contracts/scenario/README.md#record).
The tables list the scenarios that observe a guarantee, not a proof that it holds: a guarantee is shown only by the records of a run.

The [manual drills](runbooks/drills/README.md) are the observable half of the same ground, and each is linked from the id of the scenario it observes in the Drill column, or listed under [Drills without a scenario](#drills-without-a-scenario).
An engine outage on purpose is the [engine maintenance procedure](runbooks/engine-maintenance.md).

## Guarantee 1: no accepted job is lost

An accepted job reaches a terminal state or is still running, and the accepted count never drops, whichever intake, control or engine component fails.
The invariant is `no_job_lost`, which every scenario checks; the table lists the ones aimed at it: intake, admission's crash windows, the engines, control and cancellation.

| Id | Scenario | Lane issue | Drill |
| --- | --- | --- | --- |
| `broker_restart` | broker restart | N.1 | [Broker down](runbooks/drills/broker-down.md) |
| `intake_redelivery` | intake redelivery | N.1 |  |
| `crash_window_manifest` | controller crash windows | N.3 |  |
| `crash_window_links` | controller crash windows | N.3 |  |
| `crash_window_rows` | controller crash windows | N.3 |  |
| `crash_window_answer` | controller crash windows | N.3 |  |
| `crash_window_publish` | controller crash windows | N.3 |  |
| `crash_window_receipt` | controller crash windows | N.3 |  |
| `crash_window_claim` | controller crash windows | N.3 | [Container restart](runbooks/drills/container-restart.md) |
| `crash_window_start_ack` | controller crash windows | N.3 |  |
| `crash_window_grant` | controller crash windows | N.3 |  |
| `poison_message` | poison intake message | N.2 | [Dead letter](runbooks/drills/dead-letter.md) |
| `poison_replay_terminal` | poison intake message | N.2 |  |
| `poison_previous_major` | poison intake message | N.2 |  |
| `poison_schema_invalid` | poison intake message | N.2 |  |
| `scheduler_restart` | scheduler restart | X.2 |  |
| `engine_temporal_short` | engine outage | E.1 |  |
| `engine_temporal_long` | engine outage | E.1 | [Temporal down](runbooks/drills/temporal-down.md) |
| `engine_appdb_short` | engine outage | E.1 |  |
| `engine_appdb_long` | engine outage | E.1 |  |
| `engine_tempdb_short` | engine outage | E.1 |  |
| `engine_tempdb_long` | engine outage | E.1 |  |
| `control_in_outage` | control during outage | E.2 |  |
| `api_killed_100k` | control during outage | E.2 |  |
| `node_loss` | node loss | X.5 |  |
| `store_down` | artifact unavailable or corrupt | A.1 | [Object store down](runbooks/drills/object-store-down.md) |
| `cancel_single` | cancellation | N.4 |  |
| `cancel_batch` | cancellation | N.4 |  |
| `terminate_single` | cancellation | N.4 |  |
| `terminate_batch` | cancellation | N.4 |  |

## Guarantee 2: every admitted task eventually runs

The flood and every outage end with each admitted task run (invariant `every_admitted_task_ran`), including after a worker, a node or a rollout takes a running task away.
A Temporal or Temporal database outage longer than the heartbeat timeout also takes the running tasks away, and each runs again as a new attempt.
An app database outage of the same length takes none away, because the heartbeats do not need that database: `engine_appdb_long` checks that nothing re-runs.

| Id | Scenario | Lane issue | Drill |
| --- | --- | --- | --- |
| `flood` | flood | X.2 |  |
| `engine_temporal_short` | engine outage | E.1 |  |
| `engine_temporal_long` | engine outage | E.1 | [Temporal down](runbooks/drills/temporal-down.md) |
| `engine_appdb_short` | engine outage | E.1 |  |
| `engine_appdb_long` | engine outage | E.1 |  |
| `engine_tempdb_short` | engine outage | E.1 |  |
| `engine_tempdb_long` | engine outage | E.1 |  |
| `compile_stampede` | compile stampede | A.2 |  |
| `worker_crash_hard` | worker crash mid task | X.1 |  |
| `worker_crash_graceful` | worker crash mid task | X.1 |  |
| `worker_restart` | worker restart | X.1 |  |
| `rollout_workflow_worker` | worker rollout with open jobs | X.4 |  |
| `rollout_pool_worker` | worker rollout with open jobs | X.4 |  |
| `memory_pending` | insufficient memory | X.3 |  |
| `node_loss` | node loss | X.5 |  |
| `lost_completion` | lost completion | X.1 |  |

## Guarantee 3: a task's effects are idempotent per attempt

No job is started or completed twice (`no_job_doubled`), and outputs and summaries are scoped to the attempt that wrote them, so a stale attempt is fenced (`outputs_per_attempt`).
These are the scenarios that check the second invariant.

| Id | Scenario | Lane issue | Drill |
| --- | --- | --- | --- |
| `worker_crash_hard` | worker crash mid task | X.1 |  |
| `worker_crash_graceful` | worker crash mid task | X.1 |  |
| `worker_restart` | worker restart | X.1 |  |
| `lost_completion` | lost completion | X.1 |  |
| `flood` | flood | X.2 |  |
| `engine_temporal_short` | engine outage | E.1 |  |
| `engine_temporal_long` | engine outage | E.1 | [Temporal down](runbooks/drills/temporal-down.md) |
| `engine_appdb_short` | engine outage | E.1 |  |
| `engine_appdb_long` | engine outage | E.1 |  |
| `engine_tempdb_short` | engine outage | E.1 |  |
| `engine_tempdb_long` | engine outage | E.1 |  |
| `store_down` | artifact unavailable or corrupt | A.1 | [Object store down](runbooks/drills/object-store-down.md) |
| `store_corrupt` | artifact unavailable or corrupt | A.1 |  |
| `cached_wasm_corrupt` | cached wasm corrupt or missing | A.2 |  |
| `compile_killed` | compile worker killed | A.2 |  |
| `malformed_block` | malformed result block | A.3 |  |
| `aggregate_input_lost` | aggregate input lost | A.3 |  |
| `aggregate_killed` | aggregate worker killed | A.3 |  |
| `ckpt_worker_kill` | worker crash mid task | C.1 |  |
| `ckpt_worker_kill_graceful` | worker restart | C.1 |  |
| `ckpt_fail_at_97_patch_resume` | poison task | C.1 |  |
| `ckpt_corrupt_head_fallback` | artifact unavailable or corrupt | C.1 |  |
| `ckpt_format_refused` | artifact unavailable or corrupt | C.1 |  |
| `ckpt_compressed_30d` | worker crash mid task | C.1 |  |
| `ckpt_engine_outage` | engine outage | C.2 |  |
| `ckpt_rollout` | worker rollout with open jobs | C.2 |  |
| `ckpt_random_kills` | worker crash mid task | C.2 |  |
| `ckpt_pause_resume` | control during outage | C.2 |  |
| `ckpt_state_layout_change` | worker rollout with open jobs | C.2 |  |

## Guarantee 4: a checkpointed task loses at most one checkpoint interval

A checkpointed task loses at most one checkpoint interval plus one heartbeat period (invariant `ckpt_loss_within_interval`).
These scenarios wait for the checkpoint contract and the lane C of epic #15.

| Id | Scenario | Lane issue | Drill |
| --- | --- | --- | --- |
| `ckpt_worker_kill` | worker crash mid task | C.1 |  |
| `ckpt_worker_kill_graceful` | worker restart | C.1 |  |
| `ckpt_fail_at_97_patch_resume` | poison task | C.1 |  |
| `ckpt_corrupt_head_fallback` | artifact unavailable or corrupt | C.1 |  |
| `ckpt_format_refused` | artifact unavailable or corrupt | C.1 |  |
| `ckpt_compressed_30d` | worker crash mid task | C.1 |  |
| `ckpt_engine_outage` | engine outage | C.2 |  |
| `ckpt_rollout` | worker rollout with open jobs | C.2 |  |
| `ckpt_random_kills` | worker crash mid task | C.2 |  |
| `ckpt_pause_resume` | control during outage | C.2 |  |
| `ckpt_state_layout_change` | worker rollout with open jobs | C.2 |  |

## Not held or not reachable

A missing alert or a slow recovery is a `revisit` issue and does not stop the epic; only a broken invariant does.
A scenario that cannot reach its state on a preset records `not_reachable` with the measured peak or the refusal, and it is not proven there.
Each item carries its revisit link.

The newest records come from the whole-catalogue run of 2026-12-24 on preset `ci` (observability on), `api_killed_100k`, `compile_killed`, `store_corrupt`, `aggregate_input_lost`, `aggregate_oom` and `aggregate_killed` from their runs of 2026-12-25 on the same preset, and `node_loss` from its soak record on preset `soak`.
Every id has a record with `pass` or `not_reachable`.

`aggregate_oom` failed one of eleven runs earlier on 2026-12-25: the exec readiness probe started a process in the worker container at its lowered limit, the kernel killed the worker with the aggregate child, and the attempt ended as a heartbeat timeout.
The probe now asks the worker over HTTP, and a task's processes are the OOM killer's first choice, so the next ten runs passed with one kernel kill each, of the child alone.
`store_corrupt` failed its 2026-12-24 record on a 90 s wait for chain a's simulate result: both chains share one compile, whichever asks first builds and simulates first on the one-slot worker, and chain b first delayed that result to about 108-120 s.
The job now places one task at a time and the wait is 180 s; four runs of 2026-12-25 passed.
The tables below are every record that ran over its bound or could not reach its state.

### Held, but slower than the bound

| Id | Preset | Recovery against the bound | Revisit |
| --- | --- | --- | --- |
| `memory_oom` | ci | 46.3 s against 45 s; the kill is reached and classified `oom_killed` | [#1217](https://github.com/AndoNorth/disyard/issues/1217) |
| `memory_pending` | ci | 1,901 s against 1,845 s; the alert `DsyScheduleToStartBreached` fired | [#1215](https://github.com/AndoNorth/disyard/issues/1215) |

### Not reachable

| Id | Why | Revisit |
| --- | --- | --- |
| `node_loss` on `ci` | preset `ci` has one simulate node; the scenario runs on `soak` only | [#1212](https://github.com/AndoNorth/disyard/issues/1212) |

## Long-run evidence from the soak

The 72 h soak of epic #16 ran the platform at its caps with 14 disruptions planned, of which only the 2 `worker_crash_hard` entries were injected ([#1276](https://github.com/AndoNorth/disyard/issues/1276)), and its [result](characterization/soak-2026-12-20.md) is the long-run record of three guarantees.

| Criterion | Guarantee it observes | Result | Revisit |
| --- | --- | --- | --- |
| C1 | no accepted job is lost or doubled | held: 0 jobs lost or duplicated | |
| C2 | a job or task completes once | not held as the soak counted it, and the count was wrong: a resumed patch run commits each changed compile task again, once per resume, and C2 counted that second commit as a double. On `ci`, `ckpt_fail_at_97_patch_resume` committed `sim` once, attempt 3 after `job.resumed`, and the job succeeded once. C2 now allows one further commit of a task per `job.resumed` between the commits; whether the 60 h job's attempt 2 of `c0-build` followed its resume stays unproven until a soak's export, which now carries the event times, is read | [#1232](https://github.com/AndoNorth/disyard/issues/1232) |
| C13 | a crash loses at most one checkpoint interval plus one heartbeat of progress | not measured: C13 read the last indexed checkpoint, 32.5 intervals before the hard crash at 29.7 h, and the index is written once per segment by design; C13 now reads the checkpoint the next attempt resumed from, and the next soak measures it | [#1234](https://github.com/AndoNorth/disyard/issues/1234) |

## Drills without a scenario

These drills break a component that the platform's alerts watch, which epic #13 owns, and no catalogue entry observes them. They are not deleted.

| Drill | Why there is no scenario |
| --- | --- |
| [Pool worker down](runbooks/drills/pool-worker-down.md) | the finding is that no alert fires, which belongs to the alert rules of #13 |
| [Admission down](runbooks/drills/admission-down.md) | the intake stall alert, owned by #13 |
| [State exporter down](runbooks/drills/state-exporter-down.md) | an observability component |
| [Telemetry collector down](runbooks/drills/telemetry-collector-down.md) | an observability component |
| [Prometheus down](runbooks/drills/prometheus-down.md) | an observability component |

`no scenario` applies to all five.
