# controlplane on soak, wsl-8c-23g, 2026-12-15

Kind: **baseline**. Flags: `cpu_throttled`, `single_run`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-15-soak-controlplane-a368929a` |
| git sha | `a368929a7b3aea94664e3fcf3fd70be67a29d00a` |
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
| n100000_accept_s | s | 1 | 421.71146 | 421.71146 | 421.71146 | 421.71146 | `ledger: first call sent to last answer` |
| n100000_accept_entries_per_s | jobs/s | 1 | 237.12896 | 237.12896 | 237.12896 | 237.12896 | `ledger` |
| n100000_largest_call_entries | entries | 1 | 100000 | 100000 | 100000 | 100000 | `ledger: request lines` |
| n100000_control_single_job_s | s | 1 | 1.109656 | 1.109656 | 1.109656 | 1.109656 | `dsy-load control cancel of one job at the full depth, wall time` |
| n100000_control_batch_s | s | 1 | 1887.539486 | 1887.539486 | 1887.539486 | 1887.539486 | `dsy-load control cancel of the whole batch, wall time` |
| n100000_drain_s | s | 1 | 1453.595845 | 1453.595845 | 1453.595845 | 1453.595845 | `dsy-load reconcile --wait after the cancel` |
| n100000_event_rows_per_job | rows | 1 | 0 | 0 | 0 | 0 | `pg_stat_user_tables n_tup_ins of the event tables over the batch size` |
| n100000_accepted_job_inserts_per_s | rows/s | 1 | 227.717397 | 227.717397 | 227.717397 | 227.717397 | `pg_stat_user_tables n_tup_ins of accepted_job over the submit window` |
| n100000_history_events_per_workflow | events | 1 | 30.819059 | 30.819059 | 30.819059 | 30.819059 | `dsy_workflow_history_events gain: events per workflow that ran; a job cancelled before admission has no workflow` |
| n100000_backlog_age_s | s | 1 | 307.22395 | 307.22395 | 307.22395 | 307.22395 | `approximate_backlog_age_seconds` |
| n100000_ledger_oldest_accepted_s | s | 1 | 423.248033 | 423.248033 | 423.248033 | 423.248033 | `ledger: age of the first accepted job when the backlog was read` |
| n100000_ingest_lag_s | s | 254 | 0.073 | 968.25 | 1258.79 | 8705.521 | `max(dsy_state_event_ingest_lag_seconds)` |
| n100000_outbox_oldest_s | s | 254 | 0 | 1.076798 | 8.799508 | 17.032549 | `max(dsy_control_outbox_oldest_seconds)` |
| n100000_outbox_jobs | jobs | 254 | 0 | 3.7 | 107 | 191 | `max(dsy_control_outbox_jobs)` |
| n100000_unpublished_jobs | jobs | 254 | 9740 | 80718.4 | 97047 | 97957 | `max(dsy_dispatch_unpublished_jobs)` |
| n100000_accepted_jobs_per_s | jobs/s | 254 | 0 | 56.666667 | 300 | 333.333333 | `sum(rate(dsy_dispatch_jobs_total{outcome="accepted"}[1m]))` |
| n100000_task_pulls_per_s | pulls/s | 254 | 21.366667 | 26.146667 | 41.866667 | 44.7 | `sum(rate(poll_success[1m]))` |
| n100000_dispatch_cpu_cores | cores | 243 | 0.137663 | 0.249409 | 0.316134 | 0.321827 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dispatch-.*",container!=""}[1m]))` |

## Repeats

1 run(s), median run 1, spread 0%.

## Comparison

No previous baseline of this preset and host class.

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
