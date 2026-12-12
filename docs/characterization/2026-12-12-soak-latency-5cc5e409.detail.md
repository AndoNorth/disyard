# latency on soak, 2026-12-12

Run `2026-12-12-soak-latency-5cc5e409` at `5cc5e409` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 3 repeats, median run 2, spread 10.0% (noisy); flags: cpu_throttled.

Slots: {'compile': 1, 'simulate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Percentiles

| series | load | n | p50 | p90 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| job_end_to_end_s | idle | 15 | 6.784 | 7.264 | 7.582 | 7.618 | s |
| admission_wait_s | idle | 15 | 0.6318 | 3 | 4.8 | 5 | s |
| placement_place_s | idle | 30 | 0.0005 | 0.0009 | 0.00099 | 0.001 | s |
| task_run_s_simulate | idle | 15 | 1.667 | 4.333 | 4.933 | 5 | s |
| task_run_s_aggregate | idle | 15 | 3 | 4.6 | 4.96 | 5 | s |
| job_end_to_end_s | saturation | 150 | 329.7 | 619.9 | 687.3 | 696.2 | s |
| admission_wait_s | saturation | 150 | 0.7081 | 3.462 | 4.846 | 5 | s |
| placement_place_s | saturation | 300 | 0.0005 | 0.0009 | 0.00099 | 0.001 | s |
| task_run_s_simulate | saturation | 150 | 2.931 | 4.586 | 4.959 | 5 | s |
| task_run_s_aggregate | saturation | 150 | 3.941 | 11.88 | 14.69 | 15 | s |
| capacity_jobs_per_s | saturation | 1 | 0.2017 | 0.2017 | 0.2017 | 0.2017 | jobs/s |
| job_end_to_end_s | half | 30 | 7.708 | 10.69 | 13.52 | 13.59 | s |
| admission_wait_s | half | 30 | 0.7 | 3.5 | 4.85 | 5 | s |
| placement_place_s | half | 60 | 0.0005 | 0.0009 | 0.00099 | 0.001 | s |
| task_run_s_simulate | half | 30 | 2.692 | 4.538 | 4.954 | 5 | s |
| task_run_s_aggregate | half | 30 | 5 | 13 | 14.8 | 15 | s |

Schedule-to-start per task is not a series: Temporal exposes the age of the oldest task of a queue (`approximate_backlog_age_seconds`), and the product exposes admission wait and placement time, so the wait of one task between its schedule and its start is not measured.

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| idle_job_end_to_end_s | 15 | 6.784 | 7.582 | 7.618 | s |
| idle_admission_wait_s | 15 | 0.6318 | 4.8 | 5 | s |
| idle_placement_place_s | 30 | 0.0005 | 0.00099 | 0.001 | s |
| idle_task_run_s_simulate | 15 | 1.667 | 4.933 | 5 | s |
| idle_task_run_s_aggregate | 15 | 3 | 4.96 | 5 | s |
| saturation_job_end_to_end_s | 150 | 329.7 | 687.3 | 696.2 | s |
| saturation_admission_wait_s | 150 | 0.7081 | 4.846 | 5 | s |
| saturation_placement_place_s | 300 | 0.0005 | 0.00099 | 0.001 | s |
| saturation_task_run_s_simulate | 150 | 2.931 | 4.959 | 5 | s |
| saturation_task_run_s_aggregate | 150 | 3.941 | 14.69 | 15 | s |
| saturation_capacity_jobs_per_s | 1 | 0.2017 | 0.2017 | 0.2017 | jobs/s |
| half_job_end_to_end_s | 30 | 7.708 | 13.52 | 13.59 | s |
| half_admission_wait_s | 30 | 0.7 | 4.85 | 5 | s |
| half_placement_place_s | 60 | 0.0005 | 0.00099 | 0.001 | s |
| half_task_run_s_simulate | 30 | 2.692 | 4.954 | 5 | s |
| half_task_run_s_aggregate | 30 | 5 | 14.8 | 15 | s |
