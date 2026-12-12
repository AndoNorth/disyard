# throughput on soak, wsl-8c-23g, 2026-12-12

Kind: **baseline**. Flags: `cpu_throttled`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-12-soak-throughput-67ab3713` |
| git sha | `67ab3713ceffb8b8d6816f66389751a1f909d75c` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | soak, file `3e92955c3500f63e6cfc6fce7168074c7fe49de4eec6f836630e3b2628039e13` |
| nodes | control-plane 1 x 1 CPUs, 1536 MiB; infra 1 x 2 CPUs, 8192 MiB; obs 1 x 0.5 CPUs, 1536 MiB; compile 1 x 0.5 CPUs, 1536 MiB; simulate 2 x 0.5 CPUs, 1024 MiB; aggregate 1 x 0.5 CPUs, 1536 MiB |
| load | characterize-throughput, fixed, `fc0fe5e06326a5dae1fd176ebb4970be155f731b5da7fa1f416d8ea1572cbbc8` |
| host class | wsl-8c-23g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 24034 MiB |
| slots | compile 1, simulate_low 1, simulate_high 2 |
| caps | open 2000, global 1000, short 1000, long 100 |
| quotas | acme 1000, e2e 1000, steady 400, flood 1000, long 100 |
| heartbeat | 60 s |
| checkpoint interval | 600 s |
| scenario | `fc0fe5e06326a5dae1fd176ebb4970be155f731b5da7fa1f416d8ea1572cbbc8`, seeds 16 |
| cache state | warm |
| quiet check | passed |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| s1_l0_saturation_jobs_per_s | jobs/s | 1 | 0.262349 | 0.262349 | 0.262349 | 0.262349 | `ledger: achieved rate at the first rate that rose under 5 percent` |
| s1_l0_saturation_offered_per_s | jobs/s | 1 | 2 | 2 | 2 | 2 | `scenario: the offered rate of the saturation step` |
| s1_l0_saturation_seconds_per_job | s | 1 | 3.81172 | 3.81172 | 3.81172 | 3.81172 | `ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12` |
| s1_l1_saturation_jobs_per_s | jobs/s | 1 | 0.109328 | 0.109328 | 0.109328 | 0.109328 | `ledger: achieved rate at the first rate that rose under 5 percent (not reached, the highest achieved rate)` |
| s1_l1_saturation_offered_per_s | jobs/s | 1 | 0.2 | 0.2 | 0.2 | 0.2 | `scenario: the offered rate of the saturation step` |
| s1_l1_saturation_seconds_per_job | s | 1 | 9.146794 | 9.146794 | 9.146794 | 9.146794 | `ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12` |
| s1_l0_r0_25_achieved_jobs_per_s | jobs/s | 1 | 0.237437 | 0.237437 | 0.237437 | 0.237437 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r0_25_completions_per_s | jobs/s | 1 | 2.8 | 2.8 | 2.8 | 2.8 | `ledger: job ends in 10 s buckets` |
| s1_l0_r0_25_simulate_cpu_cores | cores | 8 | 0.055884 | 0.064338 | 0.064338 | 0.064338 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r0_25_simulate_memory_mib | MiB | 9 | 110.175781 | 113.21875 | 113.21875 | 113.21875 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r0_25_compile_cpu_cores | cores | 7 | 0.010541 | 0.010582 | 0.010633 | 0.010639 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r0_25_compile_memory_mib | MiB | 9 | 102.859375 | 102.859375 | 102.859375 | 102.859375 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r0_5_achieved_jobs_per_s | jobs/s | 1 | 0.252312 | 0.252312 | 0.252312 | 0.252312 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r0_5_completions_per_s | jobs/s | 6 | 0.3 | 0.85 | 1.345 | 1.4 | `ledger: job ends in 10 s buckets` |
| s1_l0_r0_5_simulate_cpu_cores | cores | 6 | 0.060027 | 0.093517 | 0.116922 | 0.119523 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r0_5_simulate_memory_mib | MiB | 8 | 110.207031 | 181.527344 | 181.527344 | 181.527344 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r0_5_compile_cpu_cores | cores | 8 | 0.010308 | 0.010822 | 0.010925 | 0.010936 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r0_5_compile_memory_mib | MiB | 8 | 102.861328 | 102.867188 | 102.867188 | 102.867188 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r1_achieved_jobs_per_s | jobs/s | 1 | 0.268931 | 0.268931 | 0.268931 | 0.268931 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r1_completions_per_s | jobs/s | 16 | 0.3 | 0.3 | 1.235 | 1.4 | `ledger: job ends in 10 s buckets` |
| s1_l0_r1_simulate_cpu_cores | cores | 13 | 0.011275 | 0.215758 | 0.224156 | 0.224156 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r1_simulate_memory_mib | MiB | 15 | 110.253906 | 112.710156 | 114.191406 | 114.191406 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r1_compile_cpu_cores | cores | 12 | 0.010496 | 0.011125 | 0.011192 | 0.011197 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r1_compile_memory_mib | MiB | 15 | 102.859375 | 102.894531 | 102.894531 | 102.894531 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r2_achieved_jobs_per_s | jobs/s | 1 | 0.262349 | 0.262349 | 0.262349 | 0.262349 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r2_completions_per_s | jobs/s | 39 | 0.3 | 0.3 | 0.982 | 1.4 | `ledger: job ends in 10 s buckets` |
| s1_l0_r2_simulate_cpu_cores | cores | 25 | 0.010757 | 0.21768 | 0.242376 | 0.242818 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r2_simulate_memory_mib | MiB | 30 | 110.388672 | 112.070313 | 129.195312 | 129.195312 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r2_compile_cpu_cores | cores | 27 | 0.010247 | 0.010751 | 0.010994 | 0.011031 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r2_compile_memory_mib | MiB | 30 | 102.855469 | 102.859375 | 102.876016 | 102.882812 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r4_achieved_jobs_per_s | jobs/s | 1 | 0.263005 | 0.263005 | 0.263005 | 0.263005 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r4_completions_per_s | jobs/s | 85 | 0.3 | 0.3 | 0.56 | 1.4 | `ledger: job ends in 10 s buckets` |
| s1_l0_r4_simulate_cpu_cores | cores | 54 | 0.010629 | 0.243546 | 0.24663 | 0.24663 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r4_simulate_memory_mib | MiB | 61 | 110.53125 | 123.546875 | 162.382812 | 162.382812 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r4_compile_cpu_cores | cores | 51 | 0.010347 | 0.010993 | 0.011122 | 0.011122 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r4_compile_memory_mib | MiB | 61 | 102.875 | 102.882812 | 103.085938 | 103.085938 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_05_achieved_jobs_per_s | jobs/s | 1 | 0.049941 | 0.049941 | 0.049941 | 0.049941 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_05_completions_per_s | jobs/s | 2 | 0.55 | 0.99 | 1.089 | 1.1 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_05_simulate_cpu_cores | cores | 15 | 0.112673 | 0.141758 | 0.169744 | 0.173561 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_05_simulate_memory_mib | MiB | 16 | 182.013672 | 182.128906 | 182.140625 | 182.140625 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_05_compile_cpu_cores | cores | 15 | 0.009592 | 0.010399 | 0.010523 | 0.010523 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_05_compile_memory_mib | MiB | 16 | 102.878906 | 102.90625 | 102.90625 | 102.90625 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_1_achieved_jobs_per_s | jobs/s | 1 | 0.095806 | 0.095806 | 0.095806 | 0.095806 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_1_completions_per_s | jobs/s | 2 | 1.15 | 1.99 | 2.179 | 2.2 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_1_simulate_cpu_cores | cores | 16 | 0.220379 | 0.227322 | 0.227573 | 0.227573 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_1_simulate_memory_mib | MiB | 17 | 182.132812 | 183.246094 | 184.582031 | 184.582031 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_1_compile_cpu_cores | cores | 14 | 0.010265 | 0.010459 | 0.01047 | 0.01047 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_1_compile_memory_mib | MiB | 17 | 102.878906 | 102.89375 | 102.910156 | 102.910156 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_2_achieved_jobs_per_s | jobs/s | 1 | 0.109328 | 0.109328 | 0.109328 | 0.109328 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_2_completions_per_s | jobs/s | 20 | 0.1 | 0.2 | 2.063 | 2.5 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_2_simulate_cpu_cores | cores | 23 | 0.2487 | 0.249399 | 0.249452 | 0.249463 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_2_simulate_memory_mib | MiB | 29 | 182.207031 | 182.248437 | 182.379063 | 182.414062 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_2_compile_cpu_cores | cores | 27 | 0.010409 | 0.010729 | 0.010827 | 0.01083 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_2_compile_memory_mib | MiB | 29 | 102.878906 | 102.888281 | 102.910156 | 102.910156 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |

## Repeats

3 run(s), median run 2, spread 4.304895%.

## Comparison

No previous baseline of this preset and host class.

## Node-size rows

| Variant | Result | Jobs/s | Peak memory MiB | Peak disk MiB | First limit | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| simulate slots 1, level 0 | completed | 0.262349 | - | - | - | - |
| simulate slots 2, level 0 | not_run | - | - | - | - | simulate scaled to 2: 2 Ready on dsy-worker4, dsy-worker5, fits; requests {'cpu': '250m', 'memory': '640Mi'}, affinity none, node selector {'dsy.dev/pool': 'simulate'}; Ready at rest, not loaded: the second pod was killed for memory at an earlier 410Mi slot, and loading it at the current 640Mi slot is not measured |

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
