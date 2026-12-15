# nodesize-platform on soak, wsl-8c-23g, 2026-12-14

Kind: **baseline**. Flags: `cpu_throttled`, `single_run`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-14-soak-nodesize-platform-43982a2b` |
| git sha | `43982a2b70a34a4cda6296f834f3b710f87f2616` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | soak, file `3e92955c3500f63e6cfc6fce7168074c7fe49de4eec6f836630e3b2628039e13` |
| nodes | control-plane 1 x 1 CPUs, 1536 MiB; infra 1 x 2 CPUs, 8192 MiB; obs 1 x 0.5 CPUs, 1536 MiB; compile 1 x 0.5 CPUs, 1536 MiB; simulate 2 x 0.5 CPUs, 1024 MiB; aggregate 1 x 0.5 CPUs, 1536 MiB |
| load | nodesize-platform, fixed, `864d3fd8a817cf46d1bbbdf5cceb39df64ca6a802a1c6f60ac3650d6cd398cda` |
| host class | wsl-8c-23g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 24034 MiB |
| slots | compile 1, simulate 2, aggregate 1 |
| caps | open 2000, global 1000, short 1000, long 100 |
| quotas | acme 1000, e2e 1000, steady 400, flood 1000, long 100 |
| heartbeat | 60 s |
| checkpoint interval | 600 s |
| scenario | `864d3fd8a817cf46d1bbbdf5cceb39df64ca6a802a1c6f60ac3650d6cd398cda`, seeds 16050 |
| cache state | warm |
| quiet check | passed |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| jobs_per_s | jobs/s | 1 | 0.267507 | 0.267507 | 0.267507 | 0.267507 | `jobs the ledger's reconcile counts completed over the seconds from the start of the load to the end of the window` |
| jobs_completed | jobs | 1 | 15409 | 15409 | 15409 | 15409 | `jobs the ledger's reconcile counts completed over the seconds from the start of the load to the end of the window` |
| quarter_1_jobs_per_s | jobs/s | 1 | 0.261587 | 0.261587 | 0.261587 | 0.261587 | `jobs that ended in quarter 1 of the window per second, from the ledger` |
| quarter_1_host_load_per_cpu | load per CPU | 1 | 0.279286 | 0.279286 | 0.279286 | 0.279286 | `mean of the host samples of quarter 1, one a minute` |
| quarter_1_host_available_mib | MiB | 1 | 15522.215645 | 15522.215645 | 15522.215645 | 15522.215645 | `mean of the host samples of quarter 1, one a minute` |
| quarter_2_jobs_per_s | jobs/s | 1 | 0.261726 | 0.261726 | 0.261726 | 0.261726 | `jobs that ended in quarter 2 of the window per second, from the ledger` |
| quarter_2_host_load_per_cpu | load per CPU | 1 | 0.238703 | 0.238703 | 0.238703 | 0.238703 | `mean of the host samples of quarter 2, one a minute` |
| quarter_2_host_available_mib | MiB | 1 | 15951.514278 | 15951.514278 | 15951.514278 | 15951.514278 | `mean of the host samples of quarter 2, one a minute` |
| quarter_3_jobs_per_s | jobs/s | 1 | 0.261587 | 0.261587 | 0.261587 | 0.261587 | `jobs that ended in quarter 3 of the window per second, from the ledger` |
| quarter_3_host_load_per_cpu | load per CPU | 1 | 0.260846 | 0.260846 | 0.260846 | 0.260846 | `mean of the host samples of quarter 3, one a minute` |
| quarter_3_host_available_mib | MiB | 1 | 15827.168903 | 15827.168903 | 15827.168903 | 15827.168903 | `mean of the host samples of quarter 3, one a minute` |
| quarter_4_jobs_per_s | jobs/s | 1 | 0.284919 | 0.284919 | 0.284919 | 0.284919 | `jobs that ended in quarter 4 of the window per second, from the ledger` |
| quarter_4_host_load_per_cpu | load per CPU | 1 | 0.251245 | 0.251245 | 0.251245 | 0.251245 | `mean of the host samples of quarter 4, one a minute` |
| quarter_4_host_available_mib | MiB | 1 | 15633.450493 | 15633.450493 | 15633.450493 | 15633.450493 | `mean of the host samples of quarter 4, one a minute` |
| last_vs_first_quarter_pct | % | 1 | 8.919565 | 8.919565 | 8.919565 | 8.919565 | `last quarter's jobs per second against the first quarter's` |
| memory_mib_admission | MiB | 926 | 91.617188 | 91.644531 | 92.136719 | 94.96875 | `working set of the pods of admission, one a minute; max is the peak` |
| memory_mib_aggregate_worker | MiB | 926 | 398.972656 | 572.5625 | 631.133789 | 641.914062 | `working set of the pods of aggregate-worker, one a minute; max is the peak` |
| memory_mib_appdb | MiB | 926 | 699.753906 | 750.164062 | 780.842773 | 789.785156 | `working set of the pods of appdb, one a minute; max is the peak` |
| memory_mib_compile_worker | MiB | 926 | 101.945312 | 102.552734 | 103.287109 | 105.960938 | `working set of the pods of compile-worker, one a minute; max is the peak` |
| memory_mib_dispatch | MiB | 926 | 106.113281 | 106.484375 | 106.853516 | 107.246094 | `working set of the pods of dispatch, one a minute; max is the peak` |
| memory_mib_dummy_control | MiB | 926 | 0.234375 | 0.234375 | 0.234375 | 0.234375 | `working set of the pods of dummy-control, one a minute; max is the peak` |
| memory_mib_dummy_infra | MiB | 926 | 0.242188 | 0.242188 | 0.242188 | 0.242188 | `working set of the pods of dummy-infra, one a minute; max is the peak` |
| memory_mib_dummy_workers | MiB | 926 | 0.207031 | 0.207031 | 0.207031 | 0.207031 | `working set of the pods of dummy-workers, one a minute; max is the peak` |
| memory_mib_mirror | MiB | 926 | 0.34375 | 0.34375 | 0.347656 | 0.847656 | `working set of the pods of mirror, one a minute; max is the peak` |
| memory_mib_node_reader | MiB | 926 | 23.207031 | 23.214844 | 23.300781 | 23.308594 | `working set of the pods of node-reader, one a minute; max is the peak` |
| memory_mib_objectstore | MiB | 926 | 660.003906 | 723.273438 | 747.326172 | 780.789062 | `working set of the pods of objectstore, one a minute; max is the peak` |
| memory_mib_placement | MiB | 926 | 58.394531 | 59.171875 | 59.578125 | 60.050781 | `working set of the pods of placement, one a minute; max is the peak` |
| memory_mib_rabbitmq | MiB | 926 | 216.121094 | 217.611328 | 218.045898 | 218.671875 | `working set of the pods of rabbitmq, one a minute; max is the peak` |
| memory_mib_simulate_worker | MiB | 926 | 317.5 | 343.65625 | 388.961914 | 638.238281 | `working set of the pods of simulate-worker, one a minute; max is the peak` |
| memory_mib_temporal_frontend | MiB | 926 | 57.90625 | 58.539062 | 59.300781 | 59.714844 | `working set of the pods of temporal-frontend, one a minute; max is the peak` |
| memory_mib_temporal_history | MiB | 926 | 453.292969 | 459.496094 | 459.749023 | 460.183594 | `working set of the pods of temporal-history, one a minute; max is the peak` |
| memory_mib_temporal_matching | MiB | 926 | 93.419922 | 95.074219 | 95.585938 | 96.03125 | `working set of the pods of temporal-matching, one a minute; max is the peak` |
| memory_mib_temporal_web | MiB | 926 | 12.695312 | 12.861328 | 13.271484 | 15.273438 | `working set of the pods of temporal-web, one a minute; max is the peak` |
| memory_mib_temporal_worker | MiB | 926 | 52.269531 | 52.386719 | 52.75 | 53 | `working set of the pods of temporal-worker, one a minute; max is the peak` |
| memory_mib_temporaldb | MiB | 926 | 625.921875 | 668.177734 | 677.09668 | 681.636719 | `working set of the pods of temporaldb, one a minute; max is the peak` |
| memory_mib_workflow_worker_c43ea52b | MiB | 926 | 238.259766 | 240.878906 | 241.980469 | 243.140625 | `working set of the pods of workflow-worker-c43ea52b, one a minute; max is the peak` |
| disk_mib_appdb | MiB | 62 | 829.958984 | 961.936328 | 992.062891 | 994.898438 | ``du` of the volume of appdb, every 15 minutes; max is the peak` |
| growth_mib_per_10k_jobs_appdb | MiB (estimate) | 1 | 206.8307 | 206.8307 | 206.8307 | 206.8307 | `least-squares slope of appdb's size against jobs ended, times 10,000` |
| projected_mib_at_100k_jobs_appdb | MiB (estimate) | 1 | 2748.160912 | 2748.160912 | 2748.160912 | 2748.160912 | `appdb's last size plus the slope times the jobs left to 100,000` |
| disk_mib_objectstore | MiB | 62 | 570.580078 | 639.916406 | 657.893047 | 660.175781 | ``du` of the volume of objectstore, every 15 minutes; max is the peak` |
| growth_mib_per_10k_jobs_objectstore | MiB (estimate) | 1 | 120.879466 | 120.879466 | 120.879466 | 120.879466 | `least-squares slope of objectstore's size against jobs ended, times 10,000` |
| projected_mib_at_100k_jobs_objectstore | MiB (estimate) | 1 | 1684.846836 | 1684.846836 | 1684.846836 | 1684.846836 | `objectstore's last size plus the slope times the jobs left to 100,000` |
| disk_mib_rabbitmq | MiB | 62 | 60.792969 | 71.425781 | 73.466562 | 73.933594 | ``du` of the volume of rabbitmq, every 15 minutes; max is the peak` |
| growth_mib_per_10k_jobs_rabbitmq | MiB (estimate) | 1 | 21.891582 | 21.891582 | 21.891582 | 21.891582 | `least-squares slope of rabbitmq's size against jobs ended, times 10,000` |
| projected_mib_at_100k_jobs_rabbitmq | MiB (estimate) | 1 | 257.76978 | 257.76978 | 257.76978 | 257.76978 | `rabbitmq's last size plus the slope times the jobs left to 100,000` |
| disk_mib_temporaldb | MiB | 62 | 1363.671875 | 1531.569922 | 1551.439258 | 1551.570312 | ``du` of the volume of temporaldb, every 15 minutes; max is the peak` |
| growth_mib_per_10k_jobs_temporaldb | MiB (estimate) | 1 | 254.308318 | 254.308318 | 254.308318 | 254.308318 | `least-squares slope of temporaldb's size against jobs ended, times 10,000` |
| projected_mib_at_100k_jobs_temporaldb | MiB (estimate) | 1 | 3707.291063 | 3707.291063 | 3707.291063 | 3707.291063 | `temporaldb's last size plus the slope times the jobs left to 100,000` |

## Repeats

1 run(s), median run 1, spread 0%.

## Comparison

No previous baseline of this preset and host class.

## Node-size rows

| Variant | Result | Jobs/s | Peak memory MiB | Peak disk MiB | First limit | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| whole platform on soak, 2 simulate slots, 16 h at full load | completed | 0.267507 | 789.785156 | 1551.570312 | - | - |

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
