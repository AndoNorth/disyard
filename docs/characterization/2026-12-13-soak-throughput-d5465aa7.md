# throughput on soak, wsl-8c-23g, 2026-12-13

Kind: **baseline**. Flags: `cpu_throttled`, `shared_daemon`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-13-soak-throughput-d5465aa7` |
| git sha | `d5465aa75a41f9234becf6539d7ee02e88d9fab8` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | soak, file `3e92955c3500f63e6cfc6fce7168074c7fe49de4eec6f836630e3b2628039e13` |
| nodes | control-plane 1 x 1 CPUs, 1536 MiB; infra 1 x 2 CPUs, 8192 MiB; obs 1 x 0.5 CPUs, 1536 MiB; compile 1 x 0.5 CPUs, 1536 MiB; simulate 2 x 0.5 CPUs, 1024 MiB; aggregate 1 x 0.5 CPUs, 1536 MiB |
| load | characterize-throughput, fixed, `6ee4e40b40583245a8b26619dff063c503de4827be348853f78da4e53fbcede7` |
| host class | wsl-8c-23g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 24034 MiB |
| slots | compile 1, simulate_low 1, simulate_high 2 |
| caps | open 2000, global 1000, short 1000, long 100 |
| quotas | acme 1000, e2e 1000, steady 400, flood 1000, long 100 |
| heartbeat | 60 s |
| checkpoint interval | 600 s |
| scenario | `6ee4e40b40583245a8b26619dff063c503de4827be348853f78da4e53fbcede7`, seeds 16 |
| cache state | warm |
| quiet check | passed |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| s1_l0_saturation_jobs_per_s | jobs/s | 1 | 0.274476 | 0.274476 | 0.274476 | 0.274476 | `ledger: achieved rate at the first rate that rose under 5 percent` |
| s1_l0_saturation_offered_per_s | jobs/s | 1 | 1 | 1 | 1 | 1 | `scenario: the offered rate of the saturation step` |
| s1_l0_saturation_seconds_per_job | s | 1 | 3.643305 | 3.643305 | 3.643305 | 3.643305 | `ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12` |
| s1_l1_saturation_jobs_per_s | jobs/s | 1 | 0.106947 | 0.106947 | 0.106947 | 0.106947 | `ledger: achieved rate at the first rate that rose under 5 percent` |
| s1_l1_saturation_offered_per_s | jobs/s | 1 | 0.4 | 0.4 | 0.4 | 0.4 | `scenario: the offered rate of the saturation step` |
| s1_l1_saturation_seconds_per_job | s | 1 | 9.350418 | 9.350418 | 9.350418 | 9.350418 | `ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12` |
| s2_l0_saturation_jobs_per_s | jobs/s | 1 | 0.274251 | 0.274251 | 0.274251 | 0.274251 | `ledger: achieved rate at the first rate that rose under 5 percent` |
| s2_l0_saturation_offered_per_s | jobs/s | 1 | 2 | 2 | 2 | 2 | `scenario: the offered rate of the saturation step` |
| s2_l0_saturation_seconds_per_job | s | 1 | 3.646291 | 3.646291 | 3.646291 | 3.646291 | `ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12` |
| s2_l1_saturation_jobs_per_s | jobs/s | 1 | 0.202987 | 0.202987 | 0.202987 | 0.202987 | `ledger: achieved rate at the first rate that rose under 5 percent (not reached, the highest achieved rate)` |
| s2_l1_saturation_offered_per_s | jobs/s | 1 | 0.4 | 0.4 | 0.4 | 0.4 | `scenario: the offered rate of the saturation step` |
| s2_l1_saturation_seconds_per_job | s | 1 | 4.926416 | 4.926416 | 4.926416 | 4.926416 | `ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12` |
| s1_l0_r0_25_achieved_jobs_per_s | jobs/s | 1 | 0.246163 | 0.246163 | 0.246163 | 0.246163 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r0_25_completions_per_s | jobs/s | 11 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r0_25_simulate_cpu_cores | cores | 8 | 0.062455 | 0.244301 | 0.286647 | 0.291353 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l0_r0_25_simulate_memory_mib | MiB | 8 | 257.484375 | 257.488281 | 257.488281 | 257.488281 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r0_25_compile_cpu_cores | cores | 8 | 0.010254 | 0.010414 | 0.010524 | 0.010537 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l0_r0_25_compile_memory_mib | MiB | 8 | 97.460938 | 97.488281 | 97.488281 | 97.488281 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r0_25_aggregate_cpu_cores | cores | 8 | 0.181067 | 0.221401 | 0.224676 | 0.22504 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l0_r0_25_aggregate_memory_mib | MiB | 8 | 300.222656 | 335.945312 | 335.945312 | 335.945312 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l0_r0_25_cluster_pods_cpu_cores | cores | 8 | 0.83624 | 0.943463 | 0.965093 | 0.967496 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l0_r0_25_cluster_pods_memory_mib | MiB | 8 | 5034.244141 | 5067.427344 | 5072.172031 | 5072.699219 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l0_r0_25_cluster_nodes_cpu_cores | cores | 8 | 1.100945 | 1.196653 | 1.202609 | 1.20327 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l0_r0_25_cluster_nodes_memory_mib | MiB | 8 | 7628.240234 | 7666.859766 | 7703.741836 | 7707.839844 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s1_l0_r0_5_achieved_jobs_per_s | jobs/s | 1 | 0.273057 | 0.273057 | 0.273057 | 0.273057 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r0_5_completions_per_s | jobs/s | 10 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r0_5_simulate_cpu_cores | cores | 7 | 0.077699 | 0.087904 | 0.092604 | 0.093126 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l0_r0_5_simulate_memory_mib | MiB | 7 | 257.199219 | 257.207031 | 257.207031 | 257.207031 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r0_5_compile_cpu_cores | cores | 7 | 0.010352 | 0.010479 | 0.01053 | 0.010535 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l0_r0_5_compile_memory_mib | MiB | 7 | 97.457031 | 97.457031 | 97.457031 | 97.457031 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r0_5_aggregate_cpu_cores | cores | 7 | 0.216925 | 0.233803 | 0.247588 | 0.24912 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l0_r0_5_aggregate_memory_mib | MiB | 7 | 296.78125 | 312.784375 | 334.388594 | 336.789062 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l0_r0_5_cluster_pods_cpu_cores | cores | 7 | 0.983512 | 1.029903 | 1.047775 | 1.049761 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l0_r0_5_cluster_pods_memory_mib | MiB | 7 | 5039.03125 | 5066.589844 | 5094.876562 | 5098.019531 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l0_r0_5_cluster_nodes_cpu_cores | cores | 7 | 1.218198 | 1.265253 | 1.2682 | 1.268528 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l0_r0_5_cluster_nodes_memory_mib | MiB | 7 | 7630.21875 | 7704.439062 | 7707.731797 | 7708.097656 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s1_l0_r1_achieved_jobs_per_s | jobs/s | 1 | 0.274476 | 0.274476 | 0.274476 | 0.274476 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r1_completions_per_s | jobs/s | 21 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r1_simulate_cpu_cores | cores | 14 | 0.057212 | 0.133588 | 0.167644 | 0.172728 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l0_r1_simulate_memory_mib | MiB | 14 | 132.861328 | 146.605469 | 146.605469 | 146.605469 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r1_compile_cpu_cores | cores | 14 | 0.010406 | 0.010557 | 0.010571 | 0.010573 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l0_r1_compile_memory_mib | MiB | 14 | 97.457031 | 97.460938 | 97.460938 | 97.460938 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r1_aggregate_cpu_cores | cores | 14 | 0.231662 | 0.249618 | 0.249956 | 0.249991 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l0_r1_aggregate_memory_mib | MiB | 14 | 300.130859 | 338.90625 | 338.90625 | 338.90625 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l0_r1_cluster_pods_cpu_cores | cores | 14 | 0.956228 | 1.284916 | 1.327314 | 1.333299 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l0_r1_cluster_pods_memory_mib | MiB | 14 | 4952.582031 | 5003.343359 | 5008.506523 | 5008.628906 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l0_r1_cluster_nodes_cpu_cores | cores | 14 | 1.212574 | 1.515395 | 1.540527 | 1.543715 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l0_r1_cluster_nodes_memory_mib | MiB | 14 | 7660.578125 | 7709.921875 | 7716.420859 | 7716.828125 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s1_l0_r2_achieved_jobs_per_s | jobs/s | 1 | 0.276233 | 0.276233 | 0.276233 | 0.276233 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r2_completions_per_s | jobs/s | 42 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r2_simulate_cpu_cores | cores | 29 | 0.019965 | 0.171147 | 0.208974 | 0.208974 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l0_r2_simulate_memory_mib | MiB | 29 | 132.902344 | 136.625 | 157.074219 | 157.074219 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r2_compile_cpu_cores | cores | 29 | 0.01037 | 0.010492 | 0.010599 | 0.010619 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l0_r2_compile_memory_mib | MiB | 29 | 97.457031 | 97.460938 | 97.460938 | 97.460938 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r2_aggregate_cpu_cores | cores | 29 | 0.249086 | 0.249893 | 0.249994 | 0.250011 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l0_r2_aggregate_memory_mib | MiB | 29 | 293.761719 | 341.371094 | 342.394531 | 342.394531 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l0_r2_cluster_pods_cpu_cores | cores | 29 | 0.7833 | 1.580629 | 1.661106 | 1.670072 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l0_r2_cluster_pods_memory_mib | MiB | 29 | 4917.339844 | 4977.5 | 5013.531719 | 5015.578125 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l0_r2_cluster_nodes_cpu_cores | cores | 29 | 1.003001 | 1.818606 | 1.931406 | 1.947449 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l0_r2_cluster_nodes_memory_mib | MiB | 29 | 7637.269531 | 7719.060938 | 7769.25 | 7773.324219 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s1_l0_r4_achieved_jobs_per_s | jobs/s | 1 | 0.275381 | 0.275381 | 0.275381 | 0.275381 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l0_r4_completions_per_s | jobs/s | 86 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s1_l0_r4_simulate_cpu_cores | cores | 58 | 0.010653 | 0.206418 | 0.208288 | 0.208674 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l0_r4_simulate_memory_mib | MiB | 58 | 132.957031 | 152.007031 | 203.476562 | 203.476562 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l0_r4_compile_cpu_cores | cores | 58 | 0.010373 | 0.010513 | 0.010548 | 0.010548 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l0_r4_compile_memory_mib | MiB | 58 | 97.457031 | 97.484375 | 97.488281 | 97.488281 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l0_r4_aggregate_cpu_cores | cores | 58 | 0.249715 | 0.250059 | 0.25014 | 0.250141 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l0_r4_aggregate_memory_mib | MiB | 58 | 302.183594 | 344.863281 | 346.933594 | 346.933594 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l0_r4_cluster_pods_cpu_cores | cores | 58 | 0.780433 | 1.504585 | 2.118453 | 2.144085 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l0_r4_cluster_pods_memory_mib | MiB | 58 | 4897.515625 | 4989.877734 | 5047.919453 | 5054.300781 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l0_r4_cluster_nodes_cpu_cores | cores | 58 | 1.029694 | 1.788582 | 2.388693 | 2.388913 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l0_r4_cluster_nodes_memory_mib | MiB | 58 | 7612.101562 | 7691.860937 | 7746.212734 | 7752.273438 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s1_l1_r0_05_achieved_jobs_per_s | jobs/s | 1 | 0.051283 | 0.051283 | 0.051283 | 0.051283 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_05_completions_per_s | jobs/s | 22 | 0.05 | 0.1 | 0.1 | 0.1 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_05_simulate_cpu_cores | cores | 17 | 0.118234 | 0.201538 | 0.209886 | 0.209886 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_05_simulate_memory_mib | MiB | 17 | 133.25 | 205.134375 | 205.6875 | 205.6875 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_05_compile_cpu_cores | cores | 17 | 0.010345 | 0.010394 | 0.010425 | 0.010431 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_05_compile_memory_mib | MiB | 17 | 97.457031 | 97.46875 | 97.480469 | 97.480469 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_05_aggregate_cpu_cores | cores | 17 | 0.056891 | 0.095221 | 0.102074 | 0.103024 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_05_aggregate_memory_mib | MiB | 17 | 264.832031 | 266.03125 | 288.849063 | 293.195312 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_05_cluster_pods_cpu_cores | cores | 17 | 0.592097 | 0.744675 | 0.766017 | 0.769437 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l1_r0_05_cluster_pods_memory_mib | MiB | 17 | 4836.765625 | 4900.775781 | 4903.728437 | 4904.242188 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l1_r0_05_cluster_nodes_cpu_cores | cores | 17 | 0.824412 | 0.997998 | 1.027882 | 1.033565 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l1_r0_05_cluster_nodes_memory_mib | MiB | 17 | 7587.617188 | 7690.910937 | 7695.463437 | 7696.039062 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s1_l1_r0_1_achieved_jobs_per_s | jobs/s | 1 | 0.098396 | 0.098396 | 0.098396 | 0.098396 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_1_completions_per_s | jobs/s | 22 | 0.1 | 0.1 | 0.2 | 0.2 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_1_simulate_cpu_cores | cores | 16 | 0.219163 | 0.222461 | 0.222832 | 0.222897 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_1_simulate_memory_mib | MiB | 16 | 204.679688 | 204.691406 | 204.691406 | 204.691406 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_1_compile_cpu_cores | cores | 16 | 0.010392 | 0.010513 | 0.010581 | 0.010593 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_1_compile_memory_mib | MiB | 16 | 97.457031 | 97.457031 | 97.457031 | 97.457031 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_1_aggregate_cpu_cores | cores | 16 | 0.091581 | 0.099668 | 0.100994 | 0.101214 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_1_aggregate_memory_mib | MiB | 16 | 265.589844 | 278.128906 | 283.185742 | 284.078125 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_1_cluster_pods_cpu_cores | cores | 16 | 0.762177 | 0.787751 | 0.795847 | 0.796565 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l1_r0_1_cluster_pods_memory_mib | MiB | 16 | 4942.648438 | 4965.828125 | 4980.428125 | 4982.816406 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l1_r0_1_cluster_nodes_cpu_cores | cores | 16 | 1.008865 | 1.019353 | 1.02637 | 1.026699 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l1_r0_1_cluster_nodes_memory_mib | MiB | 16 | 7738.470703 | 7748.783203 | 7759.084375 | 7760.488281 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s1_l1_r0_2_achieved_jobs_per_s | jobs/s | 1 | 0.106832 | 0.106832 | 0.106832 | 0.106832 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_2_completions_per_s | jobs/s | 43 | 0.1 | 0.18 | 0.2 | 0.2 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_2_simulate_cpu_cores | cores | 30 | 0.24402 | 0.24492 | 0.245061 | 0.245068 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_2_simulate_memory_mib | MiB | 30 | 204.699219 | 205.453125 | 426.214844 | 426.214844 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_2_compile_cpu_cores | cores | 30 | 0.010385 | 0.010477 | 0.010526 | 0.010544 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_2_compile_memory_mib | MiB | 30 | 97.457031 | 97.460938 | 97.484375 | 97.484375 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_2_aggregate_cpu_cores | cores | 30 | 0.101988 | 0.105482 | 0.108473 | 0.109471 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_2_aggregate_memory_mib | MiB | 30 | 285.103516 | 352.113281 | 352.527344 | 352.527344 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_2_cluster_pods_cpu_cores | cores | 30 | 0.813361 | 0.877369 | 0.884135 | 0.886427 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l1_r0_2_cluster_pods_memory_mib | MiB | 30 | 4991.158203 | 5067.564453 | 5210.344922 | 5235.1875 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l1_r0_2_cluster_nodes_cpu_cores | cores | 30 | 1.072382 | 1.112916 | 1.115524 | 1.115805 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l1_r0_2_cluster_nodes_memory_mib | MiB | 30 | 7697.615234 | 7758.003906 | 7870.956875 | 7873.421875 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s1_l1_r0_4_achieved_jobs_per_s | jobs/s | 1 | 0.106947 | 0.106947 | 0.106947 | 0.106947 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s1_l1_r0_4_completions_per_s | jobs/s | 65 | 0.1 | 0.1 | 0.2 | 0.2 | `ledger: job ends in 10 s buckets` |
| s1_l1_r0_4_simulate_cpu_cores | cores | 46 | 0.240413 | 0.243664 | 0.244241 | 0.244251 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_4_simulate_memory_mib | MiB | 46 | 204.714844 | 204.742188 | 204.933594 | 204.933594 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_4_compile_cpu_cores | cores | 46 | 0.010429 | 0.010543 | 0.010627 | 0.010627 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_4_compile_memory_mib | MiB | 46 | 97.457031 | 97.460938 | 97.484375 | 97.484375 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s1_l1_r0_4_aggregate_cpu_cores | cores | 46 | 0.104347 | 0.107438 | 0.111292 | 0.11147 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s1_l1_r0_4_aggregate_memory_mib | MiB | 46 | 268.765625 | 325.75 | 354.136719 | 354.136719 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s1_l1_r0_4_cluster_pods_cpu_cores | cores | 46 | 0.927703 | 0.976442 | 1.017505 | 1.019203 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s1_l1_r0_4_cluster_pods_memory_mib | MiB | 46 | 5105.572266 | 5192.046875 | 5251.880469 | 5259.277344 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s1_l1_r0_4_cluster_nodes_cpu_cores | cores | 46 | 1.167463 | 1.221527 | 1.248145 | 1.248369 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s1_l1_r0_4_cluster_nodes_memory_mib | MiB | 46 | 7819.451172 | 7920.755859 | 7966.110156 | 7966.503906 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l0_r0_25_achieved_jobs_per_s | jobs/s | 1 | 0.245795 | 0.245795 | 0.245795 | 0.245795 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l0_r0_25_completions_per_s | jobs/s | 11 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s2_l0_r0_25_simulate_cpu_cores | cores | 9 | 0.11121 | 0.195856 | 0.197404 | 0.197576 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l0_r0_25_simulate_memory_mib | MiB | 9 | 240.9375 | 258.303906 | 258.315156 | 258.316406 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l0_r0_25_compile_cpu_cores | cores | 9 | 0.010233 | 0.010307 | 0.010346 | 0.010351 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l0_r0_25_compile_memory_mib | MiB | 9 | 97.453125 | 97.457031 | 97.457031 | 97.457031 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l0_r0_25_aggregate_cpu_cores | cores | 9 | 0.162841 | 0.224559 | 0.224559 | 0.224559 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l0_r0_25_aggregate_memory_mib | MiB | 9 | 271.519531 | 316.417969 | 316.417969 | 316.417969 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l0_r0_25_cluster_pods_cpu_cores | cores | 9 | 0.904481 | 0.923842 | 0.951422 | 0.954486 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l0_r0_25_cluster_pods_memory_mib | MiB | 9 | 4985.949219 | 5024.749219 | 5025.182344 | 5025.230469 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l0_r0_25_cluster_nodes_cpu_cores | cores | 9 | 1.127513 | 1.176923 | 1.20438 | 1.207431 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l0_r0_25_cluster_nodes_memory_mib | MiB | 9 | 7697.339844 | 7752.236719 | 7753.398281 | 7753.527344 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l0_r0_5_achieved_jobs_per_s | jobs/s | 1 | 0.260541 | 0.260541 | 0.260541 | 0.260541 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l0_r0_5_completions_per_s | jobs/s | 10 | 0.3 | 0.32 | 0.482 | 0.5 | `ledger: job ends in 10 s buckets` |
| s2_l0_r0_5_simulate_cpu_cores | cores | 8 | 0.087178 | 0.094113 | 0.096483 | 0.096746 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l0_r0_5_simulate_memory_mib | MiB | 8 | 241.066406 | 241.432031 | 242.175234 | 242.257812 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l0_r0_5_compile_cpu_cores | cores | 8 | 0.010411 | 0.010436 | 0.010436 | 0.010436 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l0_r0_5_compile_memory_mib | MiB | 8 | 97.457031 | 97.480469 | 97.480469 | 97.480469 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l0_r0_5_aggregate_cpu_cores | cores | 8 | 0.21357 | 0.236047 | 0.236047 | 0.236047 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l0_r0_5_aggregate_memory_mib | MiB | 8 | 235.539062 | 250.228906 | 279.002187 | 282.199219 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l0_r0_5_cluster_pods_cpu_cores | cores | 8 | 0.952249 | 0.99807 | 1.010536 | 1.011921 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l0_r0_5_cluster_pods_memory_mib | MiB | 8 | 4940.134766 | 4965.40625 | 4981.771484 | 4983.589844 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l0_r0_5_cluster_nodes_cpu_cores | cores | 8 | 1.205285 | 1.254049 | 1.260101 | 1.260773 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l0_r0_5_cluster_nodes_memory_mib | MiB | 8 | 7661.623047 | 7715.635938 | 7724.485469 | 7725.46875 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l0_r1_achieved_jobs_per_s | jobs/s | 1 | 0.274667 | 0.274667 | 0.274667 | 0.274667 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l0_r1_completions_per_s | jobs/s | 21 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s2_l0_r1_simulate_cpu_cores | cores | 15 | 0.075995 | 0.14126 | 0.16232 | 0.165437 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l0_r1_simulate_memory_mib | MiB | 15 | 241.226562 | 284.808594 | 313.548906 | 313.566406 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l0_r1_compile_cpu_cores | cores | 15 | 0.010376 | 0.010403 | 0.010458 | 0.010465 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l0_r1_compile_memory_mib | MiB | 15 | 97.457031 | 97.457031 | 97.460391 | 97.460938 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l0_r1_aggregate_cpu_cores | cores | 15 | 0.233861 | 0.24967 | 0.250037 | 0.250086 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l0_r1_aggregate_memory_mib | MiB | 15 | 317.152344 | 318.533594 | 318.792969 | 318.792969 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l0_r1_cluster_pods_cpu_cores | cores | 15 | 0.997556 | 1.285793 | 1.310511 | 1.31278 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l0_r1_cluster_pods_memory_mib | MiB | 15 | 4997.785156 | 5029.942187 | 5071.764141 | 5078.035156 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l0_r1_cluster_nodes_cpu_cores | cores | 15 | 1.232012 | 1.5517 | 1.565817 | 1.566773 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l0_r1_cluster_nodes_memory_mib | MiB | 15 | 7656.671875 | 7701.885156 | 7713.310078 | 7714.75 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l0_r2_achieved_jobs_per_s | jobs/s | 1 | 0.274251 | 0.274251 | 0.274251 | 0.274251 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l0_r2_completions_per_s | jobs/s | 43 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s2_l0_r2_simulate_cpu_cores | cores | 30 | 0.021323 | 0.244764 | 0.317321 | 0.317321 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l0_r2_simulate_memory_mib | MiB | 30 | 240.605469 | 330.921875 | 353.632812 | 353.632812 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l0_r2_compile_cpu_cores | cores | 30 | 0.010272 | 0.010388 | 0.010421 | 0.010421 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l0_r2_compile_memory_mib | MiB | 30 | 97.457031 | 97.460938 | 97.460938 | 97.460938 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l0_r2_aggregate_cpu_cores | cores | 30 | 0.245671 | 0.249885 | 0.24993 | 0.249939 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l0_r2_aggregate_memory_mib | MiB | 30 | 272.130859 | 318.949219 | 321.371094 | 321.371094 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l0_r2_cluster_pods_cpu_cores | cores | 30 | 0.749187 | 1.653667 | 1.959211 | 1.968021 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l0_r2_cluster_pods_memory_mib | MiB | 30 | 5009.5625 | 5073.489844 | 5080.470977 | 5081.453125 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l0_r2_cluster_nodes_cpu_cores | cores | 30 | 0.992564 | 1.901221 | 2.181592 | 2.194433 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l0_r2_cluster_nodes_memory_mib | MiB | 30 | 7710.978516 | 7735.794531 | 7765.983359 | 7766.882812 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l0_r4_achieved_jobs_per_s | jobs/s | 1 | 0.275531 | 0.275531 | 0.275531 | 0.275531 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l0_r4_completions_per_s | jobs/s | 86 | 0.3 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s2_l0_r4_simulate_cpu_cores | cores | 58 | 0.021221 | 0.312293 | 0.4064 | 0.409572 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l0_r4_simulate_memory_mib | MiB | 58 | 240.757812 | 283.21875 | 324.736289 | 338.191406 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l0_r4_compile_cpu_cores | cores | 58 | 0.010329 | 0.010422 | 0.010497 | 0.010508 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l0_r4_compile_memory_mib | MiB | 58 | 97.457031 | 97.460938 | 97.515625 | 97.515625 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l0_r4_aggregate_cpu_cores | cores | 58 | 0.249755 | 0.249959 | 0.250061 | 0.250061 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l0_r4_aggregate_memory_mib | MiB | 58 | 291.232422 | 324.614844 | 328.871094 | 328.871094 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l0_r4_cluster_pods_cpu_cores | cores | 58 | 0.766968 | 1.941027 | 2.524623 | 2.527269 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l0_r4_cluster_pods_memory_mib | MiB | 58 | 5088.132812 | 5145.623828 | 5183.020742 | 5187.734375 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l0_r4_cluster_nodes_cpu_cores | cores | 58 | 1.01682 | 2.210488 | 2.765294 | 2.827966 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l0_r4_cluster_nodes_memory_mib | MiB | 58 | 7785.443359 | 7858.008984 | 7881.207461 | 7884.050781 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l1_r0_05_achieved_jobs_per_s | jobs/s | 1 | 0.05144 | 0.05144 | 0.05144 | 0.05144 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l1_r0_05_completions_per_s | jobs/s | 21 | 0.1 | 0.1 | 0.1 | 0.1 | `ledger: job ends in 10 s buckets` |
| s2_l1_r0_05_simulate_cpu_cores | cores | 16 | 0.136898 | 0.260196 | 0.272887 | 0.273125 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_05_simulate_memory_mib | MiB | 16 | 276.992188 | 313.572266 | 373.660547 | 384.09375 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l1_r0_05_compile_cpu_cores | cores | 16 | 0.01034 | 0.01047 | 0.010476 | 0.010476 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_05_compile_memory_mib | MiB | 16 | 97.457031 | 97.458984 | 97.460938 | 97.460938 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l1_r0_05_aggregate_cpu_cores | cores | 16 | 0.05999 | 0.152858 | 0.192794 | 0.199841 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_05_aggregate_memory_mib | MiB | 16 | 244.925781 | 261.492188 | 286.208594 | 290.570312 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l1_r0_05_cluster_pods_cpu_cores | cores | 16 | 0.595966 | 0.890008 | 0.916928 | 0.919708 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l1_r0_05_cluster_pods_memory_mib | MiB | 16 | 5038.898438 | 5118.429688 | 5160.597656 | 5165.214844 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l1_r0_05_cluster_nodes_cpu_cores | cores | 16 | 0.839877 | 1.121415 | 1.132518 | 1.13415 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l1_r0_05_cluster_nodes_memory_mib | MiB | 16 | 7756.076172 | 7788.207031 | 7861.619141 | 7873.882812 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l1_r0_1_achieved_jobs_per_s | jobs/s | 1 | 0.098325 | 0.098325 | 0.098325 | 0.098325 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l1_r0_1_completions_per_s | jobs/s | 23 | 0.1 | 0.1 | 0.178 | 0.2 | `ledger: job ends in 10 s buckets` |
| s2_l1_r0_1_simulate_cpu_cores | cores | 17 | 0.221172 | 0.251264 | 0.262581 | 0.26384 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_1_simulate_memory_mib | MiB | 17 | 312.585938 | 312.628906 | 337.742188 | 342.523438 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l1_r0_1_compile_cpu_cores | cores | 17 | 0.010255 | 0.010443 | 0.010482 | 0.010489 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_1_compile_memory_mib | MiB | 17 | 97.457031 | 97.457031 | 97.460313 | 97.460938 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l1_r0_1_aggregate_cpu_cores | cores | 17 | 0.098296 | 0.101791 | 0.103747 | 0.103747 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_1_aggregate_memory_mib | MiB | 17 | 245.632812 | 286.449219 | 309.713281 | 314.144531 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l1_r0_1_cluster_pods_cpu_cores | cores | 17 | 0.772923 | 0.81342 | 0.837253 | 0.839811 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l1_r0_1_cluster_pods_memory_mib | MiB | 17 | 5088.109375 | 5172.971094 | 5227.908594 | 5236.621094 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l1_r0_1_cluster_nodes_cpu_cores | cores | 17 | 1.032048 | 1.053963 | 1.058527 | 1.058647 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l1_r0_1_cluster_nodes_memory_mib | MiB | 17 | 7802.714844 | 7855.774219 | 7857.824062 | 7857.945312 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l1_r0_2_achieved_jobs_per_s | jobs/s | 1 | 0.192365 | 0.192365 | 0.192365 | 0.192365 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l1_r0_2_completions_per_s | jobs/s | 23 | 0.2 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s2_l1_r0_2_simulate_cpu_cores | cores | 17 | 0.413403 | 0.460609 | 0.461997 | 0.462152 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_2_simulate_memory_mib | MiB | 17 | 383.84375 | 384.117188 | 384.127031 | 384.128906 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l1_r0_2_compile_cpu_cores | cores | 17 | 0.010367 | 0.010447 | 0.010532 | 0.010548 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_2_compile_memory_mib | MiB | 17 | 97.457031 | 97.470313 | 97.484375 | 97.484375 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l1_r0_2_aggregate_cpu_cores | cores | 17 | 0.166778 | 0.186667 | 0.189171 | 0.189584 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_2_aggregate_memory_mib | MiB | 17 | 252.453125 | 274.117188 | 276.053125 | 276.421875 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l1_r0_2_cluster_pods_cpu_cores | cores | 17 | 1.214212 | 1.357056 | 1.36578 | 1.366121 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l1_r0_2_cluster_pods_memory_mib | MiB | 17 | 5168.878906 | 5235.003125 | 5248.412656 | 5248.425781 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l1_r0_2_cluster_nodes_cpu_cores | cores | 17 | 1.468861 | 1.604212 | 1.610114 | 1.610354 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l1_r0_2_cluster_nodes_memory_mib | MiB | 17 | 7832.433594 | 7928.989844 | 8016.451094 | 8022.214844 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |
| s2_l1_r0_4_achieved_jobs_per_s | jobs/s | 1 | 0.202987 | 0.202987 | 0.202987 | 0.202987 | `ledger: jobs ended per second from the first acceptance to the last end` |
| s2_l1_r0_4_completions_per_s | jobs/s | 34 | 0.2 | 0.3 | 0.3 | 0.3 | `ledger: job ends in 10 s buckets` |
| s2_l1_r0_4_simulate_cpu_cores | cores | 24 | 0.47928 | 0.489044 | 0.490975 | 0.491207 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_4_simulate_memory_mib | MiB | 24 | 384.107422 | 384.161719 | 384.201055 | 384.210938 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-.*",container!=""})/1048576` |
| s2_l1_r0_4_compile_cpu_cores | cores | 24 | 0.01041 | 0.010515 | 0.010546 | 0.010553 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_4_compile_memory_mib | MiB | 24 | 97.457031 | 97.477344 | 97.484375 | 97.484375 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| s2_l1_r0_4_aggregate_cpu_cores | cores | 24 | 0.19008 | 0.196805 | 0.200055 | 0.200055 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-.*",container!=""}[2m]))` |
| s2_l1_r0_4_aggregate_memory_mib | MiB | 24 | 279.613281 | 334.598047 | 334.929688 | 334.929688 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-.*",container!=""})/1048576` |
| s2_l1_r0_4_cluster_pods_cpu_cores | cores | 24 | 1.324263 | 1.492436 | 1.524914 | 1.527495 | `sum(rate(container_cpu_usage_seconds_total{container!=""}[2m]))` |
| s2_l1_r0_4_cluster_pods_memory_mib | MiB | 24 | 5213.996094 | 5254.175781 | 5284.835781 | 5288.652344 | `sum(container_memory_working_set_bytes{container!=""})/1048576` |
| s2_l1_r0_4_cluster_nodes_cpu_cores | cores | 24 | 1.575537 | 1.748497 | 1.766425 | 1.766817 | `sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))` |
| s2_l1_r0_4_cluster_nodes_memory_mib | MiB | 24 | 7865.066406 | 7936.099219 | 7969.261172 | 7969.367188 | `sum(container_memory_working_set_bytes{id="/"})/1048576` |

## Repeats

3 run(s), median run 3, spread 13.618322%, noisy.

## Comparison

No previous baseline of this preset and host class.

## Node-size rows

| Variant | Result | Jobs/s | Peak memory MiB | Peak disk MiB | First limit | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| simulate slots 1, level 0 | completed | 0.274476 | - | - | - | - |
| simulate slots 2, level 0 | completed | 0.274251 | - | - | - | - |

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
