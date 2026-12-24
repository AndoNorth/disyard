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

The exit test of epic #15 ran the whole catalogue on preset `ci` (observability on) and `node_loss` on preset `soak`.
All 63 ids have a record with `pass` or `not_reachable`, none failed, and no invariant is false in any of them.
The tables below are every record that ran over its bound or could not reach its state.

### Held, but slower than the bound

| Id | Preset | Recovery against the bound | Revisit |
| --- | --- | --- | --- |
| `control_in_outage` | ci | 242 s against 175 s (260 s in all) | [#1211](https://github.com/AndoNorth/disyard/issues/1211) |
| `node_loss` | soak | 364.5 s against 155 s as first estimated; the bound now includes the 300 s eviction toleration the API server adds to every pod and reads 455 s, which it holds | [#1212](https://github.com/AndoNorth/disyard/issues/1212) |
| `crash_window_manifest` | ci | 75.6 s against 75 s | [#1213](https://github.com/AndoNorth/disyard/issues/1213) |
| `crash_window_links` | ci | 84.8 s against 75 s | [#1213](https://github.com/AndoNorth/disyard/issues/1213) |
| `crash_window_start_ack` | ci | 175 s against 75 s | [#1213](https://github.com/AndoNorth/disyard/issues/1213) |
| `memory_oom` | ci | 38 s against 10 s; the kill is reached and classified `oom_killed` | [#1217](https://github.com/AndoNorth/disyard/issues/1217) |
| `aggregate_oom` | ci | 51.3 s against 10 s with the worker limit lowered to 300 MiB; the kill is reached and classified `aggregate_oom` | [#1217](https://github.com/AndoNorth/disyard/issues/1217) |
| `compile_oom` | ci | 15.7 s against 10 s; classified `compile_oom` | [#1217](https://github.com/AndoNorth/disyard/issues/1217) |
| `memory_pending` | ci | 1,970 s against 1,845 s, and the alert `DsyScheduleToStartBreached` did not fire | [#1215](https://github.com/AndoNorth/disyard/issues/1215) |
| `poison_message` | ci | 55.7 s against 30 s | [#1216](https://github.com/AndoNorth/disyard/issues/1216) |

### Not reachable

| Id | Why | Revisit |
| --- | --- | --- |
| `crash_window_rows` | the state was not observed within 120 s on preset `ci` | [#1213](https://github.com/AndoNorth/disyard/issues/1213) |
| `crash_window_publish` | the state was not observed within 120 s on preset `ci` | [#1213](https://github.com/AndoNorth/disyard/issues/1213) |
| `memory_unschedulable` | the dispatch API refuses a 1,025 MiB task at submit, so placement never sees it | [#1215](https://github.com/AndoNorth/disyard/issues/1215) |
| `node_loss` on `ci` | preset `ci` has one simulate node; the scenario runs on `soak` only | [#1212](https://github.com/AndoNorth/disyard/issues/1212) |

## Long-run evidence from the soak

The 72 h soak of epic #16 ran the platform at its caps with 14 disruptions, and its [result](characterization/soak-2026-12-20.md) is the long-run record of three guarantees.

| Criterion | Guarantee it observes | Result | Revisit |
| --- | --- | --- | --- |
| C1 | no accepted job is lost or doubled | held: 0 jobs lost or duplicated | |
| C2 | a job or task completes once | not held: the compile task of the 60 h job committed success on attempts 1 and 2; whether that followed the planned resume is unproven, the export now carries the event times that decide it | [#1232](https://github.com/AndoNorth/disyard/issues/1232) |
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
