# Exit-test records of epic #15

The newest record of each catalogue id. Recovery and bound are in seconds; a failed row's recovery is what its record measured before it stopped.
Most rows come from the whole-catalogue run of 2026-12-24 on preset `ci` (observability on). The rows that differ:

- `engine_tempdb_long` takes the rerun of 2026-12-25.
- `api_killed_100k` takes its run of 2026-12-25 after its resend was fixed to send the call again until every entry is answered.
- `aggregate_input_lost`, `aggregate_oom` and `aggregate_killed` take their runs of 2026-12-25, after their scenarios got a timeout above their waits, `aggregate_killed` deleted the pod Temporal showed running the attempt, and `aggregate_oom` read its memory from outside the worker's cgroup. In the whole-catalogue run the first two stopped at the 300 s test timeout and wrote no record. Of the eleven `aggregate_oom` runs that day with the scenario as it stands, one failed: an exec into the worker container at its lowered limit made the kernel kill the worker with the aggregate child. Its row takes the last of ten later runs, all passed, after the readiness probe moved to HTTP and a task's processes became the OOM killer's first choice; each had one kernel kill, of the child alone.
- `store_corrupt` takes its run of 2026-12-25. Its 2026-12-24 record failed on a 90 s wait: both chains share one compile, so the chain that asked first built and simulated first on the one-slot worker, and when that was chain b, chain a's result landed at about 108-120 s. The job now sets `max_parallel` 1, which orders a-build, a-sim, b-build, b-sim, agg, and waits 180 s for the result. Four runs passed, each in 115-118 s with one `aggregate_input_corrupt` failure. `aggregate_input_lost` has the same layout and takes the same `max_parallel` 1; its two runs passed.
- `compile_killed` takes its run of 2026-12-25, after its scenario waited for Temporal to show the build attempt started on the compile worker pod before deleting it. All eleven runs that day with the scenario as it stands passed, each with the first attempt ended by its heartbeat timeout and the build run again once.
- `memory_pending` and `memory_unschedulable` take their run of 2026-12-27. `memory_pending` now scales the simulate pool back as soon as it sees the re-schedule and reads the alert after the job ended, so the alert's wait is no longer in its recovery. Its bound counts the steps its record times after the 1,800 s timeout: the new pod starting the task, the cold attempt that compiles the component into the pod's empty module cache, and the aggregate with the workflow's close. The bound allows 100 s after the timeout, each step's slowest of three timed runs rounded up; those runs took 50.9 to 93.2 s after the timeout, and the recorded run 69.2 s. One run between them failed its check that the first wait lasts 1,800 s, because two polled sightings read 1,799.8 s apart; the check now reads Temporal's own times.
- `node_loss` keeps its 2026-12-19 record. It runs only on preset `soak`, so its row is that soak record; the 2026-12-24 `ci` run recorded it `not_reachable`, as expected on one simulate node.

