# nodesize-platform on soak, wsl-8c-23g, 2026-12-14

Kind: **baseline**. Flags: `cpu_throttled`, `single_run`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-14-soak-nodesize-platform-6939d22f` |
| git sha | `6939d22fe7868ec274d02c7a1cc460a249172ad4` |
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
| jobs_per_s | jobs/s | 1 | 0.240366 | 0.240366 | 0.240366 | 0.240366 | `jobs the ledger's reconcile counts completed over the seconds from the start of the load to the end of the window` |
| jobs_completed | jobs | 1 | 1051 | 1051 | 1051 | 1051 | `jobs the ledger's reconcile counts completed over the seconds from the start of the load to the end of the window` |
| quarter_1_jobs_per_s | jobs/s | 1 | 0.217724 | 0.217724 | 0.217724 | 0.217724 | `jobs that ended in quarter 1 of the window per second, from the ledger` |
| quarter_1_host_load_per_cpu | load per CPU | 1 | 0.56308 | 0.56308 | 0.56308 | 0.56308 | `mean of the host samples of quarter 1, one a minute` |
| quarter_1_host_available_mib | MiB | 1 | 15344.822483 | 15344.822483 | 15344.822483 | 15344.822483 | `mean of the host samples of quarter 1, one a minute` |
| quarter_2_jobs_per_s | jobs/s | 1 | 0.251572 | 0.251572 | 0.251572 | 0.251572 | `jobs that ended in quarter 2 of the window per second, from the ledger` |
| quarter_2_host_load_per_cpu | load per CPU | 1 | 0.231422 | 0.231422 | 0.231422 | 0.231422 | `mean of the host samples of quarter 2, one a minute` |
| quarter_2_host_available_mib | MiB | 1 | 15470.943142 | 15470.943142 | 15470.943142 | 15470.943142 | `mean of the host samples of quarter 2, one a minute` |
| quarter_3_jobs_per_s | jobs/s | 1 | 0.248828 | 0.248828 | 0.248828 | 0.248828 | `jobs that ended in quarter 3 of the window per second, from the ledger` |
| quarter_3_host_load_per_cpu | load per CPU | 1 | 0.294545 | 0.294545 | 0.294545 | 0.294545 | `mean of the host samples of quarter 3, one a minute` |
| quarter_3_host_available_mib | MiB | 1 | 15444.552083 | 15444.552083 | 15444.552083 | 15444.552083 | `mean of the host samples of quarter 3, one a minute` |
| quarter_4_jobs_per_s | jobs/s | 1 | 0.242424 | 0.242424 | 0.242424 | 0.242424 | `jobs that ended in quarter 4 of the window per second, from the ledger` |
| quarter_4_host_load_per_cpu | load per CPU | 1 | 0.229889 | 0.229889 | 0.229889 | 0.229889 | `mean of the host samples of quarter 4, one a minute` |
| quarter_4_host_available_mib | MiB | 1 | 15384.630859 | 15384.630859 | 15384.630859 | 15384.630859 | `mean of the host samples of quarter 4, one a minute` |
| last_vs_first_quarter_pct | % | 1 | 11.344538 | 11.344538 | 11.344538 | 11.344538 | `last quarter's jobs per second against the first quarter's` |
| memory_mib_admission | MiB | 72 | 93.355469 | 93.367188 | 93.442969 | 93.609375 | `working set of the pods of admission, one a minute; max is the peak` |
| memory_mib_aggregate_worker | MiB | 72 | 261.121094 | 293.719141 | 301.177031 | 305.636719 | `working set of the pods of aggregate-worker, one a minute; max is the peak` |
| memory_mib_appdb | MiB | 72 | 599.097656 | 610.098828 | 614.108711 | 622.226562 | `working set of the pods of appdb, one a minute; max is the peak` |
| memory_mib_compile_worker | MiB | 72 | 157.074219 | 157.085938 | 172.241367 | 209.269531 | `working set of the pods of compile-worker, one a minute; max is the peak` |
| memory_mib_dispatch | MiB | 72 | 117.865234 | 118.021484 | 118.278711 | 118.320312 | `working set of the pods of dispatch, one a minute; max is the peak` |
| memory_mib_dummy_control | MiB | 72 | 0.234375 | 0.234375 | 0.234375 | 0.234375 | `working set of the pods of dummy-control, one a minute; max is the peak` |
| memory_mib_dummy_infra | MiB | 72 | 0.242188 | 0.242188 | 0.242188 | 0.242188 | `working set of the pods of dummy-infra, one a minute; max is the peak` |
| memory_mib_dummy_workers | MiB | 72 | 0.207031 | 0.207031 | 0.207031 | 0.207031 | `working set of the pods of dummy-workers, one a minute; max is the peak` |
| memory_mib_mirror | MiB | 72 | 0.34375 | 0.34375 | 0.347656 | 0.347656 | `working set of the pods of mirror, one a minute; max is the peak` |
| memory_mib_node_reader | MiB | 72 | 16.746094 | 16.753906 | 16.758945 | 16.761719 | `working set of the pods of node-reader, one a minute; max is the peak` |
| memory_mib_objectstore | MiB | 72 | 281.525391 | 326.158984 | 449.283867 | 451.011719 | `working set of the pods of objectstore, one a minute; max is the peak` |
| memory_mib_placement | MiB | 72 | 56.492188 | 57.296875 | 57.53793 | 58.089844 | `working set of the pods of placement, one a minute; max is the peak` |
| memory_mib_rabbitmq | MiB | 72 | 153.994141 | 155.992188 | 156.374492 | 156.382812 | `working set of the pods of rabbitmq, one a minute; max is the peak` |
| memory_mib_simulate_worker | MiB | 72 | 299.550781 | 345.065625 | 567.095117 | 649.785156 | `working set of the pods of simulate-worker, one a minute; max is the peak` |
| memory_mib_temporal_frontend | MiB | 72 | 61.59375 | 62.124609 | 62.222656 | 62.222656 | `working set of the pods of temporal-frontend, one a minute; max is the peak` |
| memory_mib_temporal_history | MiB | 72 | 458.65625 | 458.913281 | 459.178047 | 459.183594 | `working set of the pods of temporal-history, one a minute; max is the peak` |
| memory_mib_temporal_matching | MiB | 72 | 94.121094 | 95.394141 | 95.700664 | 95.847656 | `working set of the pods of temporal-matching, one a minute; max is the peak` |
| memory_mib_temporal_web | MiB | 72 | 11.429688 | 11.585547 | 13.433594 | 13.433594 | `working set of the pods of temporal-web, one a minute; max is the peak` |
| memory_mib_temporal_worker | MiB | 72 | 50.179688 | 50.183594 | 50.508867 | 50.683594 | `working set of the pods of temporal-worker, one a minute; max is the peak` |
| memory_mib_temporaldb | MiB | 72 | 594.865234 | 611.165625 | 619.889492 | 623.214844 | `working set of the pods of temporaldb, one a minute; max is the peak` |
| memory_mib_workflow_worker_4b70729e | MiB | 72 | 103.925781 | 103.933594 | 104.065469 | 104.1875 | `working set of the pods of workflow-worker-4b70729e, one a minute; max is the peak` |
| memory_mib_workflow_worker_60faebbb | MiB | 72 | 105.015625 | 105.035156 | 105.063633 | 105.066406 | `working set of the pods of workflow-worker-60faebbb, one a minute; max is the peak` |
| memory_mib_workflow_worker_67ab3713 | MiB | 72 | 243.417969 | 247.783984 | 250.234922 | 250.417969 | `working set of the pods of workflow-worker-67ab3713, one a minute; max is the peak` |
| disk_mib_appdb | MiB | 5 | 506.144531 | 514.483594 | 516.126094 | 516.308594 | ``du` of the volume of appdb, every 15 minutes; max is the peak` |
| growth_mib_per_10k_jobs_appdb | MiB (estimate) | 1 | 323.509278 | 323.509278 | 323.509278 | 323.509278 | `least-squares slope of appdb's size against jobs ended, times 10,000` |
| projected_mib_at_100k_jobs_appdb | MiB (estimate) | 1 | 3722.641399 | 3722.641399 | 3722.641399 | 3722.641399 | `appdb's last size plus the slope times the jobs left to 100,000` |
| disk_mib_objectstore | MiB | 5 | 424.300781 | 429.167188 | 430.268281 | 430.390625 | ``du` of the volume of objectstore, every 15 minutes; max is the peak` |
| growth_mib_per_10k_jobs_objectstore | MiB (estimate) | 1 | 568.404806 | 568.404806 | 568.404806 | 568.404806 | `least-squares slope of objectstore's size against jobs ended, times 10,000` |
| projected_mib_at_100k_jobs_objectstore | MiB (estimate) | 1 | 6063.907494 | 6063.907494 | 6063.907494 | 6063.907494 | `objectstore's last size plus the slope times the jobs left to 100,000` |
| disk_mib_rabbitmq | MiB | 5 | 23.765625 | 24.790625 | 25.02125 | 25.046875 | ``du` of the volume of rabbitmq, every 15 minutes; max is the peak` |
| growth_mib_per_10k_jobs_rabbitmq | MiB (estimate) | 1 | 40.118513 | 40.118513 | 40.118513 | 40.118513 | `least-squares slope of rabbitmq's size against jobs ended, times 10,000` |
| projected_mib_at_100k_jobs_rabbitmq | MiB (estimate) | 1 | 422.665474 | 422.665474 | 422.665474 | 422.665474 | `rabbitmq's last size plus the slope times the jobs left to 100,000` |
| disk_mib_temporaldb | MiB | 5 | 1107.554688 | 1154.310937 | 1154.319375 | 1154.320312 | ``du` of the volume of temporaldb, every 15 minutes; max is the peak` |
| growth_mib_per_10k_jobs_temporaldb | MiB (estimate) | 1 | -351.486358 | -351.486358 | -351.486358 | -351.486358 | `least-squares slope of temporaldb's size against jobs ended, times 10,000` |
| projected_mib_at_100k_jobs_temporaldb | MiB (estimate) | 1 | -2391.346916 | -2391.346916 | -2391.346916 | -2391.346916 | `temporaldb's last size plus the slope times the jobs left to 100,000` |

## Repeats

1 run(s), median run 1, spread 0%.

## Comparison

No previous baseline of this preset and host class.

## Node-size rows

| Variant | Result | Jobs/s | Peak memory MiB | Peak disk MiB | First limit | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| whole platform on soak, 2 simulate slots, 16 h at full load | stopped | 0.240366 | 649.785156 | 1154.320312 | objectstore: oom_killed | stopped at 4371 s on oom_killed; the rest of the batch was cancelled and counts stopped_expected: 1108 |

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
