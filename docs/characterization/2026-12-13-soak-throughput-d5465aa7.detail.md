# throughput on soak, 2026-12-13

Run `2026-12-13-soak-throughput-d5465aa7` at `d5465aa7` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 3 repeats, median run 3, spread 13.6% (noisy); flags: cpu_throttled, shared_daemon.

Slots: {'compile': 1, 'simulate_low': 1, 'simulate_high': 2}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Saturation

| slots | level | offered at saturation | jobs/s | s/job | vs burst-2k |
| --- | --- | --- | --- | --- | --- |
| 1 | 0 | 1/s | 0.274 | 3.64 | 1.12 s per job by burst-2k on `ci`, one slot |
| 1 | 1 | 0.4/s | 0.107 | 9.35 | 1.12 s per job by burst-2k on `ci`, one slot |
| 2 | 0 | 2/s | 0.274 | 3.65 | 1.12 s per job by burst-2k on `ci`, one slot |
| 2 | 1 | 0.4/s | 0.203 | 4.93 | 1.12 s per job by burst-2k on `ci`, one slot |

The saturation point is the first offered rate at which completions per second rose by less than 5 percent over the rate below it; where none did, the highest rate is shown and the query says so.

## Where CPU and memory go

Highest reading over the steps of a slot count and level; `p50` is the greatest median of a step, `max` the greatest peak.

