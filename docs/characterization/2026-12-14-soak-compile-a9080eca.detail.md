# compile on soak, 2026-12-14

Run `2026-12-14-soak-compile-a9080eca` at `a9080eca` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 1 repeats, median run 1, spread 0.0%; flags: cpu_throttled, shared_daemon, single_run.

Slots: {'compile': 1, 'simulate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Builds per batch of 100 jobs

builds per cache key: no source counts them. `dsy_state_cache_misses` has no label and the compile pool exports no `dsy_worker_task_seconds` series, so a batch's builds are the compile cache entries it added, and `compile_claim` holds one row per claimed key, so it gives the distinct keys of a batch, not the builds of one key: a labelled builds counter is a revisit of the workflow lane (#12) and the cache-collapse criterion of the soak waits for it.

Compile slots: 1.

| set | batch | builds | claim rows added | cache entries added | jobs/s | s per build (p50) | CPU s per build |
| --- | --- | --- | --- | --- | --- | --- | --- |
| level0 | cold | 0 | 0 | 0 | 0.204 | n/a | n/a |
| level0 | warm | 0 | 0 | 0 | 0.236 | n/a | n/a |
| level1 | cold | 0 | 0 | 0 | 0.233 | n/a | n/a |
| level1 | warm | 0 | 0 | 0 | 0.232 | n/a | n/a |

No batch built anything, cold or warm: a bundle with a new name added no cache entry and no claim row, so every one of the 400 jobs hit the cache and the cold and warm batches were not told apart. The cost of one build and the one-build-per-key rule are not measured by this run.

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| level0_cold_builds | 1 | 0 | 0 | 0 | builds |
| level0_cold_misses_gauge_delta | 1 | 0 | 0 | 0 | tasks |
| level0_cold_claim_rows_added | 1 | 0 | 0 | 0 | keys |
| level0_cold_batch_jobs_per_s | 1 | 0.2041 | 0.2041 | 0.2041 | jobs/s |
| level0_cold_bundle_bytes | 1 | 8.192e+04 | 8.192e+04 | 8.192e+04 | bytes |
| level0_cold_compile_cpu_cores | 30 | 0.01086 | 0.01164 | 0.01169 | cores |
| level0_cold_compile_memory_mib | 33 | 97.06 | 97.1 | 97.1 | MiB |
| level0_warm_builds | 1 | 0 | 0 | 0 | builds |
| level0_warm_misses_gauge_delta | 1 | 0 | 0 | 0 | tasks |
| level0_warm_claim_rows_added | 1 | 0 | 0 | 0 | keys |
| level0_warm_batch_jobs_per_s | 1 | 0.2358 | 0.2358 | 0.2358 | jobs/s |
| level0_warm_bundle_bytes | 1 | 8.192e+04 | 8.192e+04 | 8.192e+04 | bytes |
| level0_warm_compile_cpu_cores | 25 | 0.0109 | 0.01147 | 0.01151 | cores |
| level0_warm_compile_memory_mib | 29 | 97.06 | 97.09 | 97.09 | MiB |
| level1_cold_builds | 1 | 0 | 0 | 0 | builds |
| level1_cold_misses_gauge_delta | 1 | 0 | 0 | 0 | tasks |
| level1_cold_claim_rows_added | 1 | 0 | 0 | 0 | keys |
| level1_cold_batch_jobs_per_s | 1 | 0.2332 | 0.2332 | 0.2332 | jobs/s |
| level1_cold_bundle_bytes | 1 | 8.192e+04 | 8.192e+04 | 8.192e+04 | bytes |
| level1_cold_compile_cpu_cores | 27 | 0.01105 | 0.0115 | 0.0115 | cores |
| level1_cold_compile_memory_mib | 29 | 97.07 | 97.1 | 97.1 | MiB |
| level1_warm_builds | 1 | 0 | 0 | 0 | builds |
| level1_warm_misses_gauge_delta | 1 | 0 | 0 | 0 | tasks |
| level1_warm_claim_rows_added | 1 | 0 | 0 | 0 | keys |
| level1_warm_batch_jobs_per_s | 1 | 0.2317 | 0.2317 | 0.2317 | jobs/s |
| level1_warm_bundle_bytes | 1 | 8.192e+04 | 8.192e+04 | 8.192e+04 | bytes |
| level1_warm_compile_cpu_cores | 28 | 0.01106 | 0.01135 | 0.01135 | cores |
| level1_warm_compile_memory_mib | 30 | 97.07 | 97.1 | 97.1 | MiB |
| wasm_size_1_bytes | 1 | 1.92e+07 | 1.92e+07 | 1.92e+07 | bytes |
| wasm_size_2_bytes | 1 | 1.919e+07 | 1.919e+07 | 1.919e+07 | bytes |
| wasm_size_3_bytes | 1 | 1.919e+07 | 1.919e+07 | 1.919e+07 | bytes |
| wasm_size_4_bytes | 1 | 1.92e+07 | 1.92e+07 | 1.92e+07 | bytes |
| wasm_size_5_bytes | 1 | 1.919e+07 | 1.919e+07 | 1.919e+07 | bytes |
| wasm_size_6_bytes | 1 | 1.921e+07 | 1.921e+07 | 1.921e+07 | bytes |
| wasm_size_7_bytes | 1 | 1.921e+07 | 1.921e+07 | 1.921e+07 | bytes |
| wasm_size_8_bytes | 1 | 1.921e+07 | 1.921e+07 | 1.921e+07 | bytes |
| wasm_size_9_bytes | 1 | 1.917e+07 | 1.917e+07 | 1.917e+07 | bytes |
| wasm_size_10_bytes | 1 | 1.917e+07 | 1.917e+07 | 1.917e+07 | bytes |
| wasm_size_11_bytes | 1 | 1.92e+07 | 1.92e+07 | 1.92e+07 | bytes |
| wasm_size_12_bytes | 1 | 1.921e+07 | 1.921e+07 | 1.921e+07 | bytes |
| wasm_size_13_bytes | 1 | 1.92e+07 | 1.92e+07 | 1.92e+07 | bytes |
| compile_slots | 1 | 1 | 1 | 1 | slots |
