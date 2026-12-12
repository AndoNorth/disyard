# throughput on soak, 2026-12-12

Run `2026-12-12-soak-throughput-5cc5e409` at `5cc5e409` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 3 repeats, median run 1, spread 32.5% (noisy); flags: cpu_throttled.

Slots: {'compile': 1, 'simulate_low': 1, 'simulate_high': 2}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Saturation

| slots | level | offered at saturation | jobs/s | s/job | vs burst-2k |
| --- | --- | --- | --- | --- | --- |
| 1 | 0 | 1/s | 0.267 | 3.74 | 1.12 s per job by burst-2k on `ci`, one slot |
| 1 | 1 | 0.2/s | 0.112 | 8.95 | 1.12 s per job by burst-2k on `ci`, one slot |

The saturation point is the first offered rate at which completions per second rose by less than 5 percent over the rate below it; where none did, the highest rate is shown and the query says so.

Not run at 2 slots: simulate scaled to 2: 2 Ready on dsy-worker4, dsy-worker5, fits; requests {'cpu': '250m', 'memory': '640Mi'}, affinity none, node selector {'dsy.dev/pool': 'simulate'}; Ready at rest, not loaded: the second pod was killed for memory at an earlier 410Mi slot, and loading it at the current 640Mi slot is not measured

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| s1_l0_saturation_jobs_per_s | 1 | 0.2671 | 0.2671 | 0.2671 | jobs/s |
| s1_l0_saturation_offered_per_s | 1 | 1 | 1 | 1 | jobs/s |
| s1_l0_saturation_seconds_per_job | 1 | 3.744 | 3.744 | 3.744 | s |
| s1_l1_saturation_jobs_per_s | 1 | 0.1118 | 0.1118 | 0.1118 | jobs/s |
| s1_l1_saturation_offered_per_s | 1 | 0.2 | 0.2 | 0.2 | jobs/s |
| s1_l1_saturation_seconds_per_job | 1 | 8.947 | 8.947 | 8.947 | s |
| s1_l0_r0_25_achieved_jobs_per_s | 1 | 0.2469 | 0.2469 | 0.2469 | jobs/s |
| s1_l0_r0_25_completions_per_s | 11 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r0_25_simulate_cpu_cores | 6 | 0.05849 | 0.06521 | 0.06539 | cores |
| s1_l0_r0_25_simulate_memory_mib | 8 | 125.6 | 127.9 | 127.9 | MiB |
| s1_l0_r0_25_compile_cpu_cores | 7 | 0.01022 | 0.01068 | 0.0107 | cores |
| s1_l0_r0_25_compile_memory_mib | 8 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l0_r0_5_achieved_jobs_per_s | 1 | 0.2784 | 0.2784 | 0.2784 | jobs/s |
| s1_l0_r0_5_completions_per_s | 10 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r0_5_simulate_cpu_cores | 6 | 0.06402 | 0.1103 | 0.1118 | cores |
| s1_l0_r0_5_simulate_memory_mib | 7 | 125.6 | 125.8 | 125.8 | MiB |
| s1_l0_r0_5_compile_cpu_cores | 6 | 0.009798 | 0.01007 | 0.01008 | cores |
| s1_l0_r0_5_compile_memory_mib | 7 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l0_r1_achieved_jobs_per_s | 1 | 0.2671 | 0.2671 | 0.2671 | jobs/s |
| s1_l0_r1_completions_per_s | 21 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r1_simulate_cpu_cores | 15 | 0.01038 | 0.2031 | 0.2067 | cores |
| s1_l0_r1_simulate_memory_mib | 16 | 125.6 | 185.5 | 195.5 | MiB |
| s1_l0_r1_compile_cpu_cores | 14 | 0.01034 | 0.01085 | 0.01087 | cores |
| s1_l0_r1_compile_memory_mib | 16 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l0_r2_achieved_jobs_per_s | 1 | 0.2677 | 0.2677 | 0.2677 | jobs/s |
| s1_l0_r2_completions_per_s | 44 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r2_simulate_cpu_cores | 27 | 0.01038 | 0.237 | 0.237 | cores |
| s1_l0_r2_simulate_memory_mib | 31 | 125.7 | 193.5 | 193.5 | MiB |
| s1_l0_r2_compile_cpu_cores | 27 | 0.01003 | 0.01118 | 0.01119 | cores |
| s1_l0_r2_compile_memory_mib | 31 | 102.9 | 102.9 | 102.9 | MiB |
| s1_l0_r4_achieved_jobs_per_s | 1 | 0.2788 | 0.2788 | 0.2788 | jobs/s |
| s1_l0_r4_completions_per_s | 85 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r4_simulate_cpu_cores | 48 | 0.01031 | 0.2431 | 0.2431 | cores |
| s1_l0_r4_simulate_memory_mib | 58 | 125.7 | 173.7 | 185.1 | MiB |
| s1_l0_r4_compile_cpu_cores | 50 | 0.01001 | 0.01078 | 0.01101 | cores |
| s1_l0_r4_compile_memory_mib | 58 | 102.9 | 103 | 103 | MiB |
| s1_l1_r0_05_achieved_jobs_per_s | 1 | 0.05145 | 0.05145 | 0.05145 | jobs/s |
| s1_l1_r0_05_completions_per_s | 22 | 0.05 | 0.1 | 0.1 | jobs/s |
| s1_l1_r0_05_simulate_cpu_cores | 15 | 0.1112 | 0.2049 | 0.2139 | cores |
| s1_l1_r0_05_simulate_memory_mib | 16 | 125.7 | 420.4 | 420.4 | MiB |
| s1_l1_r0_05_compile_cpu_cores | 14 | 0.009746 | 0.01045 | 0.01046 | cores |
| s1_l1_r0_05_compile_memory_mib | 16 | 102.9 | 103 | 103 | MiB |
| s1_l1_r0_1_achieved_jobs_per_s | 1 | 0.09863 | 0.09863 | 0.09863 | jobs/s |
| s1_l1_r0_1_completions_per_s | 23 | 0.1 | 0.2 | 0.2 | jobs/s |
| s1_l1_r0_1_simulate_cpu_cores | 14 | 0.216 | 0.2361 | 0.237 | cores |
| s1_l1_r0_1_simulate_memory_mib | 17 | 197.2 | 197.5 | 197.5 | MiB |
| s1_l1_r0_1_compile_cpu_cores | 16 | 0.009833 | 0.01044 | 0.01046 | cores |
| s1_l1_r0_1_compile_memory_mib | 17 | 102.9 | 103 | 103 | MiB |
| s1_l1_r0_2_achieved_jobs_per_s | 1 | 0.1118 | 0.1118 | 0.1118 | jobs/s |
| s1_l1_r0_2_completions_per_s | 41 | 0.1 | 0.2 | 0.2 | jobs/s |
| s1_l1_r0_2_simulate_cpu_cores | 27 | 0.2481 | 0.2497 | 0.2497 | cores |
| s1_l1_r0_2_simulate_memory_mib | 29 | 197.3 | 199.6 | 199.6 | MiB |
| s1_l1_r0_2_compile_cpu_cores | 26 | 0.009887 | 0.01031 | 0.01032 | cores |
| s1_l1_r0_2_compile_memory_mib | 29 | 103 | 103 | 103 | MiB |
