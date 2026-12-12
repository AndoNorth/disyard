# throughput on soak, 2026-12-12

Run `2026-12-12-soak-throughput-67ab3713` at `67ab3713` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 3 repeats, median run 2, spread 4.3%; flags: cpu_throttled.

Slots: {'compile': 1, 'simulate_low': 1, 'simulate_high': 2}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Saturation

| slots | level | offered at saturation | jobs/s | s/job | vs burst-2k |
| --- | --- | --- | --- | --- | --- |
| 1 | 0 | 2/s | 0.262 | 3.81 | 1.12 s per job by burst-2k on `ci`, one slot |
| 1 | 1 | 0.2/s | 0.109 | 9.15 | 1.12 s per job by burst-2k on `ci`, one slot |

The saturation point is the first offered rate at which completions per second rose by less than 5 percent over the rate below it; where none did, the highest rate is shown and the query says so.

Not run at 2 slots: simulate scaled to 2: 2 Ready on dsy-worker4, dsy-worker5, fits; requests {'cpu': '250m', 'memory': '640Mi'}, affinity none, node selector {'dsy.dev/pool': 'simulate'}; Ready at rest, not loaded: the second pod was killed for memory at an earlier 410Mi slot, and loading it at the current 640Mi slot is not measured

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| s1_l0_saturation_jobs_per_s | 1 | 0.2623 | 0.2623 | 0.2623 | jobs/s |
| s1_l0_saturation_offered_per_s | 1 | 2 | 2 | 2 | jobs/s |
| s1_l0_saturation_seconds_per_job | 1 | 3.812 | 3.812 | 3.812 | s |
| s1_l1_saturation_jobs_per_s | 1 | 0.1093 | 0.1093 | 0.1093 | jobs/s |
| s1_l1_saturation_offered_per_s | 1 | 0.2 | 0.2 | 0.2 | jobs/s |
| s1_l1_saturation_seconds_per_job | 1 | 9.147 | 9.147 | 9.147 | s |
| s1_l0_r0_25_achieved_jobs_per_s | 1 | 0.2374 | 0.2374 | 0.2374 | jobs/s |
| s1_l0_r0_25_completions_per_s | 1 | 2.8 | 2.8 | 2.8 | jobs/s |
| s1_l0_r0_25_simulate_cpu_cores | 8 | 0.05588 | 0.06434 | 0.06434 | cores |
| s1_l0_r0_25_simulate_memory_mib | 9 | 110.2 | 113.2 | 113.2 | MiB |
| s1_l0_r0_25_compile_cpu_cores | 7 | 0.01054 | 0.01063 | 0.01064 | cores |
| s1_l0_r0_25_compile_memory_mib | 9 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l0_r0_5_achieved_jobs_per_s | 1 | 0.2523 | 0.2523 | 0.2523 | jobs/s |
| s1_l0_r0_5_completions_per_s | 6 | 0.3 | 1.345 | 1.4 | jobs/s |
| s1_l0_r0_5_simulate_cpu_cores | 6 | 0.06003 | 0.1169 | 0.1195 | cores |
| s1_l0_r0_5_simulate_memory_mib | 8 | 110.2 | 181.5 | 181.5 | MiB |
| s1_l0_r0_5_compile_cpu_cores | 8 | 0.01031 | 0.01092 | 0.01094 | cores |
| s1_l0_r0_5_compile_memory_mib | 8 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l0_r1_achieved_jobs_per_s | 1 | 0.2689 | 0.2689 | 0.2689 | jobs/s |
| s1_l0_r1_completions_per_s | 16 | 0.3 | 1.235 | 1.4 | jobs/s |
| s1_l0_r1_simulate_cpu_cores | 13 | 0.01127 | 0.2242 | 0.2242 | cores |
| s1_l0_r1_simulate_memory_mib | 15 | 110.3 | 114.2 | 114.2 | MiB |
| s1_l0_r1_compile_cpu_cores | 12 | 0.0105 | 0.01119 | 0.0112 | cores |
| s1_l0_r1_compile_memory_mib | 15 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l0_r2_achieved_jobs_per_s | 1 | 0.2623 | 0.2623 | 0.2623 | jobs/s |
| s1_l0_r2_completions_per_s | 39 | 0.3 | 0.982 | 1.4 | jobs/s |
| s1_l0_r2_simulate_cpu_cores | 25 | 0.01076 | 0.2424 | 0.2428 | cores |
| s1_l0_r2_simulate_memory_mib | 30 | 110.4 | 129.2 | 129.2 | MiB |
| s1_l0_r2_compile_cpu_cores | 27 | 0.01025 | 0.01099 | 0.01103 | cores |
| s1_l0_r2_compile_memory_mib | 30 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l0_r4_achieved_jobs_per_s | 1 | 0.263 | 0.263 | 0.263 | jobs/s |
| s1_l0_r4_completions_per_s | 85 | 0.3 | 0.56 | 1.4 | jobs/s |
| s1_l0_r4_simulate_cpu_cores | 54 | 0.01063 | 0.2466 | 0.2466 | cores |
| s1_l0_r4_simulate_memory_mib | 61 | 110.5 | 162.4 | 162.4 | MiB |
| s1_l0_r4_compile_cpu_cores | 51 | 0.01035 | 0.01112 | 0.01112 | cores |
| s1_l0_r4_compile_memory_mib | 61 | 102.9 | 103.1 | 103.1 | MiB |
| s1_l1_r0_05_achieved_jobs_per_s | 1 | 0.04994 | 0.04994 | 0.04994 | jobs/s |
| s1_l1_r0_05_completions_per_s | 2 | 0.55 | 1.089 | 1.1 | jobs/s |
| s1_l1_r0_05_simulate_cpu_cores | 15 | 0.1127 | 0.1697 | 0.1736 | cores |
| s1_l1_r0_05_simulate_memory_mib | 16 | 182 | 182.1 | 182.1 | MiB |
| s1_l1_r0_05_compile_cpu_cores | 15 | 0.009592 | 0.01052 | 0.01052 | cores |
| s1_l1_r0_05_compile_memory_mib | 16 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l1_r0_1_achieved_jobs_per_s | 1 | 0.09581 | 0.09581 | 0.09581 | jobs/s |
| s1_l1_r0_1_completions_per_s | 2 | 1.15 | 2.179 | 2.2 | jobs/s |
| s1_l1_r0_1_simulate_cpu_cores | 16 | 0.2204 | 0.2276 | 0.2276 | cores |
| s1_l1_r0_1_simulate_memory_mib | 17 | 182.1 | 184.6 | 184.6 | MiB |
| s1_l1_r0_1_compile_cpu_cores | 14 | 0.01027 | 0.01047 | 0.01047 | cores |
| s1_l1_r0_1_compile_memory_mib | 17 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l1_r0_2_achieved_jobs_per_s | 1 | 0.1093 | 0.1093 | 0.1093 | jobs/s |
| s1_l1_r0_2_completions_per_s | 20 | 0.1 | 2.063 | 2.5 | jobs/s |
| s1_l1_r0_2_simulate_cpu_cores | 23 | 0.2487 | 0.2495 | 0.2495 | cores |
| s1_l1_r0_2_simulate_memory_mib | 29 | 182.2 | 182.4 | 182.4 | MiB |
| s1_l1_r0_2_compile_cpu_cores | 27 | 0.01041 | 0.01083 | 0.01083 | cores |
| s1_l1_r0_2_compile_memory_mib | 29 | 102.9 | 102.9 | 102.9 | MiB |
