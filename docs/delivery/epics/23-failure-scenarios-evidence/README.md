# Exit-test records of epic #15

The newest record of each catalogue id from the exit-test run. Recovery and bound are in seconds.

| Id | Preset | Verdict | Recovery | Bound | Over |
| --- | --- | --- | --- | --- | --- |
| `aggregate_input_lost` | ci | pass | 3.2 | 30.0 |  |
| `aggregate_killed` | ci | pass | 123.1 | 175.0 |  |
| `aggregate_oom` | ci | not_reachable |  | 10.0 |  |
| `api_killed_100k` | ci | pass | 91.9 | 945.0 |  |
| `broker_restart` | ci | pass | 36.6 | 75.0 |  |
| `bucket_write_role` | ci | pass |  | 5.0 |  |
| `cached_wasm_corrupt` | ci | pass | 16.1 | 120.0 |  |
| `cancel_batch` | ci | pass | 8.5 | 48.0 |  |
| `cancel_single` | ci | pass | 7.3 | 48.0 |  |
| `ckpt_compressed_30d` | ci | pass | 5.2 | 120.0 |  |
| `ckpt_corrupt_head_fallback` | ci | pass |  | 120.0 |  |
| `ckpt_engine_outage` | ci | pass | 70.3 | 120.0 |  |
| `ckpt_fail_at_97_patch_resume` | ci | pass |  | 120.0 |  |
| `ckpt_format_refused` | ci | pass |  | 120.0 |  |
| `ckpt_pause_resume` | ci | pass | 0.0 | 120.0 |  |
| `ckpt_random_kills` | ci | pass | 21.2 | 120.0 |  |
| `ckpt_rollout` | ci | pass | 0.0 | 120.0 |  |
| `ckpt_state_layout_change` | ci | pass |  | 120.0 |  |
| `ckpt_worker_kill` | ci | pass | 1.8 | 120.0 |  |
| `ckpt_worker_kill_graceful` | ci | pass | 0.0 | 120.0 |  |
| `compile_killed` | ci | pass | 86.5 | 235.0 |  |
| `compile_mirror_down` | ci | pass | 34.3 | 40.0 |  |
| `compile_oom` | ci | pass | 15.7 | 10.0 | yes |
| `compile_stampede` | ci | pass | 41.6 | 240.0 |  |
| `control_in_outage` | ci | pass | 242.1 | 175.0 | yes |
| `crash_window_answer` | ci | pass | 74.9 | 75.0 |  |
| `crash_window_claim` | ci | pass | 27.2 | 75.0 |  |
| `crash_window_grant` | ci | pass | 7.5 | 75.0 |  |
| `crash_window_links` | ci | pass | 84.8 | 75.0 | yes |
| `crash_window_manifest` | ci | pass | 75.6 | 75.0 | yes |
| `crash_window_publish` | ci | not_reachable |  | 75.0 |  |
| `crash_window_receipt` | ci | pass | 73.1 | 75.0 |  |
| `crash_window_rows` | ci | not_reachable |  | 75.0 |  |
| `crash_window_start_ack` | ci | pass | 175.4 | 75.0 | yes |
| `engine_appdb_long` | ci | pass | 128.6 | 165.0 |  |
| `engine_appdb_short` | ci | pass | 35.5 | 75.0 |  |
| `engine_tempdb_long` | ci | pass | 134.6 | 235.0 |  |
| `engine_tempdb_short` | ci | pass | 33.4 | 75.0 |  |
| `engine_temporal_long` | ci | pass | 145.7 | 235.0 |  |
| `engine_temporal_short` | ci | pass | 35.6 | 75.0 |  |
| `flood` | ci | pass |  | 720.0 |  |
| `intake_redelivery` | ci | pass | 9.8 | 75.0 |  |
| `lost_completion` | ci | pass | 50.6 | 115.0 |  |
| `malformed_block` | ci | pass | 4.9 | 60.0 |  |
| `memory_oom` | ci | pass | 38.2 | 10.0 | yes |
| `memory_pending` | ci | pass | 1969.5 | 1845.0 | yes |
| `memory_unschedulable` | ci | not_reachable |  | 10.0 |  |
| `node_loss` | soak | pass | 364.5 | 455.0 |  |
| `poison_message` | ci | pass | 55.7 | 30.0 | yes |
| `poison_previous_major` | ci | pass | 1.5 | 30.0 |  |
| `poison_replay_terminal` | ci | pass | 2.6 | 30.0 |  |
| `poison_schema_invalid` | ci | pass | 1.6 | 30.0 |  |
| `poison_task` | ci | pass | 64.9 | 70.0 |  |
| `rollout_pool_worker` | ci | pass | 42.7 | 55.0 |  |
| `rollout_workflow_worker` | ci | pass | 1.3 | 75.0 |  |
| `scheduler_restart` | ci | pass | 13.9 | 55.0 |  |
| `store_corrupt` | ci | pass |  | 30.0 |  |
| `store_down` | ci | pass | 42.0 | 165.0 |  |
| `terminate_batch` | ci | pass | 8.4 | 48.0 |  |
| `terminate_single` | ci | pass | 7.1 | 48.0 |  |
| `worker_crash_graceful` | ci | pass | 40.5 | 55.0 |  |
| `worker_crash_hard` | ci | pass | 70.9 | 115.0 |  |
| `worker_restart` | ci | pass | 40.5 | 55.0 |  |
