# compile on soak, wsl-8c-23g, 2026-12-14

Kind: **baseline**. Flags: `cpu_throttled`, `shared_daemon`, `single_run`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-14-soak-compile-a9080eca` |
| git sha | `a9080eca2569658e3c11943c920efefe4963b7f7` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | soak, file `3e92955c3500f63e6cfc6fce7168074c7fe49de4eec6f836630e3b2628039e13` |
| nodes | control-plane 1 x 1 CPUs, 1536 MiB; infra 1 x 2 CPUs, 8192 MiB; obs 1 x 0.5 CPUs, 1536 MiB; compile 1 x 0.5 CPUs, 1536 MiB; simulate 2 x 0.5 CPUs, 1024 MiB; aggregate 1 x 0.5 CPUs, 1536 MiB |
| load | characterize-compile, fixed, `b954138dc2148d3ae3c691c6334e3df4fd925d663729c78935c6afc13e19981f` |
| host class | wsl-8c-23g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 24034 MiB |
| slots | compile 1, simulate 1 |
| caps | open 2000, global 1000, short 1000, long 100 |
| quotas | acme 1000, e2e 1000, steady 400, flood 1000, long 100 |
| heartbeat | 60 s |
| checkpoint interval | 600 s |
| scenario | `b954138dc2148d3ae3c691c6334e3df4fd925d663729c78935c6afc13e19981f`, seeds 16 |
| cache state | warm |
| quiet check | passed |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| level0_cold_builds | builds | 1 | 0 | 0 | 0 | 0 | `rise of dsy_worker_task_seconds_count{pool=compile} over the batch` |
| level0_cold_misses_gauge_delta | tasks | 1 | 0 | 0 | 0 | 0 | `dsy_state_cache_misses after the batch minus before: the gauge is refreshed by state-inputs, so it can lag the batch` |
| level0_cold_claim_rows_added | keys | 1 | 0 | 0 | 0 | 0 | `count(*) of compile_claim after the batch minus before` |
| level0_cold_batch_jobs_per_s | jobs/s | 1 | 0.204131 | 0.204131 | 0.204131 | 0.204131 | `ledger: jobs ended per second from the first acceptance to the last end` |
| level0_cold_bundle_bytes | bytes | 1 | 81920 | 81920 | 81920 | 81920 | `the source bundle's size as dsy-load uploads it` |
| level0_cold_compile_cpu_cores | cores | 30 | 0.010859 | 0.011216 | 0.01164 | 0.011688 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| level0_cold_compile_memory_mib | MiB | 33 | 97.0625 | 97.09375 | 97.097656 | 97.097656 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| level0_warm_builds | builds | 1 | 0 | 0 | 0 | 0 | `rise of dsy_worker_task_seconds_count{pool=compile} over the batch` |
| level0_warm_misses_gauge_delta | tasks | 1 | 0 | 0 | 0 | 0 | `dsy_state_cache_misses after the batch minus before: the gauge is refreshed by state-inputs, so it can lag the batch` |
| level0_warm_claim_rows_added | keys | 1 | 0 | 0 | 0 | 0 | `count(*) of compile_claim after the batch minus before` |
| level0_warm_batch_jobs_per_s | jobs/s | 1 | 0.23584 | 0.23584 | 0.23584 | 0.23584 | `ledger: jobs ended per second from the first acceptance to the last end` |
| level0_warm_bundle_bytes | bytes | 1 | 81920 | 81920 | 81920 | 81920 | `the source bundle's size as dsy-load uploads it` |
| level0_warm_compile_cpu_cores | cores | 25 | 0.010903 | 0.011316 | 0.01147 | 0.01151 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| level0_warm_compile_memory_mib | MiB | 29 | 97.0625 | 97.0625 | 97.09375 | 97.09375 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| level1_cold_builds | builds | 1 | 0 | 0 | 0 | 0 | `rise of dsy_worker_task_seconds_count{pool=compile} over the batch` |
| level1_cold_misses_gauge_delta | tasks | 1 | 0 | 0 | 0 | 0 | `dsy_state_cache_misses after the batch minus before: the gauge is refreshed by state-inputs, so it can lag the batch` |
| level1_cold_claim_rows_added | keys | 1 | 0 | 0 | 0 | 0 | `count(*) of compile_claim after the batch minus before` |
| level1_cold_batch_jobs_per_s | jobs/s | 1 | 0.233226 | 0.233226 | 0.233226 | 0.233226 | `ledger: jobs ended per second from the first acceptance to the last end` |
| level1_cold_bundle_bytes | bytes | 1 | 81920 | 81920 | 81920 | 81920 | `the source bundle's size as dsy-load uploads it` |
| level1_cold_compile_cpu_cores | cores | 27 | 0.011045 | 0.01141 | 0.011498 | 0.011498 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| level1_cold_compile_memory_mib | MiB | 29 | 97.070312 | 97.097656 | 97.101562 | 97.101562 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| level1_warm_builds | builds | 1 | 0 | 0 | 0 | 0 | `rise of dsy_worker_task_seconds_count{pool=compile} over the batch` |
| level1_warm_misses_gauge_delta | tasks | 1 | 0 | 0 | 0 | 0 | `dsy_state_cache_misses after the batch minus before: the gauge is refreshed by state-inputs, so it can lag the batch` |
| level1_warm_claim_rows_added | keys | 1 | 0 | 0 | 0 | 0 | `count(*) of compile_claim after the batch minus before` |
| level1_warm_batch_jobs_per_s | jobs/s | 1 | 0.231654 | 0.231654 | 0.231654 | 0.231654 | `ledger: jobs ended per second from the first acceptance to the last end` |
| level1_warm_bundle_bytes | bytes | 1 | 81920 | 81920 | 81920 | 81920 | `the source bundle's size as dsy-load uploads it` |
| level1_warm_compile_cpu_cores | cores | 28 | 0.011065 | 0.011321 | 0.011345 | 0.01135 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-.*",container!=""}[1m]))` |
| level1_warm_compile_memory_mib | MiB | 30 | 97.074219 | 97.101562 | 97.101562 | 97.101562 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-.*",container!=""})/1048576` |
| wasm_size_1_bytes | bytes | 1 | 19203383 | 19203383 | 19203383 | 19203383 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_2_bytes | bytes | 1 | 19192441 | 19192441 | 19192441 | 19192441 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_3_bytes | bytes | 1 | 19185295 | 19185295 | 19185295 | 19185295 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_4_bytes | bytes | 1 | 19195557 | 19195557 | 19195557 | 19195557 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_5_bytes | bytes | 1 | 19186487 | 19186487 | 19186487 | 19186487 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_6_bytes | bytes | 1 | 19205344 | 19205344 | 19205344 | 19205344 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_7_bytes | bytes | 1 | 19211938 | 19211938 | 19211938 | 19211938 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_8_bytes | bytes | 1 | 19208555 | 19208555 | 19208555 | 19208555 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_9_bytes | bytes | 1 | 19170798 | 19170798 | 19170798 | 19170798 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_10_bytes | bytes | 1 | 19172143 | 19172143 | 19172143 | 19172143 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_11_bytes | bytes | 1 | 19204360 | 19204360 | 19204360 | 19204360 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_12_bytes | bytes | 1 | 19209753 | 19209753 | 19209753 | 19209753 | `artifact size of the component a live compile-cache entry points at` |
| wasm_size_13_bytes | bytes | 1 | 19202900 | 19202900 | 19202900 | 19202900 | `artifact size of the component a live compile-cache entry points at` |
| compile_slots | slots | 1 | 1 | 1 | 1 | 1 | `replicas of the compile-worker Deployment` |

## Repeats

1 run(s), median run 1, spread 0%.

## Comparison

No previous baseline of this preset and host class.

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
