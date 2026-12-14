# controlplane on soak, 2026-12-14

Run `2026-12-14-soak-controlplane-4e99fa60` at `4e99fa60` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 1 repeats, median run 1, spread 0.0%; flags: cpu_throttled, shared_daemon, single_run.

Slots: {'compile': 1, 'simulate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Batches

| size | accept (s) | calls | largest call | event rows per job | control one job (s) | control batch (s) | drain (s) | quiet |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1,000 | 0.8 | 1 | 1,000 | 0.0 | 0.4 | 28.3 | 41 | yes |
| 10,000 | 78.8 | 1 | 10,000 | 0.0 | 1.0 | 310.0 | 67 | yes |

The load CLI exit test accepted 100,000 jobs in 145.3 s and 149.2 s (`docs/delivery/epics/21-load-cli-evidence/final/README.md`), the figure to set beside the accept column.
The client sends each call as a chunked body of 16,384 bytes a chunk; the API takes at most 100,000 entries in one call.

Backlog freshness at 1,000 jobs: `approximate_backlog_age_seconds` 16.810576158 s against 55 s for the ledger's oldest accepted job.
Reconcile: {'completed': 14, 'duplicated': 0, 'failed_expected': 0, 'in_progress': 0, 'lost': 0, 'paused_expected': 0, 'rejected_expected': 0, 'stopped_expected': 986, 'stuck': 0, 'unexpected': 0, 'unknown': 0}.

Backlog freshness at 10,000 jobs: `approximate_backlog_age_seconds` 29.768788658 s against 80 s for the ledger's oldest accepted job.
Reconcile: {'completed': 55, 'duplicated': 0, 'failed_expected': 0, 'in_progress': 0, 'lost': 0, 'paused_expected': 0, 'rejected_expected': 0, 'stopped_expected': 9945, 'stuck': 0, 'unexpected': 0, 'unknown': 0}.

Not run: 100,000 jobs, not in DSY_CONTROLPLANE_SIZES.

A job cancelled before admission starts no workflow, so history events are counted per workflow that ran, not per job.

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| n1000_accept_s | 1 | 0.7919 | 0.7919 | 0.7919 | s |
| n1000_accept_entries_per_s | 1 | 1263 | 1263 | 1263 | jobs/s |
| n1000_largest_call_entries | 1 | 1000 | 1000 | 1000 | entries |
| n1000_control_single_job_s | 1 | 0.4051 | 0.4051 | 0.4051 | s |
| n1000_control_batch_s | 1 | 28.31 | 28.31 | 28.31 | s |
| n1000_drain_s | 1 | 40.91 | 40.91 | 40.91 | s |
| n1000_event_rows_per_job | 1 | 0 | 0 | 0 | rows |
| n1000_accepted_job_inserts_per_s | 1 | 14.14 | 14.14 | 14.14 | rows/s |
| n1000_history_events_per_workflow | 1 | 22.43 | 22.43 | 22.43 | events |
| n1000_backlog_age_s | 1 | 16.81 | 16.81 | 16.81 | s |
| n1000_ledger_oldest_accepted_s | 1 | 54.63 | 54.63 | 54.63 | s |
| n1000_ingest_lag_s | 11 | 0.529 | 12.94 | 12.94 | s |
| n1000_outbox_oldest_s | 11 | 0 | 12.99 | 12.99 | s |
| n1000_outbox_jobs | 11 | 0 | 180 | 180 | jobs |
| n1000_unpublished_jobs | 11 | 15 | 810 | 810 | jobs |
| n1000_accepted_jobs_per_s | 11 | 0 | 33.24 | 33.24 | jobs/s |
| n1000_task_pulls_per_s | 11 | 23.7 | 28.2 | 28.43 | pulls/s |
| n1000_dispatch_cpu_cores | 9 | 0.0815 | 0.1177 | 0.1184 | cores |
| n10000_accept_s | 1 | 78.81 | 78.81 | 78.81 | s |
| n10000_accept_entries_per_s | 1 | 126.9 | 126.9 | 126.9 | jobs/s |
| n10000_largest_call_entries | 1 | 1e+04 | 1e+04 | 1e+04 | entries |
| n10000_control_single_job_s | 1 | 0.984 | 0.984 | 0.984 | s |
| n10000_control_batch_s | 1 | 310 | 310 | 310 | s |
| n10000_drain_s | 1 | 66.72 | 66.72 | 66.72 | s |
| n10000_event_rows_per_job | 1 | 0 | 0 | 0 | rows |
| n10000_accepted_job_inserts_per_s | 1 | 103.3 | 103.3 | 103.3 | rows/s |
| n10000_history_events_per_workflow | 1 | 22.38 | 22.38 | 22.38 | events |
| n10000_backlog_age_s | 1 | 29.77 | 29.77 | 29.77 | s |
| n10000_ledger_oldest_accepted_s | 1 | 80.43 | 80.43 | 80.43 | s |
| n10000_ingest_lag_s | 33 | 0.052 | 0.298 | 0.298 | s |
| n10000_outbox_oldest_s | 33 | 1.257 | 5.61 | 5.61 | s |
| n10000_outbox_jobs | 33 | 4 | 38 | 38 | jobs |
| n10000_unpublished_jobs | 33 | 2104 | 8755 | 8755 | jobs |
| n10000_accepted_jobs_per_s | 33 | 0 | 200 | 200 | jobs/s |
| n10000_task_pulls_per_s | 33 | 18.33 | 25.23 | 25.23 | pulls/s |
| n10000_dispatch_cpu_cores | 28 | 0.1542 | 0.2397 | 0.2441 | cores |
