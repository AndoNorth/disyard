# aggregate on soak, wsl-8c-23g, 2026-12-15

Kind: **baseline**. Flags: `cpu_throttled`, `single_run`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-15-soak-aggregate-3aa3a228` |
| git sha | `3aa3a22899cc16b036657a252cdba3b4daf76392` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | soak, file `3e92955c3500f63e6cfc6fce7168074c7fe49de4eec6f836630e3b2628039e13` |
| nodes | control-plane 1 x 1 CPUs, 1536 MiB; infra 1 x 2 CPUs, 8192 MiB; obs 1 x 0.5 CPUs, 1536 MiB; compile 1 x 0.5 CPUs, 1536 MiB; simulate 2 x 0.5 CPUs, 1024 MiB; aggregate 1 x 0.5 CPUs, 1536 MiB |
| load | characterize-aggregate, fixed, `21d0bdca5804c5e1941c80cf8f42cb4ee073e0323ce6eaf0892cc90efd4da834` |
| host class | wsl-8c-23g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 24034 MiB |
| slots | aggregate 1 |
| caps | open 2000, global 1000, short 1000, long 100 |
| quotas | acme 1000, e2e 1000, steady 400, flood 1000, long 100 |
| heartbeat | 60 s |
| checkpoint interval | 600 s |
| scenario | `21d0bdca5804c5e1941c80cf8f42cb4ee073e0323ce6eaf0892cc90efd4da834`, seeds 16 |
| cache state | warm |
| quiet check | passed |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cache_lookup_s | s | 1 | 0.000018 | 0.000018 | 0.000018 | 0.000018 | `psql \timing of 100000 lookups of lookup_cache_entry's statement inside the database, divided by the lookups` |
| n100000_put_s_per_object | s | 1 | 0.005137 | 0.005137 | 0.005137 | 0.005137 | `seconds to put the results with 16 threads, per object` |
| n100000_index_build_s | s | 1 | 1.127995 | 1.127995 | 1.127995 | 1.127995 | `seconds to build the index of the results in memory` |
| n100000_aggregate_job_s | s | 1 | 692.934928 | 692.934928 | 692.934928 | 692.934928 | `seconds from the submit of the aggregate job to its end status` |
| n100000_peak_memory_mib | MiB | 1 | 716.144531 | 716.144531 | 716.144531 | 716.144531 | `max over the job's window of the aggregate pod's working set (cAdvisor)` |

## Repeats

1 run(s), median run 1, spread 0%.

## Comparison

No previous baseline of this preset and host class.

## Node-size rows

| Variant | Result | Jobs/s | Peak memory MiB | Peak disk MiB | First limit | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| aggregate over 100,000 results | stopped | - | 716.144531 | - | aggregate: deadline_exceeded | - |
| aggregate over 1,000 results | not_run | - | - | - | - | not selected in DSY_P2_AGGREGATE_SIZES |
| aggregate over 10,000 results | not_run | - | - | - | - | not selected in DSY_P2_AGGREGATE_SIZES |

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
