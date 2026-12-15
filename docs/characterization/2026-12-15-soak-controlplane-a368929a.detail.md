# controlplane on soak, 2026-12-15

Run `2026-12-15-soak-controlplane-a368929a` at `a368929a` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 1 repeats, median run 1, spread 0.0%; flags: cpu_throttled, single_run.

Slots: {'compile': 1, 'simulate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Batches

| size | accept (s) | calls | largest call | event rows per job | control one job (s) | control batch (s) | drain (s) | quiet |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100,000 | 421.7 | 1 | 100,000 | 0.0 | 1.1 | 1887.5 | 1454 | yes |

The load CLI exit test accepted 100,000 jobs in 145.3 s and 149.2 s (`docs/delivery/epics/21-load-cli-evidence/final/README.md`), the figure to set beside the accept column.
The client sends each call as a chunked body of 16,384 bytes a chunk; the API takes at most 100,000 entries in one call.

Backlog freshness at 100,000 jobs: `approximate_backlog_age_seconds` 307.223950387 s against 423 s for the ledger's oldest accepted job.
Reconcile: {'completed': 445, 'duplicated': 0, 'failed_expected': 0, 'in_progress': 0, 'lost': 0, 'paused_expected': 0, 'rejected_expected': 0, 'stopped_expected': 99555, 'stuck': 0, 'unexpected': 0, 'unknown': 0}.

Not run: 1,000 jobs, not in DSY_CONTROLPLANE_SIZES.

Not run: 10,000 jobs, not in DSY_CONTROLPLANE_SIZES.

A job cancelled before admission starts no workflow, so history events are counted per workflow that ran, not per job.

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| n100000_accept_s | 1 | 421.7 | 421.7 | 421.7 | s |
| n100000_accept_entries_per_s | 1 | 237.1 | 237.1 | 237.1 | jobs/s |
| n100000_largest_call_entries | 1 | 1e+05 | 1e+05 | 1e+05 | entries |
| n100000_control_single_job_s | 1 | 1.11 | 1.11 | 1.11 | s |
| n100000_control_batch_s | 1 | 1888 | 1888 | 1888 | s |
| n100000_drain_s | 1 | 1454 | 1454 | 1454 | s |
| n100000_event_rows_per_job | 1 | 0 | 0 | 0 | rows |
| n100000_accepted_job_inserts_per_s | 1 | 227.7 | 227.7 | 227.7 | rows/s |
| n100000_history_events_per_workflow | 1 | 30.82 | 30.82 | 30.82 | events |
| n100000_backlog_age_s | 1 | 307.2 | 307.2 | 307.2 | s |
| n100000_ledger_oldest_accepted_s | 1 | 423.2 | 423.2 | 423.2 | s |
| n100000_ingest_lag_s | 254 | 0.073 | 1259 | 8706 | s |
| n100000_outbox_oldest_s | 254 | 0 | 8.8 | 17.03 | s |
| n100000_outbox_jobs | 254 | 0 | 107 | 191 | jobs |
| n100000_unpublished_jobs | 254 | 9740 | 9.705e+04 | 9.796e+04 | jobs |
| n100000_accepted_jobs_per_s | 254 | 0 | 300 | 333.3 | jobs/s |
| n100000_task_pulls_per_s | 254 | 21.37 | 41.87 | 44.7 | pulls/s |
| n100000_dispatch_cpu_cores | 243 | 0.1377 | 0.3161 | 0.3218 | cores |
