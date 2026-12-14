# footprint on soak, wsl-8c-23g, 2026-12-14

Kind: **baseline**. Flags: `cpu_throttled`, `shared_daemon`, `single_run`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-14-soak-footprint-4e99fa60` |
| git sha | `4e99fa60a960c89511d5074549c2017764fe5d9c` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | soak, file `3e92955c3500f63e6cfc6fce7168074c7fe49de4eec6f836630e3b2628039e13` |
| nodes | control-plane 1 x 1 CPUs, 1536 MiB; infra 1 x 2 CPUs, 8192 MiB; obs 1 x 0.5 CPUs, 1536 MiB; compile 1 x 0.5 CPUs, 1536 MiB; simulate 2 x 0.5 CPUs, 1024 MiB; aggregate 1 x 0.5 CPUs, 1536 MiB |
| load | characterize-footprint, fixed, `7f0d96f3462b1ede5eeff12558b1000ab5a38a1c7a55cc0a058c5c593804b137` |
| host class | wsl-8c-23g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 24034 MiB |
| slots | compile 1, simulate 1 |
| caps | open 2000, global 1000, short 1000, long 100 |
| quotas | acme 1000, e2e 1000, steady 400, flood 1000, long 100 |
| heartbeat | 60 s |
| checkpoint interval | 600 s |
| scenario | `7f0d96f3462b1ede5eeff12558b1000ab5a38a1c7a55cc0a058c5c593804b137`, seeds 16 |
| cache state | warm |
| quiet check | passed |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| idle_admission_cpu_cores | cores | 16 | 0.028952 | 0.029648 | 0.029844 | 0.029875 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_admission_memory_mib | MiB | 20 | 92.027344 | 92.191406 | 92.257852 | 92.273438 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_aggregate_worker_cpu_cores | cores | 17 | 0.010914 | 0.011237 | 0.011796 | 0.011878 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_aggregate_worker_memory_mib | MiB | 20 | 149.773438 | 152.96875 | 152.96875 | 152.96875 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_appdb_cpu_cores | cores | 18 | 0.046757 | 0.094944 | 0.100216 | 0.101296 | `sum(rate(container_cpu_usage_seconds_total{pod=~"appdb-[0-9]+",container!=""}[1m]))` |
| idle_appdb_memory_mib | MiB | 20 | 537.210938 | 555.434375 | 555.441406 | 555.441406 | `sum(container_memory_working_set_bytes{pod=~"appdb-[0-9]+",container!=""})/1048576` |
| idle_collector_cpu_cores | cores | 18 | 0.002757 | 0.003183 | 0.003379 | 0.003379 | `sum(rate(container_cpu_usage_seconds_total{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_collector_memory_mib | MiB | 20 | 52.046875 | 72.929688 | 72.932852 | 72.933594 | `sum(container_memory_working_set_bytes{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_compile_worker_cpu_cores | cores | 16 | 0.010955 | 0.011559 | 0.011803 | 0.011803 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_compile_worker_memory_mib | MiB | 20 | 124.296875 | 126.492188 | 126.492188 | 126.492188 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_coredns_cpu_cores | cores | 18 | 0.00935 | 0.009947 | 0.01086 | 0.01097 | `sum(rate(container_cpu_usage_seconds_total{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_coredns_memory_mib | MiB | 20 | 18.722656 | 19.042969 | 19.078125 | 19.078125 | `sum(container_memory_working_set_bytes{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_dispatch_cpu_cores | cores | 19 | 0.020775 | 0.021228 | 0.021833 | 0.021833 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dispatch-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_dispatch_memory_mib | MiB | 20 | 119.820312 | 119.925781 | 119.951094 | 119.957031 | `sum(container_memory_working_set_bytes{pod=~"dispatch-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_dummy_control_cpu_cores | cores | 18 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-control-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_dummy_control_memory_mib | MiB | 20 | 0.234375 | 0.234375 | 0.234375 | 0.234375 | `sum(container_memory_working_set_bytes{pod=~"dummy-control-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_dummy_infra_cpu_cores | cores | 17 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-infra-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_dummy_infra_memory_mib | MiB | 20 | 0.242188 | 0.242188 | 0.242188 | 0.242188 | `sum(container_memory_working_set_bytes{pod=~"dummy-infra-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_dummy_workers_cpu_cores | cores | 19 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_dummy_workers_memory_mib | MiB | 20 | 0.207031 | 0.207031 | 0.207031 | 0.207031 | `sum(container_memory_working_set_bytes{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_grafana_cpu_cores | cores | 18 | 0.009277 | 0.010232 | 0.011063 | 0.011096 | `sum(rate(container_cpu_usage_seconds_total{pod=~"grafana-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_grafana_memory_mib | MiB | 20 | 239.121094 | 239.175781 | 239.175781 | 239.175781 | `sum(container_memory_working_set_bytes{pod=~"grafana-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_kindnet_cpu_cores | cores | 20 | 0.0029 | 0.003963 | 0.004048 | 0.004066 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kindnet-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_kindnet_memory_mib | MiB | 20 | 121.189453 | 122.305078 | 122.519531 | 122.519531 | `sum(container_memory_working_set_bytes{pod=~"kindnet-[a-z0-9]{5}",container!=""})/1048576` |
| idle_kube_proxy_cpu_cores | cores | 20 | 0.001691 | 0.001966 | 0.002165 | 0.002195 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kube-proxy-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_kube_proxy_memory_mib | MiB | 20 | 114.371094 | 114.730859 | 114.740703 | 114.742188 | `sum(container_memory_working_set_bytes{pod=~"kube-proxy-[a-z0-9]{5}",container!=""})/1048576` |
| idle_kube_state_metrics_cpu_cores | cores | 19 | 0.000439 | 0.000535 | 0.000552 | 0.000555 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_kube_state_metrics_memory_mib | MiB | 20 | 16.40625 | 16.539062 | 16.539062 | 16.539062 | `sum(container_memory_working_set_bytes{pod=~"kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_loki_cpu_cores | cores | 18 | 0.006643 | 0.007021 | 0.007425 | 0.007508 | `sum(rate(container_cpu_usage_seconds_total{pod=~"loki-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_loki_memory_mib | MiB | 20 | 111.015625 | 112.769531 | 112.975195 | 113.023438 | `sum(container_memory_working_set_bytes{pod=~"loki-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_mirror_cpu_cores | cores | 20 | 0.000078 | 0.000084 | 0.000087 | 0.000087 | `sum(rate(container_cpu_usage_seconds_total{pod=~"mirror-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_mirror_memory_mib | MiB | 20 | 0.34375 | 0.347656 | 0.347656 | 0.347656 | `sum(container_memory_working_set_bytes{pod=~"mirror-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_node_reader_cpu_cores | cores | 20 | 0 | 0.003166 | 0.006134 | 0.006386 | `sum(rate(container_cpu_usage_seconds_total{pod=~"node-reader-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_node_reader_memory_mib | MiB | 20 | 17.25 | 17.855469 | 17.855469 | 17.855469 | `sum(container_memory_working_set_bytes{pod=~"node-reader-[a-z0-9]{5}",container!=""})/1048576` |
| idle_objectstore_cpu_cores | cores | 20 | 0.009678 | 0.011998 | 0.020972 | 0.023057 | `sum(rate(container_cpu_usage_seconds_total{pod=~"objectstore-[0-9]+",container!=""}[1m]))` |
| idle_objectstore_memory_mib | MiB | 20 | 288.345703 | 291.204687 | 291.816406 | 291.816406 | `sum(container_memory_working_set_bytes{pod=~"objectstore-[0-9]+",container!=""})/1048576` |
| idle_placement_cpu_cores | cores | 18 | 0.011052 | 0.011252 | 0.011463 | 0.011481 | `sum(rate(container_cpu_usage_seconds_total{pod=~"placement-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_placement_memory_mib | MiB | 20 | 56.539062 | 56.566406 | 56.566406 | 56.566406 | `sum(container_memory_working_set_bytes{pod=~"placement-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_prometheus_cpu_cores | cores | 19 | 0.00807 | 0.01035 | 0.011066 | 0.011066 | `sum(rate(container_cpu_usage_seconds_total{pod=~"prometheus-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_prometheus_memory_mib | MiB | 20 | 291.199219 | 291.851953 | 291.855469 | 291.855469 | `sum(container_memory_working_set_bytes{pod=~"prometheus-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_pyroscope_cpu_cores | cores | 19 | 0.008873 | 0.011122 | 0.011715 | 0.011715 | `sum(rate(container_cpu_usage_seconds_total{pod=~"pyroscope-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_pyroscope_memory_mib | MiB | 20 | 91.980469 | 110.817969 | 118.566406 | 118.566406 | `sum(container_memory_working_set_bytes{pod=~"pyroscope-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_rabbitmq_cpu_cores | cores | 17 | 0.011607 | 0.01181 | 0.012284 | 0.012375 | `sum(rate(container_cpu_usage_seconds_total{pod=~"rabbitmq-[0-9]+",container!=""}[1m]))` |
| idle_rabbitmq_memory_mib | MiB | 20 | 152.408203 | 152.746094 | 153.005547 | 153.066406 | `sum(container_memory_working_set_bytes{pod=~"rabbitmq-[0-9]+",container!=""})/1048576` |
| idle_role_aggregate_cpu_cores | cores | 17 | 0.010914 | 0.011237 | 0.011796 | 0.011878 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_role_aggregate_memory_mib | MiB | 20 | 149.773438 | 152.96875 | 152.96875 | 152.96875 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_role_compile_cpu_cores | cores | 16 | 0.010955 | 0.011559 | 0.011803 | 0.011803 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_role_compile_memory_mib | MiB | 20 | 124.296875 | 126.492188 | 126.492188 | 126.492188 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_role_control_plane_cpu_cores | cores | 20 | 0.092337 | 0.100117 | 0.115638 | 0.118595 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|placement-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_role_control_plane_memory_mib | MiB | 20 | 705.048828 | 705.141016 | 705.233828 | 705.238281 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|placement-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_role_infra_cpu_cores | cores | 20 | 0.163433 | 0.206925 | 0.222843 | 0.225175 | `sum(rate(container_cpu_usage_seconds_total{pod=~"appdb-[0-9]+\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|objectstore-[0-9]+\|rabbitmq-[0-9]+\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+",container!=""}[1m]))` |
| idle_role_infra_memory_mib | MiB | 20 | 2272.730469 | 2337.033594 | 2338.798789 | 2338.820312 | `sum(container_memory_working_set_bytes{pod=~"appdb-[0-9]+\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|objectstore-[0-9]+\|rabbitmq-[0-9]+\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+",container!=""})/1048576` |
| idle_role_obs_cpu_cores | cores | 20 | 0.047102 | 0.054265 | 0.059694 | 0.060382 | `sum(rate(container_cpu_usage_seconds_total{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_role_obs_memory_mib | MiB | 20 | 1011.085938 | 1129.917578 | 1143.498437 | 1143.542969 | `sum(container_memory_working_set_bytes{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_role_simulate_cpu_cores | cores | 20 | 0.02159 | 0.022526 | 0.022529 | 0.02253 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_role_simulate_memory_mib | MiB | 20 | 259.097656 | 264.746875 | 264.753906 | 264.753906 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_role_system_cpu_cores | cores | 20 | 0.013929 | 0.018349 | 0.021814 | 0.022289 | `sum(rate(container_cpu_usage_seconds_total{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_role_system_memory_mib | MiB | 20 | 272.068359 | 272.760547 | 272.927891 | 272.953125 | `sum(container_memory_working_set_bytes{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}",container!=""})/1048576` |
| idle_role_workers_other_cpu_cores | cores | 19 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_role_workers_other_memory_mib | MiB | 20 | 0.207031 | 0.207031 | 0.207031 | 0.207031 | `sum(container_memory_working_set_bytes{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_simulate_worker_cpu_cores | cores | 20 | 0.02159 | 0.022526 | 0.022529 | 0.02253 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_simulate_worker_memory_mib | MiB | 20 | 259.097656 | 264.746875 | 264.753906 | 264.753906 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_state_inputs_cpu_cores | cores | 18 | 0.011125 | 0.013482 | 0.013619 | 0.013619 | `sum(rate(container_cpu_usage_seconds_total{pod=~"state-inputs-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_state_inputs_memory_mib | MiB | 20 | 69.671875 | 71.573437 | 72.480469 | 72.480469 | `sum(container_memory_working_set_bytes{pod=~"state-inputs-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_tempo_cpu_cores | cores | 18 | 0.002865 | 0.004433 | 0.015799 | 0.018127 | `sum(rate(container_cpu_usage_seconds_total{pod=~"tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_tempo_memory_mib | MiB | 20 | 120.191406 | 237.019531 | 237.348594 | 237.425781 | `sum(container_memory_working_set_bytes{pod=~"tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_temporal_frontend_cpu_cores | cores | 20 | 0.0088 | 0.009519 | 0.009828 | 0.009828 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-frontend-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_temporal_frontend_memory_mib | MiB | 20 | 62.390625 | 62.394531 | 62.394531 | 62.394531 | `sum(container_memory_working_set_bytes{pod=~"temporal-frontend-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_temporal_history_cpu_cores | cores | 19 | 0.042268 | 0.049223 | 0.05035 | 0.05035 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-history-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_temporal_history_memory_mib | MiB | 20 | 445.388672 | 452.998828 | 453.128906 | 453.128906 | `sum(container_memory_working_set_bytes{pod=~"temporal-history-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_temporal_matching_cpu_cores | cores | 20 | 0.014625 | 0.015201 | 0.016029 | 0.016029 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-matching-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_temporal_matching_memory_mib | MiB | 20 | 97.681641 | 98.775781 | 98.972656 | 98.972656 | `sum(container_memory_working_set_bytes{pod=~"temporal-matching-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_temporal_web_cpu_cores | cores | 19 | 0.000085 | 0.000161 | 0.000174 | 0.000174 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-web-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_temporal_web_memory_mib | MiB | 20 | 11.458984 | 12.371875 | 12.378906 | 12.378906 | `sum(container_memory_working_set_bytes{pod=~"temporal-web-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_temporal_worker_cpu_cores | cores | 17 | 0.006333 | 0.006868 | 0.007099 | 0.007099 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_temporal_worker_memory_mib | MiB | 20 | 50.160156 | 50.167969 | 50.167969 | 50.167969 | `sum(container_memory_working_set_bytes{pod=~"temporal-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_temporaldb_cpu_cores | cores | 19 | 0.023996 | 0.028157 | 0.033488 | 0.033488 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporaldb-[0-9]+",container!=""}[1m]))` |
| idle_temporaldb_memory_mib | MiB | 20 | 633.894531 | 664.562891 | 664.742188 | 664.742188 | `sum(container_memory_working_set_bytes{pod=~"temporaldb-[0-9]+",container!=""})/1048576` |
| idle_total_cpu_cores | cores | 20 | 0.353085 | 0.404879 | 0.421778 | 0.425174 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|aggregate-worker-[a-z0-9]+-[a-z0-9]{5}\|appdb-[0-9]+\|collector-[a-z0-9]+-[a-z0-9]{5}\|compile-worker-[a-z0-9]+-[a-z0-9]{5}\|coredns-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|dummy-workers-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}\|objectstore-[0-9]+\|placement-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|rabbitmq-[0-9]+\|simulate-worker-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_total_memory_mib | MiB | 20 | 4790.023438 | 4987.448828 | 5001.551406 | 5002.246094 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|aggregate-worker-[a-z0-9]+-[a-z0-9]{5}\|appdb-[0-9]+\|collector-[a-z0-9]+-[a-z0-9]{5}\|compile-worker-[a-z0-9]+-[a-z0-9]{5}\|coredns-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|dummy-workers-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}\|objectstore-[0-9]+\|placement-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|rabbitmq-[0-9]+\|simulate-worker-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_workflow_worker_4b70729e_cpu_cores | cores | 17 | 0.011209 | 0.011513 | 0.011586 | 0.011593 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_workflow_worker_4b70729e_memory_mib | MiB | 20 | 104.40625 | 104.410938 | 104.417969 | 104.417969 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_workflow_worker_60faebbb_cpu_cores | cores | 20 | 0.011349 | 0.016733 | 0.035187 | 0.037207 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_workflow_worker_60faebbb_memory_mib | MiB | 20 | 104.949219 | 105.035547 | 105.109375 | 105.109375 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| idle_workflow_worker_67ab3713_cpu_cores | cores | 18 | 0.01439 | 0.014727 | 0.015187 | 0.015226 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| idle_workflow_worker_67ab3713_memory_mib | MiB | 20 | 227.017578 | 227.055078 | 227.058594 | 227.058594 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_admission_cpu_cores | cores | 35 | 0.028329 | 0.030282 | 0.03152 | 0.03152 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_admission_memory_mib | MiB | 41 | 91.304688 | 91.875 | 92.046875 | 92.046875 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_aggregate_worker_cpu_cores | cores | 40 | 0.118522 | 0.139096 | 0.248973 | 0.248973 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_aggregate_worker_memory_mib | MiB | 41 | 169.871094 | 225.1875 | 230.777344 | 230.777344 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_appdb_cpu_cores | cores | 37 | 0.092234 | 0.129132 | 0.139295 | 0.139295 | `sum(rate(container_cpu_usage_seconds_total{pod=~"appdb-[0-9]+",container!=""}[1m]))` |
| load_appdb_memory_mib | MiB | 41 | 488.523438 | 511.042969 | 539.935156 | 540.089844 | `sum(container_memory_working_set_bytes{pod=~"appdb-[0-9]+",container!=""})/1048576` |
| load_collector_cpu_cores | cores | 34 | 0.004383 | 0.004783 | 0.004896 | 0.004898 | `sum(rate(container_cpu_usage_seconds_total{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_collector_memory_mib | MiB | 41 | 55.164062 | 55.996094 | 55.996094 | 55.996094 | `sum(container_memory_working_set_bytes{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_compile_worker_cpu_cores | cores | 36 | 0.010394 | 0.011215 | 0.011986 | 0.011986 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_compile_worker_memory_mib | MiB | 41 | 116.640625 | 121.476562 | 124.296875 | 124.296875 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_coredns_cpu_cores | cores | 34 | 0.011721 | 0.013214 | 0.014308 | 0.014308 | `sum(rate(container_cpu_usage_seconds_total{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_coredns_memory_mib | MiB | 41 | 18.539062 | 18.984375 | 19.070312 | 19.070312 | `sum(container_memory_working_set_bytes{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_dispatch_cpu_cores | cores | 36 | 0.023331 | 0.024861 | 0.027469 | 0.028663 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dispatch-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_dispatch_memory_mib | MiB | 41 | 118.703125 | 120.457031 | 120.46875 | 120.46875 | `sum(container_memory_working_set_bytes{pod=~"dispatch-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_dummy_control_cpu_cores | cores | 35 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-control-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_dummy_control_memory_mib | MiB | 41 | 0.234375 | 0.234375 | 0.234375 | 0.234375 | `sum(container_memory_working_set_bytes{pod=~"dummy-control-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_dummy_infra_cpu_cores | cores | 36 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-infra-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_dummy_infra_memory_mib | MiB | 41 | 0.242188 | 0.242188 | 0.242188 | 0.242188 | `sum(container_memory_working_set_bytes{pod=~"dummy-infra-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_dummy_workers_cpu_cores | cores | 36 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_dummy_workers_memory_mib | MiB | 41 | 0.207031 | 0.207031 | 0.207031 | 0.207031 | `sum(container_memory_working_set_bytes{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_grafana_cpu_cores | cores | 36 | 0.009223 | 0.011314 | 0.014913 | 0.015857 | `sum(rate(container_cpu_usage_seconds_total{pod=~"grafana-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_grafana_memory_mib | MiB | 41 | 238.832031 | 239.441406 | 239.460938 | 239.460938 | `sum(container_memory_working_set_bytes{pod=~"grafana-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_kindnet_cpu_cores | cores | 41 | 0.003234 | 0.003901 | 0.004797 | 0.005163 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kindnet-[a-z0-9]{5}",container!=""}[1m]))` |
| load_kindnet_memory_mib | MiB | 41 | 118.539062 | 120.019531 | 121.189844 | 121.394531 | `sum(container_memory_working_set_bytes{pod=~"kindnet-[a-z0-9]{5}",container!=""})/1048576` |
| load_kube_proxy_cpu_cores | cores | 41 | 0.001548 | 0.002281 | 0.002587 | 0.002591 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kube-proxy-[a-z0-9]{5}",container!=""}[1m]))` |
| load_kube_proxy_memory_mib | MiB | 41 | 112.109375 | 117.078125 | 117.839062 | 117.84375 | `sum(container_memory_working_set_bytes{pod=~"kube-proxy-[a-z0-9]{5}",container!=""})/1048576` |
| load_kube_state_metrics_cpu_cores | cores | 36 | 0.000421 | 0.000537 | 0.000589 | 0.000589 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_kube_state_metrics_memory_mib | MiB | 41 | 16.914062 | 17.074219 | 17.078125 | 17.078125 | `sum(container_memory_working_set_bytes{pod=~"kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_loki_cpu_cores | cores | 38 | 0.007065 | 0.007789 | 0.008164 | 0.008164 | `sum(rate(container_cpu_usage_seconds_total{pod=~"loki-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_loki_memory_mib | MiB | 41 | 107.09375 | 112.363281 | 114.960938 | 114.960938 | `sum(container_memory_working_set_bytes{pod=~"loki-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_mirror_cpu_cores | cores | 38 | 0.000069 | 0.000091 | 0.000094 | 0.000095 | `sum(rate(container_cpu_usage_seconds_total{pod=~"mirror-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_mirror_memory_mib | MiB | 41 | 0.34375 | 0.34375 | 0.34375 | 0.34375 | `sum(container_memory_working_set_bytes{pod=~"mirror-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_node_reader_cpu_cores | cores | 41 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"node-reader-[a-z0-9]{5}",container!=""}[1m]))` |
| load_node_reader_memory_mib | MiB | 41 | 14.910156 | 16.402344 | 17.234375 | 17.25 | `sum(container_memory_working_set_bytes{pod=~"node-reader-[a-z0-9]{5}",container!=""})/1048576` |
| load_objectstore_cpu_cores | cores | 41 | 0.051172 | 0.055994 | 0.05988 | 0.061225 | `sum(rate(container_cpu_usage_seconds_total{pod=~"objectstore-[0-9]+",container!=""}[1m]))` |
| load_objectstore_memory_mib | MiB | 41 | 261.9375 | 280.4375 | 285.441406 | 285.527344 | `sum(container_memory_working_set_bytes{pod=~"objectstore-[0-9]+",container!=""})/1048576` |
| load_placement_cpu_cores | cores | 36 | 0.011376 | 0.012187 | 0.012372 | 0.012405 | `sum(rate(container_cpu_usage_seconds_total{pod=~"placement-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_placement_memory_mib | MiB | 41 | 56.539062 | 57.320312 | 57.320312 | 57.320312 | `sum(container_memory_working_set_bytes{pod=~"placement-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_prometheus_cpu_cores | cores | 35 | 0.008227 | 0.010782 | 0.011839 | 0.012086 | `sum(rate(container_cpu_usage_seconds_total{pod=~"prometheus-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_prometheus_memory_mib | MiB | 41 | 288.546875 | 290.023438 | 291.315625 | 291.335938 | `sum(container_memory_working_set_bytes{pod=~"prometheus-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_pyroscope_cpu_cores | cores | 36 | 0.010091 | 0.011192 | 0.012738 | 0.012883 | `sum(rate(container_cpu_usage_seconds_total{pod=~"pyroscope-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_pyroscope_memory_mib | MiB | 41 | 94.765625 | 104.851562 | 110.132812 | 110.132812 | `sum(container_memory_working_set_bytes{pod=~"pyroscope-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_rabbitmq_cpu_cores | cores | 37 | 0.011421 | 0.012086 | 0.01251 | 0.012574 | `sum(rate(container_cpu_usage_seconds_total{pod=~"rabbitmq-[0-9]+",container!=""}[1m]))` |
| load_rabbitmq_memory_mib | MiB | 41 | 150.574219 | 151.90625 | 152.886719 | 152.886719 | `sum(container_memory_working_set_bytes{pod=~"rabbitmq-[0-9]+",container!=""})/1048576` |
| load_role_aggregate_cpu_cores | cores | 40 | 0.118522 | 0.139096 | 0.248973 | 0.248973 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_role_aggregate_memory_mib | MiB | 41 | 169.871094 | 225.1875 | 230.777344 | 230.777344 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_role_compile_cpu_cores | cores | 36 | 0.010394 | 0.011215 | 0.011986 | 0.011986 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_role_compile_memory_mib | MiB | 41 | 116.640625 | 121.476562 | 124.296875 | 124.296875 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_role_control_plane_cpu_cores | cores | 41 | 0.108918 | 0.121252 | 0.12364 | 0.12393 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|placement-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_role_control_plane_memory_mib | MiB | 41 | 699.171875 | 701.855469 | 702.441406 | 702.441406 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|placement-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_role_infra_cpu_cores | cores | 41 | 0.226939 | 0.29086 | 0.304118 | 0.304852 | `sum(rate(container_cpu_usage_seconds_total{pod=~"appdb-[0-9]+\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|objectstore-[0-9]+\|rabbitmq-[0-9]+\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+",container!=""}[1m]))` |
| load_role_infra_memory_mib | MiB | 41 | 2077.222656 | 2177.707031 | 2255.929688 | 2266.078125 | `sum(container_memory_working_set_bytes{pod=~"appdb-[0-9]+\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|objectstore-[0-9]+\|rabbitmq-[0-9]+\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+",container!=""})/1048576` |
| load_role_obs_cpu_cores | cores | 40 | 0.048613 | 0.060506 | 0.06841 | 0.072025 | `sum(rate(container_cpu_usage_seconds_total{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_role_obs_memory_mib | MiB | 41 | 1067.988281 | 1121.625 | 1140.428125 | 1142.460938 | `sum(container_memory_working_set_bytes{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_role_simulate_cpu_cores | cores | 41 | 0.044273 | 0.056772 | 0.073517 | 0.084133 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_role_simulate_memory_mib | MiB | 41 | 240.402344 | 254.699219 | 259.898438 | 260.078125 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_role_system_cpu_cores | cores | 41 | 0.01569 | 0.018878 | 0.019609 | 0.019633 | `sum(rate(container_cpu_usage_seconds_total{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}",container!=""}[1m]))` |
| load_role_system_memory_mib | MiB | 41 | 264.183594 | 269.523438 | 270.052344 | 270.183594 | `sum(container_memory_working_set_bytes{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}",container!=""})/1048576` |
| load_role_workers_other_cpu_cores | cores | 36 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_role_workers_other_memory_mib | MiB | 41 | 0.207031 | 0.207031 | 0.207031 | 0.207031 | `sum(container_memory_working_set_bytes{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_simulate_worker_cpu_cores | cores | 41 | 0.044273 | 0.056772 | 0.073517 | 0.084133 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_simulate_worker_memory_mib | MiB | 41 | 240.402344 | 254.699219 | 259.898438 | 260.078125 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_state_inputs_cpu_cores | cores | 39 | 0.010386 | 0.013457 | 0.013832 | 0.013832 | `sum(rate(container_cpu_usage_seconds_total{pod=~"state-inputs-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_state_inputs_memory_mib | MiB | 41 | 68.804688 | 70.949219 | 71.855469 | 71.855469 | `sum(container_memory_working_set_bytes{pod=~"state-inputs-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_tempo_cpu_cores | cores | 36 | 0.004146 | 0.008123 | 0.017008 | 0.019328 | `sum(rate(container_cpu_usage_seconds_total{pod=~"tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_tempo_memory_mib | MiB | 41 | 174.015625 | 251.101562 | 252.761719 | 252.761719 | `sum(container_memory_working_set_bytes{pod=~"tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_temporal_frontend_cpu_cores | cores | 37 | 0.011546 | 0.012869 | 0.015037 | 0.015987 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-frontend-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_temporal_frontend_memory_mib | MiB | 41 | 62.398438 | 62.40625 | 63.027344 | 63.027344 | `sum(container_memory_working_set_bytes{pod=~"temporal-frontend-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_temporal_history_cpu_cores | cores | 37 | 0.042482 | 0.049896 | 0.052989 | 0.053987 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-history-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_temporal_history_memory_mib | MiB | 41 | 439.023438 | 439.132812 | 439.178125 | 439.179688 | `sum(container_memory_working_set_bytes{pod=~"temporal-history-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_temporal_matching_cpu_cores | cores | 37 | 0.016261 | 0.018142 | 0.019743 | 0.019743 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-matching-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_temporal_matching_memory_mib | MiB | 41 | 97.441406 | 97.457031 | 97.464844 | 97.464844 | `sum(container_memory_working_set_bytes{pod=~"temporal-matching-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_temporal_web_cpu_cores | cores | 37 | 0.000081 | 0.000176 | 0.000223 | 0.000223 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-web-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_temporal_web_memory_mib | MiB | 41 | 11.179688 | 11.242188 | 11.253906 | 11.253906 | `sum(container_memory_working_set_bytes{pod=~"temporal-web-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_temporal_worker_cpu_cores | cores | 39 | 0.005679 | 0.006171 | 0.00715 | 0.00715 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_temporal_worker_memory_mib | MiB | 41 | 50.105469 | 50.15625 | 50.175781 | 50.175781 | `sum(container_memory_working_set_bytes{pod=~"temporal-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_temporaldb_cpu_cores | cores | 38 | 0.022158 | 0.028523 | 0.0321 | 0.03247 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporaldb-[0-9]+",container!=""}[1m]))` |
| load_temporaldb_memory_mib | MiB | 41 | 524.097656 | 594.074219 | 626.473438 | 634.546875 | `sum(container_memory_working_set_bytes{pod=~"temporaldb-[0-9]+",container!=""})/1048576` |
| load_total_cpu_cores | cores | 41 | 0.561841 | 0.656679 | 0.731244 | 0.768605 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|aggregate-worker-[a-z0-9]+-[a-z0-9]{5}\|appdb-[0-9]+\|collector-[a-z0-9]+-[a-z0-9]{5}\|compile-worker-[a-z0-9]+-[a-z0-9]{5}\|coredns-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|dummy-workers-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}\|objectstore-[0-9]+\|placement-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|rabbitmq-[0-9]+\|simulate-worker-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_total_memory_mib | MiB | 41 | 4644.097656 | 4820.03125 | 4919.842188 | 4923.367188 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|aggregate-worker-[a-z0-9]+-[a-z0-9]{5}\|appdb-[0-9]+\|collector-[a-z0-9]+-[a-z0-9]{5}\|compile-worker-[a-z0-9]+-[a-z0-9]{5}\|coredns-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|dummy-workers-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}\|objectstore-[0-9]+\|placement-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|rabbitmq-[0-9]+\|simulate-worker-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_workflow_worker_4b70729e_cpu_cores | cores | 36 | 0.010722 | 0.011653 | 0.012181 | 0.012181 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_workflow_worker_4b70729e_memory_mib | MiB | 41 | 104.648438 | 104.730469 | 104.734375 | 104.734375 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_workflow_worker_60faebbb_cpu_cores | cores | 36 | 0.010675 | 0.011437 | 0.011893 | 0.012082 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_workflow_worker_60faebbb_memory_mib | MiB | 41 | 104.945312 | 104.949219 | 104.980469 | 104.980469 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_workflow_worker_67ab3713_cpu_cores | cores | 37 | 0.03393 | 0.035514 | 0.036758 | 0.036976 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_workflow_worker_67ab3713_memory_mib | MiB | 41 | 223.035156 | 223.214844 | 223.789062 | 223.789062 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_admission_cpu_cores | cores | 36 | 0.022014 | 0.022916 | 0.023078 | 0.023078 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_admission_memory_mib | MiB | 40 | 87.527344 | 179.669141 | 179.760117 | 179.789062 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_aggregate_worker_cpu_cores | cores | 39 | 0.109893 | 0.122359 | 0.219904 | 0.219904 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_aggregate_worker_memory_mib | MiB | 40 | 165.132812 | 269.253125 | 272.464844 | 272.464844 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_appdb_cpu_cores | cores | 37 | 0.084824 | 0.121071 | 0.137421 | 0.144457 | `sum(rate(container_cpu_usage_seconds_total{pod=~"appdb-[0-9]+",container!=""}[1m]))` |
| load_plain_appdb_memory_mib | MiB | 40 | 454.039062 | 465.433594 | 477.308594 | 477.308594 | `sum(container_memory_working_set_bytes{pod=~"appdb-[0-9]+",container!=""})/1048576` |
| load_plain_collector_cpu_cores | cores | 36 | 0.004054 | 0.004839 | 0.005043 | 0.005051 | `sum(rate(container_cpu_usage_seconds_total{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_collector_memory_mib | MiB | 40 | 56.175781 | 56.219531 | 56.25 | 56.25 | `sum(container_memory_working_set_bytes{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_compile_worker_cpu_cores | cores | 36 | 0.003962 | 0.004369 | 0.004531 | 0.004531 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_compile_worker_memory_mib | MiB | 40 | 99.011719 | 210.980469 | 214.549492 | 215.6875 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_coredns_cpu_cores | cores | 38 | 0.012311 | 0.013491 | 0.013881 | 0.013887 | `sum(rate(container_cpu_usage_seconds_total{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_coredns_memory_mib | MiB | 40 | 18.890625 | 19.369531 | 19.414062 | 19.414062 | `sum(container_memory_working_set_bytes{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_dispatch_cpu_cores | cores | 34 | 0.015721 | 0.016696 | 0.017084 | 0.017159 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dispatch-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_dispatch_memory_mib | MiB | 40 | 103.003906 | 222.51875 | 222.791133 | 222.902344 | `sum(container_memory_working_set_bytes{pod=~"dispatch-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_dummy_control_cpu_cores | cores | 33 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-control-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_dummy_control_memory_mib | MiB | 40 | 0.234375 | 0.234375 | 0.234375 | 0.234375 | `sum(container_memory_working_set_bytes{pod=~"dummy-control-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_dummy_infra_cpu_cores | cores | 36 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-infra-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_dummy_infra_memory_mib | MiB | 40 | 0.242188 | 0.242188 | 0.242188 | 0.242188 | `sum(container_memory_working_set_bytes{pod=~"dummy-infra-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_dummy_workers_cpu_cores | cores | 34 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_dummy_workers_memory_mib | MiB | 40 | 0.207031 | 0.207031 | 0.207031 | 0.207031 | `sum(container_memory_working_set_bytes{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_grafana_cpu_cores | cores | 36 | 0.009436 | 0.011297 | 0.011463 | 0.011463 | `sum(rate(container_cpu_usage_seconds_total{pod=~"grafana-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_grafana_memory_mib | MiB | 40 | 238.640625 | 239.003906 | 239.007812 | 239.007812 | `sum(container_memory_working_set_bytes{pod=~"grafana-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_kindnet_cpu_cores | cores | 40 | 0.003163 | 0.004001 | 0.004965 | 0.005091 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kindnet-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_kindnet_memory_mib | MiB | 40 | 125.138672 | 127.593359 | 128.820625 | 128.863281 | `sum(container_memory_working_set_bytes{pod=~"kindnet-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_kube_proxy_cpu_cores | cores | 40 | 0.00158 | 0.00195 | 0.003414 | 0.003513 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kube-proxy-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_kube_proxy_memory_mib | MiB | 40 | 119.132812 | 120.592969 | 121.401445 | 121.488281 | `sum(container_memory_working_set_bytes{pod=~"kube-proxy-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_kube_state_metrics_cpu_cores | cores | 36 | 0.000401 | 0.0005 | 0.000562 | 0.000578 | `sum(rate(container_cpu_usage_seconds_total{pod=~"kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_kube_state_metrics_memory_mib | MiB | 40 | 17.152344 | 17.182422 | 17.210938 | 17.210938 | `sum(container_memory_working_set_bytes{pod=~"kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_loki_cpu_cores | cores | 37 | 0.007427 | 0.007993 | 0.008225 | 0.008303 | `sum(rate(container_cpu_usage_seconds_total{pod=~"loki-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_loki_memory_mib | MiB | 40 | 99.957031 | 102.542969 | 103.199219 | 103.199219 | `sum(container_memory_working_set_bytes{pod=~"loki-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_mirror_cpu_cores | cores | 35 | 0.000073 | 0.000085 | 0.000095 | 0.000095 | `sum(rate(container_cpu_usage_seconds_total{pod=~"mirror-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_mirror_memory_mib | MiB | 40 | 0.34375 | 0.34375 | 0.34375 | 0.34375 | `sum(container_memory_working_set_bytes{pod=~"mirror-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_node_reader_cpu_cores | cores | 40 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"node-reader-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_node_reader_memory_mib | MiB | 40 | 12.402344 | 12.571484 | 12.819492 | 12.878906 | `sum(container_memory_working_set_bytes{pod=~"node-reader-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_objectstore_cpu_cores | cores | 39 | 0.097433 | 0.105446 | 0.11302 | 0.113402 | `sum(rate(container_cpu_usage_seconds_total{pod=~"objectstore-[0-9]+",container!=""}[1m]))` |
| load_plain_objectstore_memory_mib | MiB | 40 | 234.707031 | 247.805859 | 255.558789 | 258.765625 | `sum(container_memory_working_set_bytes{pod=~"objectstore-[0-9]+",container!=""})/1048576` |
| load_plain_placement_cpu_cores | cores | 35 | 0.004866 | 0.005331 | 0.005962 | 0.005971 | `sum(rate(container_cpu_usage_seconds_total{pod=~"placement-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_placement_memory_mib | MiB | 40 | 55.904297 | 112.371094 | 112.771055 | 112.921875 | `sum(container_memory_working_set_bytes{pod=~"placement-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_prometheus_cpu_cores | cores | 37 | 0.008154 | 0.010783 | 0.010964 | 0.010964 | `sum(rate(container_cpu_usage_seconds_total{pod=~"prometheus-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_prometheus_memory_mib | MiB | 40 | 287.9375 | 289.199219 | 290.60043 | 291.074219 | `sum(container_memory_working_set_bytes{pod=~"prometheus-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_pyroscope_cpu_cores | cores | 34 | 0.007205 | 0.008112 | 0.008773 | 0.008773 | `sum(rate(container_cpu_usage_seconds_total{pod=~"pyroscope-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_pyroscope_memory_mib | MiB | 40 | 80.140625 | 86.167969 | 86.535156 | 86.535156 | `sum(container_memory_working_set_bytes{pod=~"pyroscope-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_rabbitmq_cpu_cores | cores | 35 | 0.011843 | 0.012438 | 0.012553 | 0.012558 | `sum(rate(container_cpu_usage_seconds_total{pod=~"rabbitmq-[0-9]+",container!=""}[1m]))` |
| load_plain_rabbitmq_memory_mib | MiB | 40 | 149.074219 | 150.019531 | 150.792969 | 150.792969 | `sum(container_memory_working_set_bytes{pod=~"rabbitmq-[0-9]+",container!=""})/1048576` |
| load_plain_role_aggregate_cpu_cores | cores | 39 | 0.109893 | 0.122359 | 0.219904 | 0.219904 | `sum(rate(container_cpu_usage_seconds_total{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_role_aggregate_memory_mib | MiB | 40 | 165.132812 | 269.253125 | 272.464844 | 272.464844 | `sum(container_memory_working_set_bytes{pod=~"aggregate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_role_compile_cpu_cores | cores | 36 | 0.003962 | 0.004369 | 0.004531 | 0.004531 | `sum(rate(container_cpu_usage_seconds_total{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_role_compile_memory_mib | MiB | 40 | 99.011719 | 210.980469 | 214.549492 | 215.6875 | `sum(container_memory_working_set_bytes{pod=~"compile-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_role_control_plane_cpu_cores | cores | 40 | 0.064972 | 0.075612 | 0.077562 | 0.078096 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|placement-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_role_control_plane_memory_mib | MiB | 40 | 574.34375 | 1289.096094 | 1301.272852 | 1303.839844 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|placement-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_role_infra_cpu_cores | cores | 40 | 0.283905 | 0.331678 | 0.361493 | 0.371354 | `sum(rate(container_cpu_usage_seconds_total{pod=~"appdb-[0-9]+\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|objectstore-[0-9]+\|rabbitmq-[0-9]+\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+",container!=""}[1m]))` |
| load_plain_role_infra_memory_mib | MiB | 40 | 1876.355469 | 1908.948828 | 1934.700977 | 1942.082031 | `sum(container_memory_working_set_bytes{pod=~"appdb-[0-9]+\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|objectstore-[0-9]+\|rabbitmq-[0-9]+\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+",container!=""})/1048576` |
| load_plain_role_obs_cpu_cores | cores | 40 | 0.043048 | 0.050959 | 0.054455 | 0.056037 | `sum(rate(container_cpu_usage_seconds_total{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_role_obs_memory_mib | MiB | 40 | 1078.046875 | 1228.790625 | 1236.235195 | 1236.9375 | `sum(container_memory_working_set_bytes{pod=~"collector-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_role_simulate_cpu_cores | cores | 40 | 0.028739 | 0.03911 | 0.070667 | 0.089473 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_role_simulate_memory_mib | MiB | 40 | 263.152344 | 504.259766 | 565.210938 | 565.210938 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_role_system_cpu_cores | cores | 40 | 0.01687 | 0.01859 | 0.020152 | 0.020349 | `sum(rate(container_cpu_usage_seconds_total{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_role_system_memory_mib | MiB | 40 | 275.800781 | 279.340625 | 279.764102 | 279.765625 | `sum(container_memory_working_set_bytes{pod=~"coredns-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_role_workers_other_cpu_cores | cores | 34 | 0 | 0 | 0 | 0 | `sum(rate(container_cpu_usage_seconds_total{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_role_workers_other_memory_mib | MiB | 40 | 0.207031 | 0.207031 | 0.207031 | 0.207031 | `sum(container_memory_working_set_bytes{pod=~"dummy-workers-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_simulate_worker_cpu_cores | cores | 40 | 0.028739 | 0.03911 | 0.070667 | 0.089473 | `sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_simulate_worker_memory_mib | MiB | 40 | 263.152344 | 504.259766 | 565.210938 | 565.210938 | `sum(container_memory_working_set_bytes{pod=~"simulate-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_state_inputs_cpu_cores | cores | 37 | 0.00537 | 0.007637 | 0.007994 | 0.00816 | `sum(rate(container_cpu_usage_seconds_total{pod=~"state-inputs-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_state_inputs_memory_mib | MiB | 40 | 67.097656 | 138.798438 | 141.106289 | 141.808594 | `sum(container_memory_working_set_bytes{pod=~"state-inputs-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_tempo_cpu_cores | cores | 37 | 0.00397 | 0.009055 | 0.019807 | 0.020479 | `sum(rate(container_cpu_usage_seconds_total{pod=~"tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_tempo_memory_mib | MiB | 40 | 220.841797 | 325.890625 | 326.175781 | 326.175781 | `sum(container_memory_working_set_bytes{pod=~"tempo-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_temporal_frontend_cpu_cores | cores | 35 | 0.012234 | 0.013534 | 0.014484 | 0.014726 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-frontend-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_temporal_frontend_memory_mib | MiB | 40 | 62.359375 | 62.839844 | 62.842227 | 62.84375 | `sum(container_memory_working_set_bytes{pod=~"temporal-frontend-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_temporal_history_cpu_cores | cores | 37 | 0.046075 | 0.054137 | 0.055163 | 0.055163 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-history-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_temporal_history_memory_mib | MiB | 40 | 428.53125 | 428.578125 | 428.835938 | 428.835938 | `sum(container_memory_working_set_bytes{pod=~"temporal-history-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_temporal_matching_cpu_cores | cores | 35 | 0.016705 | 0.018563 | 0.019813 | 0.019891 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-matching-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_temporal_matching_memory_mib | MiB | 40 | 96.28125 | 96.316406 | 96.460938 | 96.460938 | `sum(container_memory_working_set_bytes{pod=~"temporal-matching-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_temporal_web_cpu_cores | cores | 35 | 0.000083 | 0.000182 | 0.000197 | 0.000197 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-web-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_temporal_web_memory_mib | MiB | 40 | 11.429688 | 11.476562 | 11.476562 | 11.476562 | `sum(container_memory_working_set_bytes{pod=~"temporal-web-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_temporal_worker_cpu_cores | cores | 37 | 0.006162 | 0.006693 | 0.006924 | 0.006924 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporal-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_temporal_worker_memory_mib | MiB | 40 | 50.121094 | 50.128906 | 50.138438 | 50.144531 | `sum(container_memory_working_set_bytes{pod=~"temporal-worker-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_temporaldb_cpu_cores | cores | 37 | 0.023931 | 0.030035 | 0.045538 | 0.045837 | `sum(rate(container_cpu_usage_seconds_total{pod=~"temporaldb-[0-9]+",container!=""}[1m]))` |
| load_plain_temporaldb_memory_mib | MiB | 40 | 393.445312 | 413.566406 | 445.327266 | 462.234375 | `sum(container_memory_working_set_bytes{pod=~"temporaldb-[0-9]+",container!=""})/1048576` |
| load_plain_total_cpu_cores | cores | 40 | 0.5459 | 0.608129 | 0.678587 | 0.706941 | `sum(rate(container_cpu_usage_seconds_total{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|aggregate-worker-[a-z0-9]+-[a-z0-9]{5}\|appdb-[0-9]+\|collector-[a-z0-9]+-[a-z0-9]{5}\|compile-worker-[a-z0-9]+-[a-z0-9]{5}\|coredns-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|dummy-workers-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}\|objectstore-[0-9]+\|placement-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|rabbitmq-[0-9]+\|simulate-worker-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_total_memory_mib | MiB | 40 | 4326.363281 | 5545.514844 | 5738.806992 | 5741.425781 | `sum(container_memory_working_set_bytes{pod=~"admission-[a-z0-9]+-[a-z0-9]{5}\|aggregate-worker-[a-z0-9]+-[a-z0-9]{5}\|appdb-[0-9]+\|collector-[a-z0-9]+-[a-z0-9]{5}\|compile-worker-[a-z0-9]+-[a-z0-9]{5}\|coredns-[a-z0-9]+-[a-z0-9]{5}\|dispatch-[a-z0-9]+-[a-z0-9]{5}\|dummy-control-[a-z0-9]+-[a-z0-9]{5}\|dummy-infra-[a-z0-9]+-[a-z0-9]{5}\|dummy-workers-[a-z0-9]+-[a-z0-9]{5}\|grafana-[a-z0-9]+-[a-z0-9]{5}\|kindnet-[a-z0-9]{5}\|kube-proxy-[a-z0-9]{5}\|kube-state-metrics-[a-z0-9]+-[a-z0-9]{5}\|loki-[a-z0-9]+-[a-z0-9]{5}\|mirror-[a-z0-9]+-[a-z0-9]{5}\|node-reader-[a-z0-9]{5}\|objectstore-[0-9]+\|placement-[a-z0-9]+-[a-z0-9]{5}\|prometheus-[a-z0-9]+-[a-z0-9]{5}\|pyroscope-[a-z0-9]+-[a-z0-9]{5}\|rabbitmq-[0-9]+\|simulate-worker-[a-z0-9]+-[a-z0-9]{5}\|state-inputs-[a-z0-9]+-[a-z0-9]{5}\|tempo-[a-z0-9]+-[a-z0-9]{5}\|temporal-frontend-[a-z0-9]+-[a-z0-9]{5}\|temporal-history-[a-z0-9]+-[a-z0-9]{5}\|temporal-matching-[a-z0-9]+-[a-z0-9]{5}\|temporal-web-[a-z0-9]+-[a-z0-9]{5}\|temporal-worker-[a-z0-9]+-[a-z0-9]{5}\|temporaldb-[0-9]+\|workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}\|workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_workflow_worker_4b70729e_cpu_cores | cores | 35 | 0.00415 | 0.004662 | 0.00481 | 0.00481 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_workflow_worker_4b70729e_memory_mib | MiB | 40 | 106.976562 | 217.628906 | 221.470898 | 222.773438 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-4b70729e-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_workflow_worker_60faebbb_cpu_cores | cores | 37 | 0.004021 | 0.004437 | 0.004692 | 0.004692 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_workflow_worker_60faebbb_memory_mib | MiB | 40 | 108.019531 | 217.786719 | 220.987578 | 222.300781 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-60faebbb-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| load_plain_workflow_worker_67ab3713_cpu_cores | cores | 36 | 0.022675 | 0.024323 | 0.025682 | 0.025682 | `sum(rate(container_cpu_usage_seconds_total{pod=~"workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""}[1m]))` |
| load_plain_workflow_worker_67ab3713_memory_mib | MiB | 40 | 113.121094 | 338.75 | 343.429688 | 343.429688 | `sum(container_memory_working_set_bytes{pod=~"workflow-worker-67ab3713-[a-z0-9]+-[a-z0-9]{5}",container!=""})/1048576` |
| admission_memory_limit_mib | MiB | 1 | 128 | 128 | 128 | 128 | `cluster: the container's memory limit` |
| admission_cpu_limit_cores | cores | 1 | 0.25 | 0.25 | 0.25 | 0.25 | `cluster: the container's CPU limit` |
| dispatch_memory_limit_mib | MiB | 1 | 256 | 256 | 256 | 256 | `cluster: the container's memory limit` |
| dispatch_cpu_limit_cores | cores | 1 | 2 | 2 | 2 | 2 | `cluster: the container's CPU limit` |
| dummy_control_memory_limit_mib | MiB | 1 | 16 | 16 | 16 | 16 | `cluster: the container's memory limit` |
| dummy_control_cpu_limit_cores | cores | 1 | 0.05 | 0.05 | 0.05 | 0.05 | `cluster: the container's CPU limit` |
| placement_memory_limit_mib | MiB | 1 | 128 | 128 | 128 | 128 | `cluster: the container's memory limit` |
| placement_cpu_limit_cores | cores | 1 | 0.25 | 0.25 | 0.25 | 0.25 | `cluster: the container's CPU limit` |
| workflow_worker_4b70729e_memory_limit_mib | MiB | 1 | 256 | 256 | 256 | 256 | `cluster: the container's memory limit` |
| workflow_worker_4b70729e_cpu_limit_cores | cores | 1 | 0.5 | 0.5 | 0.5 | 0.5 | `cluster: the container's CPU limit` |
| workflow_worker_60faebbb_memory_limit_mib | MiB | 1 | 256 | 256 | 256 | 256 | `cluster: the container's memory limit` |
| workflow_worker_60faebbb_cpu_limit_cores | cores | 1 | 0.5 | 0.5 | 0.5 | 0.5 | `cluster: the container's CPU limit` |
| workflow_worker_67ab3713_memory_limit_mib | MiB | 1 | 256 | 256 | 256 | 256 | `cluster: the container's memory limit` |
| workflow_worker_67ab3713_cpu_limit_cores | cores | 1 | 0.5 | 0.5 | 0.5 | 0.5 | `cluster: the container's CPU limit` |
| appdb_memory_limit_mib | MiB | 1 | 832 | 832 | 832 | 832 | `cluster: the container's memory limit` |
| appdb_cpu_limit_cores | cores | 1 | 2 | 2 | 2 | 2 | `cluster: the container's CPU limit` |
| dummy_infra_memory_limit_mib | MiB | 1 | 16 | 16 | 16 | 16 | `cluster: the container's memory limit` |
| dummy_infra_cpu_limit_cores | cores | 1 | 0.05 | 0.05 | 0.05 | 0.05 | `cluster: the container's CPU limit` |
| mirror_memory_limit_mib | MiB | 1 | 32 | 32 | 32 | 32 | `cluster: the container's memory limit` |
| mirror_cpu_limit_cores | cores | 1 | 0.05 | 0.05 | 0.05 | 0.05 | `cluster: the container's CPU limit` |
| objectstore_memory_limit_mib | MiB | 1 | 384 | 384 | 384 | 384 | `cluster: the container's memory limit` |
| objectstore_cpu_limit_cores | cores | 1 | 0.3 | 0.3 | 0.3 | 0.3 | `cluster: the container's CPU limit` |
| rabbitmq_memory_limit_mib | MiB | 1 | 512 | 512 | 512 | 512 | `cluster: the container's memory limit` |
| rabbitmq_cpu_limit_cores | cores | 1 | 0.5 | 0.5 | 0.5 | 0.5 | `cluster: the container's CPU limit` |
| temporal_frontend_memory_limit_mib | MiB | 1 | 192 | 192 | 192 | 192 | `cluster: the container's memory limit` |
| temporal_frontend_cpu_limit_cores | cores | 1 | 0.2 | 0.2 | 0.2 | 0.2 | `cluster: the container's CPU limit` |
| temporal_history_memory_limit_mib | MiB | 1 | 576 | 576 | 576 | 576 | `cluster: the container's memory limit` |
| temporal_history_cpu_limit_cores | cores | 1 | 0.45 | 0.45 | 0.45 | 0.45 | `cluster: the container's CPU limit` |
| temporal_matching_memory_limit_mib | MiB | 1 | 128 | 128 | 128 | 128 | `cluster: the container's memory limit` |
| temporal_matching_cpu_limit_cores | cores | 1 | 0.2 | 0.2 | 0.2 | 0.2 | `cluster: the container's CPU limit` |
| temporal_web_memory_limit_mib | MiB | 1 | 64 | 64 | 64 | 64 | `cluster: the container's memory limit` |
| temporal_web_cpu_limit_cores | cores | 1 | 0.05 | 0.05 | 0.05 | 0.05 | `cluster: the container's CPU limit` |
| temporal_worker_memory_limit_mib | MiB | 1 | 128 | 128 | 128 | 128 | `cluster: the container's memory limit` |
| temporal_worker_cpu_limit_cores | cores | 1 | 0.15 | 0.15 | 0.15 | 0.15 | `cluster: the container's CPU limit` |
| temporaldb_memory_limit_mib | MiB | 1 | 1024 | 1024 | 1024 | 1024 | `cluster: the container's memory limit` |
| temporaldb_cpu_limit_cores | cores | 1 | 0.45 | 0.45 | 0.45 | 0.45 | `cluster: the container's CPU limit` |
| node_reader_memory_limit_mib | MiB | 1 | 32 | 32 | 32 | 32 | `cluster: the container's memory limit` |
| collector_memory_limit_mib | MiB | 1 | 160 | 160 | 160 | 160 | `cluster: the container's memory limit` |
| collector_cpu_limit_cores | cores | 1 | 0.05 | 0.05 | 0.05 | 0.05 | `cluster: the container's CPU limit` |
| grafana_memory_limit_mib | MiB | 1 | 512 | 512 | 512 | 512 | `cluster: the container's memory limit` |
| grafana_cpu_limit_cores | cores | 1 | 0.1 | 0.1 | 0.1 | 0.1 | `cluster: the container's CPU limit` |
| kube_state_metrics_memory_limit_mib | MiB | 1 | 64 | 64 | 64 | 64 | `cluster: the container's memory limit` |
| kube_state_metrics_cpu_limit_cores | cores | 1 | 0.02 | 0.02 | 0.02 | 0.02 | `cluster: the container's CPU limit` |
| loki_memory_limit_mib | MiB | 1 | 256 | 256 | 256 | 256 | `cluster: the container's memory limit` |
| loki_cpu_limit_cores | cores | 1 | 0.1 | 0.1 | 0.1 | 0.1 | `cluster: the container's CPU limit` |
| prometheus_memory_limit_mib | MiB | 1 | 640 | 640 | 640 | 640 | `cluster: the container's memory limit` |
| prometheus_cpu_limit_cores | cores | 1 | 0.1 | 0.1 | 0.1 | 0.1 | `cluster: the container's CPU limit` |
| pyroscope_memory_limit_mib | MiB | 1 | 256 | 256 | 256 | 256 | `cluster: the container's memory limit` |
| pyroscope_cpu_limit_cores | cores | 1 | 0.1 | 0.1 | 0.1 | 0.1 | `cluster: the container's CPU limit` |
| state_inputs_memory_limit_mib | MiB | 1 | 96 | 96 | 96 | 96 | `cluster: the container's memory limit` |
| state_inputs_cpu_limit_cores | cores | 1 | 0.02 | 0.02 | 0.02 | 0.02 | `cluster: the container's CPU limit` |
| tempo_memory_limit_mib | MiB | 1 | 1024 | 1024 | 1024 | 1024 | `cluster: the container's memory limit` |
| tempo_cpu_limit_cores | cores | 1 | 0.2 | 0.2 | 0.2 | 0.2 | `cluster: the container's CPU limit` |
| aggregate_worker_memory_limit_mib | MiB | 1 | 1024 | 1024 | 1024 | 1024 | `cluster: the container's memory limit` |
| aggregate_worker_cpu_limit_cores | cores | 1 | 0.25 | 0.25 | 0.25 | 0.25 | `cluster: the container's CPU limit` |
| compile_worker_memory_limit_mib | MiB | 1 | 1024 | 1024 | 1024 | 1024 | `cluster: the container's memory limit` |
| compile_worker_cpu_limit_cores | cores | 1 | 0.25 | 0.25 | 0.25 | 0.25 | `cluster: the container's CPU limit` |
| dummy_workers_memory_limit_mib | MiB | 1 | 16 | 16 | 16 | 16 | `cluster: the container's memory limit` |
| dummy_workers_cpu_limit_cores | cores | 1 | 0.05 | 0.05 | 0.05 | 0.05 | `cluster: the container's CPU limit` |
| simulate_worker_memory_limit_mib | MiB | 1 | 640 | 640 | 640 | 640 | `cluster: the container's memory limit` |
| simulate_worker_cpu_limit_cores | cores | 1 | 0.25 | 0.25 | 0.25 | 0.25 | `cluster: the container's CPU limit` |
| coredns_memory_limit_mib | MiB | 1 | 170 | 170 | 170 | 170 | `cluster: the container's memory limit` |
| kindnet_memory_limit_mib | MiB | 1 | 50 | 50 | 50 | 50 | `cluster: the container's memory limit` |
| kindnet_cpu_limit_cores | cores | 1 | 0.1 | 0.1 | 0.1 | 0.1 | `cluster: the container's CPU limit` |
| disk_data_appdb_0_idle_mib | MiB | 1 | 657.804688 | 657.804688 | 657.804688 | 657.804688 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_objectstore_0_idle_mib | MiB | 1 | 436.117188 | 436.117188 | 436.117188 | 436.117188 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_rabbitmq_0_idle_mib | MiB | 1 | 33.328125 | 33.328125 | 33.328125 | 33.328125 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_temporaldb_0_idle_mib | MiB | 1 | 1297.605469 | 1297.605469 | 1297.605469 | 1297.605469 | `node: du of the claim's directory under the local-path provisioner` |
| disk_grafana_data_idle_mib | MiB | 1 | 2.113281 | 2.113281 | 2.113281 | 2.113281 | `node: du of the claim's directory under the local-path provisioner` |
| disk_loki_data_idle_mib | MiB | 1 | 36.113281 | 36.113281 | 36.113281 | 36.113281 | `node: du of the claim's directory under the local-path provisioner` |
| disk_prometheus_data_idle_mib | MiB | 1 | 771.917969 | 771.917969 | 771.917969 | 771.917969 | `node: du of the claim's directory under the local-path provisioner` |
| disk_pyroscope_data_idle_mib | MiB | 1 | 149.152344 | 149.152344 | 149.152344 | 149.152344 | `node: du of the claim's directory under the local-path provisioner` |
| disk_tempo_data_idle_mib | MiB | 1 | 138.175781 | 138.175781 | 138.175781 | 138.175781 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_appdb_0_load_mib | MiB | 1 | 659.0625 | 659.0625 | 659.0625 | 659.0625 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_objectstore_0_load_mib | MiB | 1 | 437.097656 | 437.097656 | 437.097656 | 437.097656 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_rabbitmq_0_load_mib | MiB | 1 | 34.503906 | 34.503906 | 34.503906 | 34.503906 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_temporaldb_0_load_mib | MiB | 1 | 1283.507812 | 1283.507812 | 1283.507812 | 1283.507812 | `node: du of the claim's directory under the local-path provisioner` |
| disk_grafana_data_load_mib | MiB | 1 | 2.136719 | 2.136719 | 2.136719 | 2.136719 | `node: du of the claim's directory under the local-path provisioner` |
| disk_loki_data_load_mib | MiB | 1 | 35.773438 | 35.773438 | 35.773438 | 35.773438 | `node: du of the claim's directory under the local-path provisioner` |
| disk_prometheus_data_load_mib | MiB | 1 | 782.105469 | 782.105469 | 782.105469 | 782.105469 | `node: du of the claim's directory under the local-path provisioner` |
| disk_pyroscope_data_load_mib | MiB | 1 | 143.972656 | 143.972656 | 143.972656 | 143.972656 | `node: du of the claim's directory under the local-path provisioner` |
| disk_tempo_data_load_mib | MiB | 1 | 142.503906 | 142.503906 | 142.503906 | 142.503906 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_appdb_0_load_plain_mib | MiB | 1 | 660.375 | 660.375 | 660.375 | 660.375 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_objectstore_0_load_plain_mib | MiB | 1 | 438.070312 | 438.070312 | 438.070312 | 438.070312 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_rabbitmq_0_load_plain_mib | MiB | 1 | 35.890625 | 35.890625 | 35.890625 | 35.890625 | `node: du of the claim's directory under the local-path provisioner` |
| disk_data_temporaldb_0_load_plain_mib | MiB | 1 | 1221.21875 | 1221.21875 | 1221.21875 | 1221.21875 | `node: du of the claim's directory under the local-path provisioner` |
| disk_grafana_data_load_plain_mib | MiB | 1 | 2.132812 | 2.132812 | 2.132812 | 2.132812 | `node: du of the claim's directory under the local-path provisioner` |
| disk_loki_data_load_plain_mib | MiB | 1 | 35.5 | 35.5 | 35.5 | 35.5 | `node: du of the claim's directory under the local-path provisioner` |
| disk_prometheus_data_load_plain_mib | MiB | 1 | 794.351562 | 794.351562 | 794.351562 | 794.351562 | `node: du of the claim's directory under the local-path provisioner` |
| disk_pyroscope_data_load_plain_mib | MiB | 1 | 142.761719 | 142.761719 | 142.761719 | 142.761719 | `node: du of the claim's directory under the local-path provisioner` |
| disk_tempo_data_load_plain_mib | MiB | 1 | 153.296875 | 153.296875 | 153.296875 | 153.296875 | `node: du of the claim's directory under the local-path provisioner` |
| profiling_admission_cpu_cores_delta | cores | 1 | 0.006315 | 0.006315 | 0.006315 | 0.006315 | `median with the agent on minus median with it off, same load and seed` |
| profiling_admission_memory_mib_delta | MiB | 1 | 3.777344 | 3.777344 | 3.777344 | 3.777344 | `median with the agent on minus median with it off, same load and seed` |
| profiling_dispatch_cpu_cores_delta | cores | 1 | 0.00761 | 0.00761 | 0.00761 | 0.00761 | `median with the agent on minus median with it off, same load and seed` |
| profiling_dispatch_memory_mib_delta | MiB | 1 | 15.699219 | 15.699219 | 15.699219 | 15.699219 | `median with the agent on minus median with it off, same load and seed` |
| profiling_placement_cpu_cores_delta | cores | 1 | 0.006509 | 0.006509 | 0.006509 | 0.006509 | `median with the agent on minus median with it off, same load and seed` |
| profiling_placement_memory_mib_delta | MiB | 1 | 0.634766 | 0.634766 | 0.634766 | 0.634766 | `median with the agent on minus median with it off, same load and seed` |
| profiling_workflow_worker_4b70729e_cpu_cores_delta | cores | 1 | 0.006571 | 0.006571 | 0.006571 | 0.006571 | `median with the agent on minus median with it off, same load and seed` |
| profiling_workflow_worker_4b70729e_memory_mib_delta | MiB | 1 | -2.328125 | -2.328125 | -2.328125 | -2.328125 | `median with the agent on minus median with it off, same load and seed` |
| profiling_workflow_worker_60faebbb_cpu_cores_delta | cores | 1 | 0.006655 | 0.006655 | 0.006655 | 0.006655 | `median with the agent on minus median with it off, same load and seed` |
| profiling_workflow_worker_60faebbb_memory_mib_delta | MiB | 1 | -3.074219 | -3.074219 | -3.074219 | -3.074219 | `median with the agent on minus median with it off, same load and seed` |
| profiling_workflow_worker_67ab3713_cpu_cores_delta | cores | 1 | 0.011254 | 0.011254 | 0.011254 | 0.011254 | `median with the agent on minus median with it off, same load and seed` |
| profiling_workflow_worker_67ab3713_memory_mib_delta | MiB | 1 | 109.914062 | 109.914062 | 109.914062 | 109.914062 | `median with the agent on minus median with it off, same load and seed` |
| profiling_state_inputs_cpu_cores_delta | cores | 1 | 0.005016 | 0.005016 | 0.005016 | 0.005016 | `median with the agent on minus median with it off, same load and seed` |
| profiling_state_inputs_memory_mib_delta | MiB | 1 | 1.707031 | 1.707031 | 1.707031 | 1.707031 | `median with the agent on minus median with it off, same load and seed` |
| profiling_aggregate_worker_cpu_cores_delta | cores | 1 | 0.00863 | 0.00863 | 0.00863 | 0.00863 | `median with the agent on minus median with it off, same load and seed` |
| profiling_aggregate_worker_memory_mib_delta | MiB | 1 | 4.738281 | 4.738281 | 4.738281 | 4.738281 | `median with the agent on minus median with it off, same load and seed` |
| profiling_compile_worker_cpu_cores_delta | cores | 1 | 0.006432 | 0.006432 | 0.006432 | 0.006432 | `median with the agent on minus median with it off, same load and seed` |
| profiling_compile_worker_memory_mib_delta | MiB | 1 | 17.628906 | 17.628906 | 17.628906 | 17.628906 | `median with the agent on minus median with it off, same load and seed` |
| profiling_simulate_worker_cpu_cores_delta | cores | 1 | 0.015534 | 0.015534 | 0.015534 | 0.015534 | `median with the agent on minus median with it off, same load and seed` |
| profiling_simulate_worker_memory_mib_delta | MiB | 1 | -22.75 | -22.75 | -22.75 | -22.75 | `median with the agent on minus median with it off, same load and seed` |
| candidate_admission_memory_share | ratio | 1 | 1.404602 | 1.404602 | 1.404602 | 1.404602 | `peak over limit of memory, at or above 0.8` |
| candidate_dispatch_memory_share | ratio | 1 | 0.870712 | 0.870712 | 0.870712 | 0.870712 | `peak over limit of memory, at or above 0.8` |
| candidate_placement_memory_share | ratio | 1 | 0.882202 | 0.882202 | 0.882202 | 0.882202 | `peak over limit of memory, at or above 0.8` |
| candidate_workflow_worker_4b70729e_memory_share | ratio | 1 | 0.870209 | 0.870209 | 0.870209 | 0.870209 | `peak over limit of memory, at or above 0.8` |
| candidate_workflow_worker_60faebbb_memory_share | ratio | 1 | 0.868362 | 0.868362 | 0.868362 | 0.868362 | `peak over limit of memory, at or above 0.8` |
| candidate_workflow_worker_67ab3713_memory_share | ratio | 1 | 1.341522 | 1.341522 | 1.341522 | 1.341522 | `peak over limit of memory, at or above 0.8` |
| candidate_state_inputs_memory_share | ratio | 1 | 1.477173 | 1.477173 | 1.477173 | 1.477173 | `peak over limit of memory, at or above 0.8` |
| candidate_aggregate_worker_cpu_share | ratio | 1 | 0.995891 | 0.995891 | 0.995891 | 0.995891 | `peak over limit of cpu, at or above 0.8` |
| candidate_simulate_worker_memory_share | ratio | 1 | 0.883142 | 0.883142 | 0.883142 | 0.883142 | `peak over limit of memory, at or above 0.8` |
| candidate_kindnet_memory_share | ratio | 1 | 2.577266 | 2.577266 | 2.577266 | 2.577266 | `peak over limit of memory, at or above 0.8` |
| envelope_cpu_cores | cores | 1 | 6 | 6 | 6 | 6 | `preset: node CPU limits with the observability stack` |
| envelope_memory_mib | MiB | 1 | 18944 | 18944 | 18944 | 18944 | `preset: node memory limits with the observability stack` |

## Repeats

1 run(s), median run 1, spread 0%.

## Comparison

No previous baseline of this preset and host class.

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
