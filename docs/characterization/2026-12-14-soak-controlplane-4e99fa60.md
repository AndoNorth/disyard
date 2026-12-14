# controlplane on soak, wsl-8c-23g, 2026-12-14

Kind: **baseline**. Flags: `cpu_throttled`, `shared_daemon`, `single_run`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-14-soak-controlplane-4e99fa60` |
| git sha | `4e99fa60a960c89511d5074549c2017764fe5d9c` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | soak, file `3e92955c3500f63e6cfc6fce7168074c7fe49de4eec6f836630e3b2628039e13` |
| nodes | control-plane 1 x 1 CPUs, 1536 MiB; infra 1 x 2 CPUs, 8192 MiB; obs 1 x 0.5 CPUs, 1536 MiB; compile 1 x 0.5 CPUs, 1536 MiB; simulate 2 x 0.5 CPUs, 1024 MiB; aggregate 1 x 0.5 CPUs, 1536 MiB |
| load | characterize-controlplane, fixed, `46531753849ea30dc675cfecf22da6361141f9d07ade7fde927c5435d299e498` |
| host class | wsl-8c-23g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 24034 MiB |
| slots | compile 1, simulate 1 |
| caps | open 2000, global 1000, short 1000, long 100 |
| quotas | acme 1000, e2e 1000, steady 400, flood 1000, long 100 |
| heartbeat | 60 s |
| checkpoint interval | 600 s |
| scenario | `46531753849ea30dc675cfecf22da6361141f9d07ade7fde927c5435d299e498`, seeds 16301 |
| cache state | warm |
| quiet check | passed |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| n1000_accept_s | s | 1 | 0.791872 | 0.791872 | 0.791872 | 0.791872 | `ledger: first call sent to last answer` |
| n1000_accept_entries_per_s | jobs/s | 1 | 1262.830317 | 1262.830317 | 1262.830317 | 1262.830317 | `ledger` |
| n1000_largest_call_entries | entries | 1 | 1000 | 1000 | 1000 | 1000 | `ledger: request lines` |
| n1000_control_single_job_s | s | 1 | 0.405081 | 0.405081 | 0.405081 | 0.405081 | `dsy-load control cancel of one job at the full depth, wall time` |
| n1000_control_batch_s | s | 1 | 28.306102 | 28.306102 | 28.306102 | 28.306102 | `dsy-load control cancel of the whole batch, wall time` |
| n1000_drain_s | s | 1 | 40.908583 | 40.908583 | 40.908583 | 40.908583 | `dsy-load reconcile --wait after the cancel` |
| n1000_event_rows_per_job | rows | 1 | 0 | 0 | 0 | 0 | `pg_stat_user_tables n_tup_ins of the event tables over the batch size` |
| n1000_accepted_job_inserts_per_s | rows/s | 1 | 14.144459 | 14.144459 | 14.144459 | 14.144459 | `pg_stat_user_tables n_tup_ins of accepted_job over the submit window` |
| n1000_history_events_per_workflow | events | 1 | 22.425234 | 22.425234 | 22.425234 | 22.425234 | `dsy_workflow_history_events gain: events per workflow that ran; a job cancelled before admission has no workflow` |
| n1000_backlog_age_s | s | 1 | 16.810576 | 16.810576 | 16.810576 | 16.810576 | `approximate_backlog_age_seconds` |
| n1000_ledger_oldest_accepted_s | s | 1 | 54.634933 | 54.634933 | 54.634933 | 54.634933 | `ledger: age of the first accepted job when the backlog was read` |
| n1000_ingest_lag_s | s | 11 | 0.529 | 12.944 | 12.944 | 12.944 | `max(dsy_state_event_ingest_lag_seconds)` |
| n1000_outbox_oldest_s | s | 11 | 0 | 12.99061 | 12.99061 | 12.99061 | `max(dsy_control_outbox_oldest_seconds)` |
| n1000_outbox_jobs | jobs | 11 | 0 | 180 | 180 | 180 | `max(dsy_control_outbox_jobs)` |
| n1000_unpublished_jobs | jobs | 11 | 15 | 810 | 810 | 810 | `max(dsy_dispatch_unpublished_jobs)` |
| n1000_accepted_jobs_per_s | jobs/s | 11 | 0 | 33.236946 | 33.236946 | 33.236946 | `sum(rate(dsy_dispatch_jobs_total{outcome="accepted"}[1m]))` |
| n1000_task_pulls_per_s | pulls/s | 11 | 23.7 | 26.1 | 28.2 | 28.433333 | `sum(rate(poll_success[1m]))` |
| n1000_dispatch_cpu_cores | cores | 9 | 0.081496 | 0.111675 | 0.117745 | 0.118419 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dispatch-.*",container!=""}[1m]))` |
| n10000_accept_s | s | 1 | 78.809351 | 78.809351 | 78.809351 | 78.809351 | `ledger: first call sent to last answer` |
| n10000_accept_entries_per_s | jobs/s | 1 | 126.888496 | 126.888496 | 126.888496 | 126.888496 | `ledger` |
| n10000_largest_call_entries | entries | 1 | 10000 | 10000 | 10000 | 10000 | `ledger: request lines` |
| n10000_control_single_job_s | s | 1 | 0.984005 | 0.984005 | 0.984005 | 0.984005 | `dsy-load control cancel of one job at the full depth, wall time` |
| n10000_control_batch_s | s | 1 | 309.977073 | 309.977073 | 309.977073 | 309.977073 | `dsy-load control cancel of the whole batch, wall time` |
| n10000_drain_s | s | 1 | 66.721442 | 66.721442 | 66.721442 | 66.721442 | `dsy-load reconcile --wait after the cancel` |
| n10000_event_rows_per_job | rows | 1 | 0 | 0 | 0 | 0 | `pg_stat_user_tables n_tup_ins of the event tables over the batch size` |
| n10000_accepted_job_inserts_per_s | rows/s | 1 | 103.251396 | 103.251396 | 103.251396 | 103.251396 | `pg_stat_user_tables n_tup_ins of accepted_job over the submit window` |
| n10000_history_events_per_workflow | events | 1 | 22.379929 | 22.379929 | 22.379929 | 22.379929 | `dsy_workflow_history_events gain: events per workflow that ran; a job cancelled before admission has no workflow` |
| n10000_backlog_age_s | s | 1 | 29.768789 | 29.768789 | 29.768789 | 29.768789 | `approximate_backlog_age_seconds` |
| n10000_ledger_oldest_accepted_s | s | 1 | 80.430923 | 80.430923 | 80.430923 | 80.430923 | `ledger: age of the first accepted job when the backlog was read` |
| n10000_ingest_lag_s | s | 33 | 0.052 | 0.081 | 0.298 | 0.298 | `max(dsy_state_event_ingest_lag_seconds)` |
| n10000_outbox_oldest_s | s | 33 | 1.25655 | 3.705918 | 5.610334 | 5.610334 | `max(dsy_control_outbox_oldest_seconds)` |
| n10000_outbox_jobs | jobs | 33 | 4 | 23.6 | 38 | 38 | `max(dsy_control_outbox_jobs)` |
| n10000_unpublished_jobs | jobs | 33 | 2104 | 7802 | 8755 | 8755 | `max(dsy_dispatch_unpublished_jobs)` |
| n10000_accepted_jobs_per_s | jobs/s | 33 | 0 | 60 | 200 | 200 | `sum(rate(dsy_dispatch_jobs_total{outcome="accepted"}[1m]))` |
| n10000_task_pulls_per_s | pulls/s | 33 | 18.333333 | 21.333333 | 25.233333 | 25.233333 | `sum(rate(poll_success[1m]))` |
| n10000_dispatch_cpu_cores | cores | 28 | 0.154179 | 0.189679 | 0.239709 | 0.244116 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dispatch-.*",container!=""}[1m]))` |

## Repeats

1 run(s), median run 1, spread 0%.

## Comparison

No previous baseline of this preset and host class.

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
