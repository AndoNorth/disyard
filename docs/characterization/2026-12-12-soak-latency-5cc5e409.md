# latency on soak, wsl-8c-23g, 2026-12-12

Kind: **baseline**. Flags: `cpu_throttled`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-12-soak-latency-5cc5e409` |
| git sha | `5cc5e4098f633649f5d0897d3786b569e607e7f9` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | soak, file `3e92955c3500f63e6cfc6fce7168074c7fe49de4eec6f836630e3b2628039e13` |
| nodes | control-plane 1 x 1 CPUs, 1536 MiB; infra 1 x 2 CPUs, 8192 MiB; obs 1 x 0.5 CPUs, 1536 MiB; compile 1 x 0.5 CPUs, 1536 MiB; simulate 2 x 0.5 CPUs, 1024 MiB; aggregate 1 x 0.5 CPUs, 1536 MiB |
| load | characterize-latency, fixed, `12dd03d7494c4a2c5f551394845b42aa1344fea677fc6e91716ca1ecc1c8a0a8` |
| host class | wsl-8c-23g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 24034 MiB |
| slots | compile 1, simulate 1 |
| caps | open 2000, global 1000, short 1000, long 100 |
| quotas | acme 1000, e2e 1000, steady 400, flood 1000, long 100 |
| heartbeat | 60 s |
| checkpoint interval | 600 s |
| scenario | `12dd03d7494c4a2c5f551394845b42aa1344fea677fc6e91716ca1ecc1c8a0a8`, seeds 16 |
| cache state | warm |
| quiet check | passed |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| idle_job_end_to_end_s | s | 15 | 6.783526 | 7.263557 | 7.582319 | 7.618094 | `ledger: acceptance to terminal status of each job` |
| idle_admission_wait_s | s | 15 | 0.631818 | 3 | 4.8 | 5 | `(sum by (le)(dsy_admission_wait_seconds_bucket @ 1797108969) - sum by (le)(dsy_admission_wait_seconds_bucket @ 1797108788)) or sum by (le)(dsy_admission_wait_seconds_bucket @ 1797108969) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| idle_placement_place_s | s | 30 | 0.0005 | 0.0009 | 0.00099 | 0.001 | `(sum by (le)(dsy_placement_place_seconds_bucket @ 1797108969) - sum by (le)(dsy_placement_place_seconds_bucket @ 1797108788)) or sum by (le)(dsy_placement_place_seconds_bucket @ 1797108969) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| idle_task_run_s_simulate | s | 15 | 1.666667 | 4.333333 | 4.933333 | 5 | `(sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797108969) - sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797108788)) or sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797108969) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| idle_task_run_s_aggregate | s | 15 | 3 | 4.6 | 4.96 | 5 | `(sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797108969) - sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797108788)) or sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797108969) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| saturation_job_end_to_end_s | s | 150 | 329.689119 | 619.946532 | 687.30897 | 696.193494 | `ledger: acceptance to terminal status of each job` |
| saturation_admission_wait_s | s | 150 | 0.708108 | 3.461538 | 4.846154 | 5 | `(sum by (le)(dsy_admission_wait_seconds_bucket @ 1797109749) - sum by (le)(dsy_admission_wait_seconds_bucket @ 1797108969)) or sum by (le)(dsy_admission_wait_seconds_bucket @ 1797109749) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| saturation_placement_place_s | s | 300 | 0.0005 | 0.0009 | 0.00099 | 0.001 | `(sum by (le)(dsy_placement_place_seconds_bucket @ 1797109749) - sum by (le)(dsy_placement_place_seconds_bucket @ 1797108969)) or sum by (le)(dsy_placement_place_seconds_bucket @ 1797109749) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| saturation_task_run_s_simulate | s | 150 | 2.931034 | 4.586207 | 4.958621 | 5 | `(sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797109749) - sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797108969)) or sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797109749) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| saturation_task_run_s_aggregate | s | 150 | 3.941176 | 11.875 | 14.6875 | 15 | `(sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797109749) - sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797108969)) or sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797109749) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| saturation_capacity_jobs_per_s | jobs/s | 1 | 0.201673 | 0.201673 | 0.201673 | 0.201673 | `ledger: jobs ended per second in the saturation step` |
| half_job_end_to_end_s | s | 30 | 7.708004 | 10.693041 | 13.523685 | 13.592162 | `ledger: acceptance to terminal status of each job` |
| half_admission_wait_s | s | 30 | 0.7 | 3.5 | 4.85 | 5 | `(sum by (le)(dsy_admission_wait_seconds_bucket @ 1797110078) - sum by (le)(dsy_admission_wait_seconds_bucket @ 1797109749)) or sum by (le)(dsy_admission_wait_seconds_bucket @ 1797110078) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| half_placement_place_s | s | 60 | 0.0005 | 0.0009 | 0.00099 | 0.001 | `(sum by (le)(dsy_placement_place_seconds_bucket @ 1797110078) - sum by (le)(dsy_placement_place_seconds_bucket @ 1797109749)) or sum by (le)(dsy_placement_place_seconds_bucket @ 1797110078) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| half_task_run_s_simulate | s | 30 | 2.692308 | 4.538462 | 4.953846 | 5 | `(sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797110078) - sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797109749)) or sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797110078) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |
| half_task_run_s_aggregate | s | 30 | 5 | 13 | 14.8 | 15 | `(sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797110078) - sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797109749)) or sum by (le,pool)(dsy_worker_task_seconds_bucket{exit_class="ok"} @ 1797110078) (percentiles interpolated within buckets; max is a bucket bound, stdev 0)` |

## Repeats

3 run(s), median run 2, spread 10.004003%, noisy.

## Comparison

No previous baseline of this preset and host class.

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
