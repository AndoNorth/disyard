# aggregate on soak, 2026-12-15

Run `2026-12-15-soak-aggregate-3aa3a228` at `3aa3a228` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 1 repeats, median run 1, spread 0.0%; flags: cpu_throttled, single_run.

Slots: {'aggregate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Aggregate-only job by result count

| results | put s per object | index build s | job s | peak memory MiB | rows per result | limit |
| --- | --- | --- | --- | --- | --- | --- |
| 100,000 | 0.0051 | 1.13 | 692.9 | 716 | n/a | aggregate deadline_exceeded |

Aggregate pod memory limit: 1Gi.

Not run at 1,000 results: not selected in DSY_P2_AGGREGATE_SIZES.

Not run at 10,000 results: not selected in DSY_P2_AGGREGATE_SIZES.

100,000 compile cache lookups took 1.81 s, 18.1 us each.

automatic aggregate trigger: not decided, the 100,000-result job stopped at aggregate deadline_exceeded after 692.9 s.

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| cache_lookup_s | 1 | 1.807e-05 | 1.807e-05 | 1.807e-05 | s |
| n100000_put_s_per_object | 1 | 0.005137 | 0.005137 | 0.005137 | s |
| n100000_index_build_s | 1 | 1.128 | 1.128 | 1.128 | s |
| n100000_aggregate_job_s | 1 | 692.9 | 692.9 | 692.9 | s |
| n100000_peak_memory_mib | 1 | 716.1 | 716.1 | 716.1 | MiB |