| slots | level | part | CPU p50 (cores) | CPU max (cores) | memory max (MiB) |
| --- | --- | --- | --- | --- | --- |
| 1 | 0 | simulate pods | 0.078 | 0.291 | 257 |
| 1 | 0 | compile pod | 0.010 | 0.011 | 97 |
| 1 | 0 | aggregate pod | 0.250 | 0.250 | 347 |
| 1 | 0 | every container | 0.984 | 2.144 | 5098 |
| 1 | 0 | every node's root cgroup | 1.218 | 2.389 | 7773 |
| 1 | 1 | simulate pods | 0.244 | 0.245 | 426 |
| 1 | 1 | compile pod | 0.010 | 0.011 | 97 |
| 1 | 1 | aggregate pod | 0.104 | 0.111 | 354 |
| 1 | 1 | every container | 0.928 | 1.019 | 5259 |
| 1 | 1 | every node's root cgroup | 1.167 | 1.248 | 7967 |
| 2 | 0 | simulate pods | 0.111 | 0.410 | 354 |
| 2 | 0 | compile pod | 0.010 | 0.011 | 98 |
| 2 | 0 | aggregate pod | 0.250 | 0.250 | 329 |
| 2 | 0 | every container | 0.998 | 2.527 | 5188 |
| 2 | 0 | every node's root cgroup | 1.232 | 2.828 | 7884 |
| 2 | 1 | simulate pods | 0.479 | 0.491 | 384 |
| 2 | 1 | compile pod | 0.010 | 0.011 | 97 |
| 2 | 1 | aggregate pod | 0.190 | 0.200 | 335 |
| 2 | 1 | every container | 1.324 | 1.527 | 5289 |
| 2 | 1 | every node's root cgroup | 1.576 | 1.767 | 8022 |

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| s1_l0_saturation_jobs_per_s | 1 | 0.2745 | 0.2745 | 0.2745 | jobs/s |
| s1_l0_saturation_offered_per_s | 1 | 1 | 1 | 1 | jobs/s |
| s1_l0_saturation_seconds_per_job | 1 | 3.643 | 3.643 | 3.643 | s |
| s1_l1_saturation_jobs_per_s | 1 | 0.1069 | 0.1069 | 0.1069 | jobs/s |
| s1_l1_saturation_offered_per_s | 1 | 0.4 | 0.4 | 0.4 | jobs/s |
| s1_l1_saturation_seconds_per_job | 1 | 9.35 | 9.35 | 9.35 | s |
| s2_l0_saturation_jobs_per_s | 1 | 0.2743 | 0.2743 | 0.2743 | jobs/s |
| s2_l0_saturation_offered_per_s | 1 | 2 | 2 | 2 | jobs/s |
| s2_l0_saturation_seconds_per_job | 1 | 3.646 | 3.646 | 3.646 | s |
| s2_l1_saturation_jobs_per_s | 1 | 0.203 | 0.203 | 0.203 | jobs/s |
| s2_l1_saturation_offered_per_s | 1 | 0.4 | 0.4 | 0.4 | jobs/s |
| s2_l1_saturation_seconds_per_job | 1 | 4.926 | 4.926 | 4.926 | s |
| s1_l0_r0_25_achieved_jobs_per_s | 1 | 0.2462 | 0.2462 | 0.2462 | jobs/s |
| s1_l0_r0_25_completions_per_s | 11 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r0_25_simulate_cpu_cores | 8 | 0.06246 | 0.2866 | 0.2914 | cores |
| s1_l0_r0_25_simulate_memory_mib | 8 | 257.5 | 257.5 | 257.5 | MiB |
| s1_l0_r0_25_compile_cpu_cores | 8 | 0.01025 | 0.01052 | 0.01054 | cores |
| s1_l0_r0_25_compile_memory_mib | 8 | 97.46 | 97.49 | 97.49 | MiB |
| s1_l0_r0_25_aggregate_cpu_cores | 8 | 0.1811 | 0.2247 | 0.225 | cores |
| s1_l0_r0_25_aggregate_memory_mib | 8 | 300.2 | 335.9 | 335.9 | MiB |
| s1_l0_r0_25_cluster_pods_cpu_cores | 8 | 0.8362 | 0.9651 | 0.9675 | cores |
| s1_l0_r0_25_cluster_pods_memory_mib | 8 | 5034 | 5072 | 5073 | MiB |
| s1_l0_r0_25_cluster_nodes_cpu_cores | 8 | 1.101 | 1.203 | 1.203 | cores |
| s1_l0_r0_25_cluster_nodes_memory_mib | 8 | 7628 | 7704 | 7708 | MiB |
| s1_l0_r0_5_achieved_jobs_per_s | 1 | 0.2731 | 0.2731 | 0.2731 | jobs/s |
| s1_l0_r0_5_completions_per_s | 10 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r0_5_simulate_cpu_cores | 7 | 0.0777 | 0.0926 | 0.09313 | cores |
| s1_l0_r0_5_simulate_memory_mib | 7 | 257.2 | 257.2 | 257.2 | MiB |
| s1_l0_r0_5_compile_cpu_cores | 7 | 0.01035 | 0.01053 | 0.01054 | cores |
| s1_l0_r0_5_compile_memory_mib | 7 | 97.46 | 97.46 | 97.46 | MiB |
| s1_l0_r0_5_aggregate_cpu_cores | 7 | 0.2169 | 0.2476 | 0.2491 | cores |
| s1_l0_r0_5_aggregate_memory_mib | 7 | 296.8 | 334.4 | 336.8 | MiB |
| s1_l0_r0_5_cluster_pods_cpu_cores | 7 | 0.9835 | 1.048 | 1.05 | cores |
| s1_l0_r0_5_cluster_pods_memory_mib | 7 | 5039 | 5095 | 5098 | MiB |
| s1_l0_r0_5_cluster_nodes_cpu_cores | 7 | 1.218 | 1.268 | 1.269 | cores |
| s1_l0_r0_5_cluster_nodes_memory_mib | 7 | 7630 | 7708 | 7708 | MiB |
| s1_l0_r1_achieved_jobs_per_s | 1 | 0.2745 | 0.2745 | 0.2745 | jobs/s |
| s1_l0_r1_completions_per_s | 21 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r1_simulate_cpu_cores | 14 | 0.05721 | 0.1676 | 0.1727 | cores |
| s1_l0_r1_simulate_memory_mib | 14 | 132.9 | 146.6 | 146.6 | MiB |
| s1_l0_r1_compile_cpu_cores | 14 | 0.01041 | 0.01057 | 0.01057 | cores |
| s1_l0_r1_compile_memory_mib | 14 | 97.46 | 97.46 | 97.46 | MiB |
| s1_l0_r1_aggregate_cpu_cores | 14 | 0.2317 | 0.25 | 0.25 | cores |
| s1_l0_r1_aggregate_memory_mib | 14 | 300.1 | 338.9 | 338.9 | MiB |
| s1_l0_r1_cluster_pods_cpu_cores | 14 | 0.9562 | 1.327 | 1.333 | cores |
| s1_l0_r1_cluster_pods_memory_mib | 14 | 4953 | 5009 | 5009 | MiB |
| s1_l0_r1_cluster_nodes_cpu_cores | 14 | 1.213 | 1.541 | 1.544 | cores |
| s1_l0_r1_cluster_nodes_memory_mib | 14 | 7661 | 7716 | 7717 | MiB |
| s1_l0_r2_achieved_jobs_per_s | 1 | 0.2762 | 0.2762 | 0.2762 | jobs/s |
| s1_l0_r2_completions_per_s | 42 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r2_simulate_cpu_cores | 29 | 0.01996 | 0.209 | 0.209 | cores |
| s1_l0_r2_simulate_memory_mib | 29 | 132.9 | 157.1 | 157.1 | MiB |
| s1_l0_r2_compile_cpu_cores | 29 | 0.01037 | 0.0106 | 0.01062 | cores |
| s1_l0_r2_compile_memory_mib | 29 | 97.46 | 97.46 | 97.46 | MiB |
| s1_l0_r2_aggregate_cpu_cores | 29 | 0.2491 | 0.25 | 0.25 | cores |
| s1_l0_r2_aggregate_memory_mib | 29 | 293.8 | 342.4 | 342.4 | MiB |
| s1_l0_r2_cluster_pods_cpu_cores | 29 | 0.7833 | 1.661 | 1.67 | cores |
| s1_l0_r2_cluster_pods_memory_mib | 29 | 4917 | 5014 | 5016 | MiB |
| s1_l0_r2_cluster_nodes_cpu_cores | 29 | 1.003 | 1.931 | 1.947 | cores |
| s1_l0_r2_cluster_nodes_memory_mib | 29 | 7637 | 7769 | 7773 | MiB |
| s1_l0_r4_achieved_jobs_per_s | 1 | 0.2754 | 0.2754 | 0.2754 | jobs/s |
| s1_l0_r4_completions_per_s | 86 | 0.3 | 0.3 | 0.3 | jobs/s |
| s1_l0_r4_simulate_cpu_cores | 58 | 0.01065 | 0.2083 | 0.2087 | cores |
| s1_l0_r4_simulate_memory_mib | 58 | 133 | 203.5 | 203.5 | MiB |
| s1_l0_r4_compile_cpu_cores | 58 | 0.01037 | 0.01055 | 0.01055 | cores |
| s1_l0_r4_compile_memory_mib | 58 | 97.46 | 97.49 | 97.49 | MiB |
| s1_l0_r4_aggregate_cpu_cores | 58 | 0.2497 | 0.2501 | 0.2501 | cores |
| s1_l0_r4_aggregate_memory_mib | 58 | 302.2 | 346.9 | 346.9 | MiB |
| s1_l0_r4_cluster_pods_cpu_cores | 58 | 0.7804 | 2.118 | 2.144 | cores |
| s1_l0_r4_cluster_pods_memory_mib | 58 | 4898 | 5048 | 5054 | MiB |
| s1_l0_r4_cluster_nodes_cpu_cores | 58 | 1.03 | 2.389 | 2.389 | cores |
| s1_l0_r4_cluster_nodes_memory_mib | 58 | 7612 | 7746 | 7752 | MiB |
| s1_l1_r0_05_achieved_jobs_per_s | 1 | 0.05128 | 0.05128 | 0.05128 | jobs/s |
| s1_l1_r0_05_completions_per_s | 22 | 0.05 | 0.1 | 0.1 | jobs/s |
| s1_l1_r0_05_simulate_cpu_cores | 17 | 0.1182 | 0.2099 | 0.2099 | cores |
| s1_l1_r0_05_simulate_memory_mib | 17 | 133.2 | 205.7 | 205.7 | MiB |
| s1_l1_r0_05_compile_cpu_cores | 17 | 0.01034 | 0.01043 | 0.01043 | cores |
| s1_l1_r0_05_compile_memory_mib | 17 | 97.46 | 97.48 | 97.48 | MiB |
| s1_l1_r0_05_aggregate_cpu_cores | 17 | 0.05689 | 0.1021 | 0.103 | cores |
| s1_l1_r0_05_aggregate_memory_mib | 17 | 264.8 | 288.8 | 293.2 | MiB |
| s1_l1_r0_05_cluster_pods_cpu_cores | 17 | 0.5921 | 0.766 | 0.7694 | cores |
| s1_l1_r0_05_cluster_pods_memory_mib | 17 | 4837 | 4904 | 4904 | MiB |
| s1_l1_r0_05_cluster_nodes_cpu_cores | 17 | 0.8244 | 1.028 | 1.034 | cores |
| s1_l1_r0_05_cluster_nodes_memory_mib | 17 | 7588 | 7695 | 7696 | MiB |
| s1_l1_r0_1_achieved_jobs_per_s | 1 | 0.0984 | 0.0984 | 0.0984 | jobs/s |
| s1_l1_r0_1_completions_per_s | 22 | 0.1 | 0.2 | 0.2 | jobs/s |
| s1_l1_r0_1_simulate_cpu_cores | 16 | 0.2192 | 0.2228 | 0.2229 | cores |
| s1_l1_r0_1_simulate_memory_mib | 16 | 204.7 | 204.7 | 204.7 | MiB |
| s1_l1_r0_1_compile_cpu_cores | 16 | 0.01039 | 0.01058 | 0.01059 | cores |
| s1_l1_r0_1_compile_memory_mib | 16 | 97.46 | 97.46 | 97.46 | MiB |
| s1_l1_r0_1_aggregate_cpu_cores | 16 | 0.09158 | 0.101 | 0.1012 | cores |
| s1_l1_r0_1_aggregate_memory_mib | 16 | 265.6 | 283.2 | 284.1 | MiB |
| s1_l1_r0_1_cluster_pods_cpu_cores | 16 | 0.7622 | 0.7958 | 0.7966 | cores |
| s1_l1_r0_1_cluster_pods_memory_mib | 16 | 4943 | 4980 | 4983 | MiB |
| s1_l1_r0_1_cluster_nodes_cpu_cores | 16 | 1.009 | 1.026 | 1.027 | cores |
| s1_l1_r0_1_cluster_nodes_memory_mib | 16 | 7738 | 7759 | 7760 | MiB |
| s1_l1_r0_2_achieved_jobs_per_s | 1 | 0.1068 | 0.1068 | 0.1068 | jobs/s |
| s1_l1_r0_2_completions_per_s | 43 | 0.1 | 0.2 | 0.2 | jobs/s |
| s1_l1_r0_2_simulate_cpu_cores | 30 | 0.244 | 0.2451 | 0.2451 | cores |
| s1_l1_r0_2_simulate_memory_mib | 30 | 204.7 | 426.2 | 426.2 | MiB |
| s1_l1_r0_2_compile_cpu_cores | 30 | 0.01038 | 0.01053 | 0.01054 | cores |
| s1_l1_r0_2_compile_memory_mib | 30 | 97.46 | 97.48 | 97.48 | MiB |
| s1_l1_r0_2_aggregate_cpu_cores | 30 | 0.102 | 0.1085 | 0.1095 | cores |
| s1_l1_r0_2_aggregate_memory_mib | 30 | 285.1 | 352.5 | 352.5 | MiB |
| s1_l1_r0_2_cluster_pods_cpu_cores | 30 | 0.8134 | 0.8841 | 0.8864 | cores |
| s1_l1_r0_2_cluster_pods_memory_mib | 30 | 4991 | 5210 | 5235 | MiB |
| s1_l1_r0_2_cluster_nodes_cpu_cores | 30 | 1.072 | 1.116 | 1.116 | cores |
| s1_l1_r0_2_cluster_nodes_memory_mib | 30 | 7698 | 7871 | 7873 | MiB |
| s1_l1_r0_4_achieved_jobs_per_s | 1 | 0.1069 | 0.1069 | 0.1069 | jobs/s |
| s1_l1_r0_4_completions_per_s | 65 | 0.1 | 0.2 | 0.2 | jobs/s |
| s1_l1_r0_4_simulate_cpu_cores | 46 | 0.2404 | 0.2442 | 0.2443 | cores |
| s1_l1_r0_4_simulate_memory_mib | 46 | 204.7 | 204.9 | 204.9 | MiB |
| s1_l1_r0_4_compile_cpu_cores | 46 | 0.01043 | 0.01063 | 0.01063 | cores |
| s1_l1_r0_4_compile_memory_mib | 46 | 97.46 | 97.48 | 97.48 | MiB |
| s1_l1_r0_4_aggregate_cpu_cores | 46 | 0.1043 | 0.1113 | 0.1115 | cores |
| s1_l1_r0_4_aggregate_memory_mib | 46 | 268.8 | 354.1 | 354.1 | MiB |
| s1_l1_r0_4_cluster_pods_cpu_cores | 46 | 0.9277 | 1.018 | 1.019 | cores |
| s1_l1_r0_4_cluster_pods_memory_mib | 46 | 5106 | 5252 | 5259 | MiB |
| s1_l1_r0_4_cluster_nodes_cpu_cores | 46 | 1.167 | 1.248 | 1.248 | cores |
| s1_l1_r0_4_cluster_nodes_memory_mib | 46 | 7819 | 7966 | 7967 | MiB |
| s2_l0_r0_25_achieved_jobs_per_s | 1 | 0.2458 | 0.2458 | 0.2458 | jobs/s |
| s2_l0_r0_25_completions_per_s | 11 | 0.3 | 0.3 | 0.3 | jobs/s |
| s2_l0_r0_25_simulate_cpu_cores | 9 | 0.1112 | 0.1974 | 0.1976 | cores |
| s2_l0_r0_25_simulate_memory_mib | 9 | 240.9 | 258.3 | 258.3 | MiB |
| s2_l0_r0_25_compile_cpu_cores | 9 | 0.01023 | 0.01035 | 0.01035 | cores |
| s2_l0_r0_25_compile_memory_mib | 9 | 97.45 | 97.46 | 97.46 | MiB |
| s2_l0_r0_25_aggregate_cpu_cores | 9 | 0.1628 | 0.2246 | 0.2246 | cores |
| s2_l0_r0_25_aggregate_memory_mib | 9 | 271.5 | 316.4 | 316.4 | MiB |
| s2_l0_r0_25_cluster_pods_cpu_cores | 9 | 0.9045 | 0.9514 | 0.9545 | cores |
| s2_l0_r0_25_cluster_pods_memory_mib | 9 | 4986 | 5025 | 5025 | MiB |
| s2_l0_r0_25_cluster_nodes_cpu_cores | 9 | 1.128 | 1.204 | 1.207 | cores |
| s2_l0_r0_25_cluster_nodes_memory_mib | 9 | 7697 | 7753 | 7754 | MiB |
| s2_l0_r0_5_achieved_jobs_per_s | 1 | 0.2605 | 0.2605 | 0.2605 | jobs/s |
| s2_l0_r0_5_completions_per_s | 10 | 0.3 | 0.482 | 0.5 | jobs/s |
| s2_l0_r0_5_simulate_cpu_cores | 8 | 0.08718 | 0.09648 | 0.09675 | cores |
| s2_l0_r0_5_simulate_memory_mib | 8 | 241.1 | 242.2 | 242.3 | MiB |
| s2_l0_r0_5_compile_cpu_cores | 8 | 0.01041 | 0.01044 | 0.01044 | cores |
| s2_l0_r0_5_compile_memory_mib | 8 | 97.46 | 97.48 | 97.48 | MiB |
| s2_l0_r0_5_aggregate_cpu_cores | 8 | 0.2136 | 0.236 | 0.236 | cores |
| s2_l0_r0_5_aggregate_memory_mib | 8 | 235.5 | 279 | 282.2 | MiB |
| s2_l0_r0_5_cluster_pods_cpu_cores | 8 | 0.9522 | 1.011 | 1.012 | cores |
| s2_l0_r0_5_cluster_pods_memory_mib | 8 | 4940 | 4982 | 4984 | MiB |
| s2_l0_r0_5_cluster_nodes_cpu_cores | 8 | 1.205 | 1.26 | 1.261 | cores |
| s2_l0_r0_5_cluster_nodes_memory_mib | 8 | 7662 | 7724 | 7725 | MiB |
| s2_l0_r1_achieved_jobs_per_s | 1 | 0.2747 | 0.2747 | 0.2747 | jobs/s |
| s2_l0_r1_completions_per_s | 21 | 0.3 | 0.3 | 0.3 | jobs/s |
| s2_l0_r1_simulate_cpu_cores | 15 | 0.076 | 0.1623 | 0.1654 | cores |
| s2_l0_r1_simulate_memory_mib | 15 | 241.2 | 313.5 | 313.6 | MiB |
| s2_l0_r1_compile_cpu_cores | 15 | 0.01038 | 0.01046 | 0.01047 | cores |
| s2_l0_r1_compile_memory_mib | 15 | 97.46 | 97.46 | 97.46 | MiB |
| s2_l0_r1_aggregate_cpu_cores | 15 | 0.2339 | 0.25 | 0.2501 | cores |
| s2_l0_r1_aggregate_memory_mib | 15 | 317.2 | 318.8 | 318.8 | MiB |
| s2_l0_r1_cluster_pods_cpu_cores | 15 | 0.9976 | 1.311 | 1.313 | cores |
| s2_l0_r1_cluster_pods_memory_mib | 15 | 4998 | 5072 | 5078 | MiB |
| s2_l0_r1_cluster_nodes_cpu_cores | 15 | 1.232 | 1.566 | 1.567 | cores |
| s2_l0_r1_cluster_nodes_memory_mib | 15 | 7657 | 7713 | 7715 | MiB |
| s2_l0_r2_achieved_jobs_per_s | 1 | 0.2743 | 0.2743 | 0.2743 | jobs/s |
| s2_l0_r2_completions_per_s | 43 | 0.3 | 0.3 | 0.3 | jobs/s |
| s2_l0_r2_simulate_cpu_cores | 30 | 0.02132 | 0.3173 | 0.3173 | cores |
| s2_l0_r2_simulate_memory_mib | 30 | 240.6 | 353.6 | 353.6 | MiB |
| s2_l0_r2_compile_cpu_cores | 30 | 0.01027 | 0.01042 | 0.01042 | cores |
| s2_l0_r2_compile_memory_mib | 30 | 97.46 | 97.46 | 97.46 | MiB |
| s2_l0_r2_aggregate_cpu_cores | 30 | 0.2457 | 0.2499 | 0.2499 | cores |
| s2_l0_r2_aggregate_memory_mib | 30 | 272.1 | 321.4 | 321.4 | MiB |
| s2_l0_r2_cluster_pods_cpu_cores | 30 | 0.7492 | 1.959 | 1.968 | cores |
| s2_l0_r2_cluster_pods_memory_mib | 30 | 5010 | 5080 | 5081 | MiB |
| s2_l0_r2_cluster_nodes_cpu_cores | 30 | 0.9926 | 2.182 | 2.194 | cores |
| s2_l0_r2_cluster_nodes_memory_mib | 30 | 7711 | 7766 | 7767 | MiB |
| s2_l0_r4_achieved_jobs_per_s | 1 | 0.2755 | 0.2755 | 0.2755 | jobs/s |
| s2_l0_r4_completions_per_s | 86 | 0.3 | 0.3 | 0.3 | jobs/s |
| s2_l0_r4_simulate_cpu_cores | 58 | 0.02122 | 0.4064 | 0.4096 | cores |
| s2_l0_r4_simulate_memory_mib | 58 | 240.8 | 324.7 | 338.2 | MiB |
| s2_l0_r4_compile_cpu_cores | 58 | 0.01033 | 0.0105 | 0.01051 | cores |
| s2_l0_r4_compile_memory_mib | 58 | 97.46 | 97.52 | 97.52 | MiB |
| s2_l0_r4_aggregate_cpu_cores | 58 | 0.2498 | 0.2501 | 0.2501 | cores |
| s2_l0_r4_aggregate_memory_mib | 58 | 291.2 | 328.9 | 328.9 | MiB |
| s2_l0_r4_cluster_pods_cpu_cores | 58 | 0.767 | 2.525 | 2.527 | cores |
| s2_l0_r4_cluster_pods_memory_mib | 58 | 5088 | 5183 | 5188 | MiB |
| s2_l0_r4_cluster_nodes_cpu_cores | 58 | 1.017 | 2.765 | 2.828 | cores |
| s2_l0_r4_cluster_nodes_memory_mib | 58 | 7785 | 7881 | 7884 | MiB |
| s2_l1_r0_05_achieved_jobs_per_s | 1 | 0.05144 | 0.05144 | 0.05144 | jobs/s |
| s2_l1_r0_05_completions_per_s | 21 | 0.1 | 0.1 | 0.1 | jobs/s |
| s2_l1_r0_05_simulate_cpu_cores | 16 | 0.1369 | 0.2729 | 0.2731 | cores |
| s2_l1_r0_05_simulate_memory_mib | 16 | 277 | 373.7 | 384.1 | MiB |
| s2_l1_r0_05_compile_cpu_cores | 16 | 0.01034 | 0.01048 | 0.01048 | cores |
| s2_l1_r0_05_compile_memory_mib | 16 | 97.46 | 97.46 | 97.46 | MiB |
| s2_l1_r0_05_aggregate_cpu_cores | 16 | 0.05999 | 0.1928 | 0.1998 | cores |
| s2_l1_r0_05_aggregate_memory_mib | 16 | 244.9 | 286.2 | 290.6 | MiB |
| s2_l1_r0_05_cluster_pods_cpu_cores | 16 | 0.596 | 0.9169 | 0.9197 | cores |
| s2_l1_r0_05_cluster_pods_memory_mib | 16 | 5039 | 5161 | 5165 | MiB |
| s2_l1_r0_05_cluster_nodes_cpu_cores | 16 | 0.8399 | 1.133 | 1.134 | cores |
| s2_l1_r0_05_cluster_nodes_memory_mib | 16 | 7756 | 7862 | 7874 | MiB |
| s2_l1_r0_1_achieved_jobs_per_s | 1 | 0.09833 | 0.09833 | 0.09833 | jobs/s |
| s2_l1_r0_1_completions_per_s | 23 | 0.1 | 0.178 | 0.2 | jobs/s |
| s2_l1_r0_1_simulate_cpu_cores | 17 | 0.2212 | 0.2626 | 0.2638 | cores |
| s2_l1_r0_1_simulate_memory_mib | 17 | 312.6 | 337.7 | 342.5 | MiB |
| s2_l1_r0_1_compile_cpu_cores | 17 | 0.01026 | 0.01048 | 0.01049 | cores |
| s2_l1_r0_1_compile_memory_mib | 17 | 97.46 | 97.46 | 97.46 | MiB |
| s2_l1_r0_1_aggregate_cpu_cores | 17 | 0.0983 | 0.1037 | 0.1037 | cores |
| s2_l1_r0_1_aggregate_memory_mib | 17 | 245.6 | 309.7 | 314.1 | MiB |
| s2_l1_r0_1_cluster_pods_cpu_cores | 17 | 0.7729 | 0.8373 | 0.8398 | cores |
| s2_l1_r0_1_cluster_pods_memory_mib | 17 | 5088 | 5228 | 5237 | MiB |
| s2_l1_r0_1_cluster_nodes_cpu_cores | 17 | 1.032 | 1.059 | 1.059 | cores |
| s2_l1_r0_1_cluster_nodes_memory_mib | 17 | 7803 | 7858 | 7858 | MiB |
| s2_l1_r0_2_achieved_jobs_per_s | 1 | 0.1924 | 0.1924 | 0.1924 | jobs/s |
| s2_l1_r0_2_completions_per_s | 23 | 0.2 | 0.3 | 0.3 | jobs/s |
| s2_l1_r0_2_simulate_cpu_cores | 17 | 0.4134 | 0.462 | 0.4622 | cores |
| s2_l1_r0_2_simulate_memory_mib | 17 | 383.8 | 384.1 | 384.1 | MiB |
| s2_l1_r0_2_compile_cpu_cores | 17 | 0.01037 | 0.01053 | 0.01055 | cores |
| s2_l1_r0_2_compile_memory_mib | 17 | 97.46 | 97.48 | 97.48 | MiB |
| s2_l1_r0_2_aggregate_cpu_cores | 17 | 0.1668 | 0.1892 | 0.1896 | cores |
| s2_l1_r0_2_aggregate_memory_mib | 17 | 252.5 | 276.1 | 276.4 | MiB |
| s2_l1_r0_2_cluster_pods_cpu_cores | 17 | 1.214 | 1.366 | 1.366 | cores |
| s2_l1_r0_2_cluster_pods_memory_mib | 17 | 5169 | 5248 | 5248 | MiB |
| s2_l1_r0_2_cluster_nodes_cpu_cores | 17 | 1.469 | 1.61 | 1.61 | cores |
| s2_l1_r0_2_cluster_nodes_memory_mib | 17 | 7832 | 8016 | 8022 | MiB |
| s2_l1_r0_4_achieved_jobs_per_s | 1 | 0.203 | 0.203 | 0.203 | jobs/s |
| s2_l1_r0_4_completions_per_s | 34 | 0.2 | 0.3 | 0.3 | jobs/s |
| s2_l1_r0_4_simulate_cpu_cores | 24 | 0.4793 | 0.491 | 0.4912 | cores |
| s2_l1_r0_4_simulate_memory_mib | 24 | 384.1 | 384.2 | 384.2 | MiB |
| s2_l1_r0_4_compile_cpu_cores | 24 | 0.01041 | 0.01055 | 0.01055 | cores |
| s2_l1_r0_4_compile_memory_mib | 24 | 97.46 | 97.48 | 97.48 | MiB |
| s2_l1_r0_4_aggregate_cpu_cores | 24 | 0.1901 | 0.2001 | 0.2001 | cores |
| s2_l1_r0_4_aggregate_memory_mib | 24 | 279.6 | 334.9 | 334.9 | MiB |
| s2_l1_r0_4_cluster_pods_cpu_cores | 24 | 1.324 | 1.525 | 1.527 | cores |
| s2_l1_r0_4_cluster_pods_memory_mib | 24 | 5214 | 5285 | 5289 | MiB |
| s2_l1_r0_4_cluster_nodes_cpu_cores | 24 | 1.576 | 1.766 | 1.767 | cores |
| s2_l1_r0_4_cluster_nodes_memory_mib | 24 | 7865 | 7969 | 7969 | MiB |
