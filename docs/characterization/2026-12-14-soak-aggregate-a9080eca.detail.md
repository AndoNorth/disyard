# aggregate on soak, 2026-12-14

Run `2026-12-14-soak-aggregate-a9080eca` at `a9080eca` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 1 repeats, median run 1, spread 0.0%; flags: cpu_throttled, shared_daemon, single_run.

Slots: {'aggregate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Aggregate-only job by result count

| results | put s per object | index build s | job s | peak memory MiB | rows per result | limit |
| --- | --- | --- | --- | --- | --- | --- |
| 1,000 | 0.0096 | 0.01 | 30.5 | 136 | 1.00 | none |
| 10,000 | 0.0096 | 0.17 | 271.4 | 251 | 1.00 | none |

Aggregate pod memory limit: 1Gi.

Not run at 100,000 results: not selected in DSY_P2_AGGREGATE_SIZES.

100,000 compile cache lookups took 1.87 s, 18.7 us each.

automatic aggregate trigger: not decided, the 100,000-result job did not run.

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| cache_lookup_s | 1 | 1.872e-05 | 1.872e-05 | 1.872e-05 | s |
| n1000_put_s_per_object | 1 | 0.009579 | 0.009579 | 0.009579 | s |
| n1000_index_build_s | 1 | 0.01055 | 0.01055 | 0.01055 | s |
| n1000_aggregate_job_s | 1 | 30.5 | 30.5 | 30.5 | s |
| n1000_peak_memory_mib | 1 | 135.6 | 135.6 | 135.6 | MiB |
| n1000_rows_per_result | 1 | 1 | 1 | 1 | rows |
| n10000_put_s_per_object | 1 | 0.009648 | 0.009648 | 0.009648 | s |
| n10000_index_build_s | 1 | 0.1691 | 0.1691 | 0.1691 | s |
| n10000_aggregate_job_s | 1 | 271.4 | 271.4 | 271.4 | s |
| n10000_peak_memory_mib | 1 | 250.9 | 250.9 | 250.9 | MiB |
| n10000_rows_per_result | 1 | 1 | 1 | 1 | rows |
