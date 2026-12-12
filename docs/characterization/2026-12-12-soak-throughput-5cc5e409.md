# throughput on soak, wsl-8c-23g, 2026-12-12

Kind: **baseline**. Flags: `cpu_throttled`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-12-soak-throughput-5cc5e409` |
| git sha | `5cc5e4098f633649f5d0897d3786b569e607e7f9` |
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
| s1_l0_saturation_jobs_per_s | jobs/s | 1 | 0.267106 | 0.267106 | 0.267106 | 0.267106 | `ledger: achieved rate at the first rate that rose under 5 percent` |
| s1_l0_saturation_offered_per_s | jobs/s | 1 | 1 | 1 | 1 | 1 | `scenario: the offered rate of the saturation step` |
| s1_l0_saturation_seconds_per_job | s | 1 | 3.743829 | 3.743829 | 3.743829 | 3.743829 | `ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12` |
| s1_l1_saturation_jobs_per_s | jobs/s | 1 | 0.111775 | 0.111775 | 0.111775 | 0.111775 | `ledger: achieved rate at the first rate that rose under 5 percent (not reached, the highest achieved rate)` |
| s1_l1_saturation_offered_per_s | jobs/s | 1 | 0.2 | 0.2 | 0.2 | 0.2 | `scenario: the offered rate of the saturation step` |
| s1_l1_saturation_seconds_per_job | s | 1 | 8.946546 | 8.946546 | 8.946546 | 8.946546 | `ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12` |
| s1_l0_r0_25_achieved_jobs_per_s | jobs/s | 1 | 0.24694 | 0.24694 | 0.24694 | 0.24694 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r0_25_completions_per_s | jobs/s | 11 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r0_25_simulate_cpu_cores | cores | 6 | 0.058491 | 0.063622 | 0.065213 | 0.06539 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r0_25_simulate_memory_mib | MiB | 8 | 125.570312 | 127.941406 | 127.941406 | 127.941406 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r0_25_compile_cpu_cores | cores | 7 | 0.010221 | 0.010557 | 0.010682 | 0.010696 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r0_25_compile_memory_mib | MiB | 8 | 102.914062 | 102.914062 | 102.914062 | 102.914062 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r0_5_achieved_jobs_per_s | jobs/s | 1 | 0.278426 | 0.278426 | 0.278426 | 0.278426 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r0_5_completions_per_s | jobs/s | 10 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r0_5_simulate_cpu_cores | cores | 6 | 0.064021 | 0.097002 | 0.110295 | 0.111771 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r0_5_simulate_memory_mib | MiB | 7 | 125.582031 | 125.820312 | 125.820312 | 125.820312 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r0_5_compile_cpu_cores | cores | 6 | 0.009798 | 0.010043 | 0.010073 | 0.010076 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r0_5_compile_memory_mib | MiB | 7 | 102.914062 | 102.919531 | 102.921641 | 102.921875 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r1_achieved_jobs_per_s | jobs/s | 1 | 0.267106 | 0.267106 | 0.267106 | 0.267106 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r1_completions_per_s | jobs/s | 21 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r1_simulate_cpu_cores | cores | 15 | 0.010381 | 0.162558 | 0.203077 | 0.206747 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r1_simulate_memory_mib | MiB | 16 | 125.597656 | 129.148438 | 185.520703 | 195.46875 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r1_compile_cpu_cores | cores | 14 | 0.010343 | 0.010702 | 0.010852 | 0.010874 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r1_compile_memory_mib | MiB | 16 | 102.914062 | 102.917969 | 102.917969 | 102.917969 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r2_achieved_jobs_per_s | jobs/s | 1 | 0.267727 | 0.267727 | 0.267727 | 0.267727 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r2_completions_per_s | jobs/s | 44 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r2_simulate_cpu_cores | cores | 27 | 0.01038 | 0.232309 | 0.237001 | 0.237001 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r2_simulate_memory_mib | MiB | 31 | 125.667969 | 169.796875 | 193.511719 | 193.511719 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r2_compile_cpu_cores | cores | 27 | 0.010029 | 0.010538 | 0.01118 | 0.011189 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r2_compile_memory_mib | MiB | 31 | 102.914062 | 102.917969 | 102.917969 | 102.917969 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r4_achieved_jobs_per_s | jobs/s | 1 | 0.278773 | 0.278773 | 0.278773 | 0.278773 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r4_completions_per_s | jobs/s | 85 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r4_simulate_cpu_cores | cores | 48 | 0.010312 | 0.239177 | 0.243058 | 0.243058 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l0_r4_simulate_memory_mib | MiB | 58 | 125.675781 | 128.804688 | 173.674258 | 185.089844 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r4_compile_cpu_cores | cores | 50 | 0.010013 | 0.010425 | 0.010784 | 0.011014 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l0_r4_compile_memory_mib | MiB | 58 | 102.949219 | 102.949219 | 102.988281 | 102.988281 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_05_achieved_jobs_per_s | jobs/s | 1 | 0.051451 | 0.051451 | 0.051451 | 0.051451 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_05_completions_per_s | jobs/s | 22 | 0.05 | 0.1 | 0.1 | 0.1 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_05_simulate_cpu_cores | cores | 15 | 0.111234 | 0.143095 | 0.204897 | 0.213939 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_05_simulate_memory_mib | MiB | 16 | 125.710938 | 308.816406 | 420.398438 | 420.398438 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_05_compile_cpu_cores | cores | 14 | 0.009746 | 0.010354 | 0.010448 | 0.010462 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_05_compile_memory_mib | MiB | 16 | 102.949219 | 102.964844 | 102.976562 | 102.976562 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_1_achieved_jobs_per_s | jobs/s | 1 | 0.098631 | 0.098631 | 0.098631 | 0.098631 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_1_completions_per_s | jobs/s | 23 | 0.1 | 0.1 | 0.2 | 0.2 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_1_simulate_cpu_cores | cores | 14 | 0.215989 | 0.228909 | 0.236082 | 0.23702 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_1_simulate_memory_mib | MiB | 17 | 197.230469 | 197.515625 | 197.515625 | 197.515625 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_1_compile_cpu_cores | cores | 16 | 0.009833 | 0.010306 | 0.010438 | 0.010462 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_1_compile_memory_mib | MiB | 17 | 102.949219 | 102.960156 | 102.976562 | 102.976562 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_2_achieved_jobs_per_s | jobs/s | 1 | 0.111775 | 0.111775 | 0.111775 | 0.111775 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_2_completions_per_s | jobs/s | 41 | 0.1 | 0.2 | 0.2 | 0.2 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_2_simulate_cpu_cores | cores | 27 | 0.248078 | 0.249468 | 0.24967 | 0.249714 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_2_simulate_memory_mib | MiB | 29 | 197.253906 | 197.296875 | 199.640625 | 199.640625 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_2_compile_cpu_cores | cores | 26 | 0.009887 | 0.010274 | 0.010314 | 0.010325 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| s1_l1_r0_2_compile_memory_mib | MiB | 29 | 102.953125 | 102.9625 | 102.984375 | 102.984375 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |

## Repeats

3 run(s), median run 1, spread 32.532306%, noisy.

## Comparison

No previous baseline of this preset and host class.

## Node-size rows

| Variant | Result | Jobs/s | Peak memory MiB | Peak disk MiB | First limit | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| simulate slots 1, level 0 | completed | 0.267106 | - | - | - | - |
| simulate slots 2, level 0 | not_run | - | - | - | - | simulate scaled to 2: 2 Ready on dsy-worker4, dsy-worker5, fits; requests {'cpu': '250m', 'memory': '640Mi'}, affinity none, node selector {'dsy.dev/pool': 'simulate'}; Ready at rest, not loaded: the second pod was killed for memory at an earlier 410Mi slot, and loading it at the current 640Mi slot is not measured |

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