| Id | Preset | Verdict | Recovery | Bound | Over |
| --- | --- | --- | --- | --- | --- |
| `aggregate_input_lost` | ci | pass | 3.4 | 30.0 |  |
| `aggregate_killed` | ci | pass | 110.1 | 175.0 |  |
| `aggregate_oom` | ci | pass | 35.8 | 60.0 |  |
| `api_killed_100k` | ci | pass | 85.3 | 945.0 |  |
| `broker_restart` | ci | pass | 32.5 | 75.0 |  |
| `bucket_write_role` | ci | pass |  | 5.0 |  |
| `cached_wasm_corrupt` | ci | pass | 14.7 | 120.0 |  |
| `cancel_batch` | ci | pass | 8.5 | 48.0 |  |
| `cancel_single` | ci | pass | 8.5 | 48.0 |  |
| `ckpt_compressed_30d` | ci | pass | 5.2 | 120.0 |  |
| `ckpt_corrupt_head_fallback` | ci | pass |  | 120.0 |  |
| `ckpt_engine_outage` | ci | pass | 70.7 | 120.0 |  |
| `ckpt_fail_at_97_patch_resume` | ci | pass |  | 120.0 |  |
| `ckpt_format_refused` | ci | pass |  | 120.0 |  |
| `ckpt_pause_resume` | ci | pass | 0.0 | 120.0 |  |
| `ckpt_random_kills` | ci | pass | 0.0 | 120.0 |  |
| `ckpt_rollout` | ci | pass | 0.0 | 120.0 |  |
| `ckpt_state_layout_change` | ci | pass |  | 120.0 |  |
| `ckpt_worker_kill` | ci | pass | 4.2 | 120.0 |  |
| `ckpt_worker_kill_graceful` | ci | pass | 0.0 | 120.0 |  |
| `compile_killed` | ci | pass | 83.2 | 235.0 |  |
| `compile_mirror_down` | ci | pass | 33.2 | 40.0 |  |
| `compile_oom` | ci | pass | 15.0 | 20.0 |  |
| `compile_stampede` | ci | pass | 42.1 | 240.0 |  |
| `control_in_outage` | ci | pass | 61.2 | 175.0 |  |
| `crash_window_answer` | ci | pass | 96.8 | 155.0 |  |
| `crash_window_claim` | ci | pass | 30.9 | 75.0 |  |
| `crash_window_grant` | ci | pass | 3.4 | 75.0 |  |
| `crash_window_links` | ci | pass | 123.8 | 155.0 |  |
| `crash_window_manifest` | ci | pass | 87.9 | 155.0 |  |
| `crash_window_publish` | ci | pass | 111.7 | 155.0 |  |
| `crash_window_receipt` | ci | pass | 92.7 | 155.0 |  |
| `crash_window_rows` | ci | pass | 96.3 | 155.0 |  |
| `crash_window_start_ack` | ci | pass | 171.8 | 245.0 |  |
| `engine_appdb_long` | ci | pass | 125.5 | 165.0 |  |
| `engine_appdb_short` | ci | pass | 35.5 | 75.0 |  |
| `engine_tempdb_long` | ci | pass | 137.8 | 235.0 |  |
| `engine_tempdb_short` | ci | pass | 36.7 | 75.0 |  |
| `engine_temporal_long` | ci | pass | 145.1 | 235.0 |  |
| `engine_temporal_short` | ci | pass | 46.0 | 75.0 |  |
| `flood` | ci | pass |  | 720.0 |  |
| `intake_redelivery` | ci | pass | 9.9 | 75.0 |  |
| `lost_completion` | ci | pass | 50.7 | 115.0 |  |
| `malformed_block` | ci | pass | 4.1 | 60.0 |  |
| `memory_oom` | ci | pass | 46.3 | 45.0 | yes |
| `memory_pending` | ci | pass | 1869.1 | 1900.0 |  |
| `memory_unschedulable` | ci | pass |  | 10.0 |  |
| `node_loss` | soak | pass | 364.5 | 455.0 |  |
| `poison_message` | ci | pass | 3.0 | 30.0 |  |
| `poison_previous_major` | ci | pass | 1.8 | 30.0 |  |
| `poison_replay_terminal` | ci | pass | 5.6 | 30.0 |  |
| `poison_schema_invalid` | ci | pass | 0.5 | 30.0 |  |
| `poison_task` | ci | pass | 60.8 | 70.0 |  |
| `rollout_pool_worker` | ci | pass | 41.8 | 55.0 |  |
| `rollout_workflow_worker` | ci | pass | 1.6 | 75.0 |  |
| `scheduler_restart` | ci | pass | 16.3 | 55.0 |  |
| `store_corrupt` | ci | pass |  | 30.0 |  |
| `store_down` | ci | pass | 12.2 | 165.0 |  |
| `terminate_batch` | ci | pass | 8.1 | 48.0 |  |
| `terminate_single` | ci | pass | 7.8 | 48.0 |  |
| `worker_crash_graceful` | ci | pass | 43.6 | 55.0 |  |
| `worker_crash_hard` | ci | pass | 71.1 | 115.0 |  |
| `worker_restart` | ci | pass | 41.6 | 55.0 |  |
