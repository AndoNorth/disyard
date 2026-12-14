# footprint on soak, 2026-12-14

Run `2026-12-14-soak-footprint-4e99fa60` at `4e99fa60` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). 1 repeats, median run 1, spread 0.0%; flags: cpu_throttled, shared_daemon, single_run.

Slots: {'compile': 1, 'simulate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}.

## Where CPU and memory go

Idle is 300 s with no load; the load is 61 level 0 jobs at 0.101 jobs/s, half of the capacity of the latency report, on one simulate slot. Values are the median of the samples, peak in brackets.

| role | allotted CPU | idle CPU | load CPU | allotted memory MiB | idle MiB | load MiB |
| --- | --- | --- | --- | --- | --- | --- |
| aggregate | 0.5 | 0.0109 (0.0119) | 0.119 (0.249) | 1536 | 150 (153) | 170 (231) |
| compile | 0.5 | 0.011 (0.0118) | 0.0104 (0.012) | 1536 | 124 (126) | 117 (124) |
| control-plane | 1 | 0.0923 (0.119) | 0.109 (0.124) | 1536 | 705 (705) | 699 (702) |
| infra | 2 | 0.163 (0.225) | 0.227 (0.305) | 8192 | 2.27e+03 (2.34e+03) | 2.08e+03 (2.27e+03) |
| obs | 1 | 0.0471 (0.0604) | 0.0486 (0.072) | 4096 | 1.01e+03 (1.14e+03) | 1.07e+03 (1.14e+03) |
| simulate | 1.0 | 0.0216 (0.0225) | 0.0443 (0.0841) | 2048 | 259 (265) | 240 (260) |
| system | n/a | 0.0139 (0.0223) | 0.0157 (0.0196) | n/a | 272 (273) | 264 (270) |
| workers-other | n/a | 0 (0) | 0 (0) | n/a | 0.207 (0.207) | 0.207 (0.207) |
| whole cluster | 6 | 0.353 (0.425) | 0.562 (0.769) | 18944 | 4.79e+03 (5e+03) | 4.64e+03 (4.92e+03) |

## Components

| component | role | request CPU | limit CPU | request MiB | limit MiB | idle CPU | load CPU | idle MiB | load MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| admission | control-plane | 0.05 | 0.25 | 128.0 | 128.0 | 0.029 (0.0299) | 0.0283 (0.0315) | 92 (92.3) | 91.3 (92) |
| dispatch | control-plane | 0.1 | 2.0 | 256.0 | 256.0 | 0.0208 (0.0218) | 0.0233 (0.0287) | 120 (120) | 119 (120) |
| dummy-control | control-plane | 0.01 | 0.05 | 8.0 | 16.0 | 0 (0) | 0 (0) | 0.234 (0.234) | 0.234 (0.234) |
| placement | control-plane | 0.05 | 0.25 | 128.0 | 128.0 | 0.0111 (0.0115) | 0.0114 (0.0124) | 56.5 (56.6) | 56.5 (57.3) |
| workflow-worker-4b70729e | control-plane | 0.15 | 0.5 | 256.0 | 256.0 | 0.0112 (0.0116) | 0.0107 (0.0122) | 104 (104) | 105 (105) |
| workflow-worker-60faebbb | control-plane | 0.15 | 0.5 | 256.0 | 256.0 | 0.0113 (0.0372) | 0.0107 (0.0121) | 105 (105) | 105 (105) |
| workflow-worker-67ab3713 | control-plane | 0.15 | 0.5 | 256.0 | 256.0 | 0.0144 (0.0152) | 0.0339 (0.037) | 227 (227) | 223 (224) |
| appdb | infra | 0.15 | 2.0 | 832.0 | 832.0 | 0.0468 (0.101) | 0.0922 (0.139) | 537 (555) | 489 (540) |
| dummy-infra | infra | 0.01 | 0.05 | 8.0 | 16.0 | 0 (0) | 0 (0) | 0.242 (0.242) | 0.242 (0.242) |
| mirror | infra | 0.01 | 0.05 | 8.0 | 32.0 | 7.81e-05 (8.67e-05) | 6.91e-05 (9.48e-05) | 0.344 (0.348) | 0.344 (0.344) |
| objectstore | infra | 0.07 | 0.3 | 384.0 | 384.0 | 0.00968 (0.0231) | 0.0512 (0.0612) | 288 (292) | 262 (286) |
| rabbitmq | infra | 0.1 | 0.5 | 512.0 | 512.0 | 0.0116 (0.0124) | 0.0114 (0.0126) | 152 (153) | 151 (153) |
| temporal-frontend | infra | 0.1 | 0.2 | 192.0 | 192.0 | 0.0088 (0.00983) | 0.0115 (0.016) | 62.4 (62.4) | 62.4 (63) |
| temporal-history | infra | 0.25 | 0.45 | 576.0 | 576.0 | 0.0423 (0.0503) | 0.0425 (0.054) | 445 (453) | 439 (439) |
| temporal-matching | infra | 0.1 | 0.2 | 128.0 | 128.0 | 0.0146 (0.016) | 0.0163 (0.0197) | 97.7 (99) | 97.4 (97.5) |
| temporal-web | infra | 0.05 | 0.05 | 64.0 | 64.0 | 8.48e-05 (0.000174) | 8.05e-05 (0.000223) | 11.5 (12.4) | 11.2 (11.3) |
| temporal-worker | infra | 0.05 | 0.15 | 128.0 | 128.0 | 0.00633 (0.0071) | 0.00568 (0.00715) | 50.2 (50.2) | 50.1 (50.2) |
| temporaldb | infra | 0.15 | 0.45 | 1024.0 | 1024.0 | 0.024 (0.0335) | 0.0222 (0.0325) | 634 (665) | 524 (635) |
| node-reader | system | 0.001 | n/a | 4.0 | 32.0 | 0 (0.00639) | 0 (0) | 17.2 (17.9) | 14.9 (17.2) |
| collector | obs | 0.05 | 0.05 | 160.0 | 160.0 | 0.00276 (0.00338) | 0.00438 (0.0049) | 52 (72.9) | 55.2 (56) |
| grafana | obs | 0.1 | 0.1 | 512.0 | 512.0 | 0.00928 (0.0111) | 0.00922 (0.0159) | 239 (239) | 239 (239) |
| kube-state-metrics | obs | 0.02 | 0.02 | 64.0 | 64.0 | 0.000439 (0.000555) | 0.000421 (0.000589) | 16.4 (16.5) | 16.9 (17.1) |
| loki | obs | 0.1 | 0.1 | 256.0 | 256.0 | 0.00664 (0.00751) | 0.00707 (0.00816) | 111 (113) | 107 (115) |
| prometheus | obs | 0.1 | 0.1 | 640.0 | 640.0 | 0.00807 (0.0111) | 0.00823 (0.0121) | 291 (292) | 289 (291) |
| pyroscope | obs | 0.1 | 0.1 | 256.0 | 256.0 | 0.00887 (0.0117) | 0.0101 (0.0129) | 92 (119) | 94.8 (110) |
| state-inputs | obs | 0.02 | 0.02 | 96.0 | 96.0 | 0.0111 (0.0136) | 0.0104 (0.0138) | 69.7 (72.5) | 68.8 (71.9) |
| tempo | obs | 0.2 | 0.2 | 1024.0 | 1024.0 | 0.00286 (0.0181) | 0.00415 (0.0193) | 120 (237) | 174 (253) |
| aggregate-worker | aggregate | 0.25 | 0.25 | 1024.0 | 1024.0 | 0.0109 (0.0119) | 0.119 (0.249) | 150 (153) | 170 (231) |
| compile-worker | compile | 0.25 | 0.25 | 1024.0 | 1024.0 | 0.011 (0.0118) | 0.0104 (0.012) | 124 (126) | 117 (124) |
| dummy-workers | workers-other | 0.01 | 0.05 | 8.0 | 16.0 | 0 (0) | 0 (0) | 0.207 (0.207) | 0.207 (0.207) |
| simulate-worker | simulate | 0.25 | 0.25 | 640.0 | 640.0 | 0.0216 (0.0225) | 0.0443 (0.0841) | 259 (265) | 240 (260) |
| coredns | system | 0.1 | n/a | 70.0 | 170.0 | 0.00935 (0.011) | 0.0117 (0.0143) | 18.7 (19.1) | 18.5 (19.1) |
| kindnet | system | 0.1 | 0.1 | 50.0 | 50.0 | 0.0029 (0.00407) | 0.00323 (0.00516) | 121 (123) | 119 (121) |
| kube-proxy | system | n/a | n/a | n/a | n/a | 0.00169 (0.0022) | 0.00155 (0.00259) | 114 (115) | 112 (118) |

## Disk of each store

| claim | idle MiB | after the load MiB |
| --- | --- | --- |
| dsy-infra/data-appdb-0 | 657.8 | 659.1 |
| dsy-infra/data-objectstore-0 | 436.1 | 437.1 |
| dsy-infra/data-rabbitmq-0 | 33.3 | 34.5 |
| dsy-infra/data-temporaldb-0 | 1297.6 | 1283.5 |
| dsy-obs/grafana-data | 2.1 | 2.1 |
| dsy-obs/loki-data | 36.1 | 35.8 |
| dsy-obs/prometheus-data | 771.9 | 782.1 |
| dsy-obs/pyroscope-data | 149.2 | 144.0 |
| dsy-obs/tempo-data | 138.2 | 142.5 |

## Profiling cost

The run has the `shared_daemon` flag, so containers outside the cluster shared the host and the difference below is not a measurement of the agent alone.

| component | CPU delta (cores) | memory delta (MiB) |
| --- | --- | --- |
| admission | +0.0063 | +3.8 |
| dispatch | +0.0076 | +15.7 |
| placement | +0.0065 | +0.6 |
| workflow-worker-4b70729e | +0.0066 | -2.3 |
| workflow-worker-60faebbb | +0.0067 | -3.1 |
| workflow-worker-67ab3713 | +0.0113 | +109.9 |
| state-inputs | +0.0050 | +1.7 |
| aggregate-worker | +0.0086 | +4.7 |
| compile-worker | +0.0064 | +17.6 |
| simulate-worker | +0.0155 | -22.8 |

## Candidates for a value PR of #2

- admission: memory peak 180 MiB is 140% of its limit 128
- dispatch: memory peak 223 MiB is 87% of its limit 256
- placement: memory peak 113 MiB is 88% of its limit 128
- workflow-worker-4b70729e: memory peak 223 MiB is 87% of its limit 256
- workflow-worker-60faebbb: memory peak 222 MiB is 87% of its limit 256
- workflow-worker-67ab3713: memory peak 343 MiB is 134% of its limit 256
- state-inputs: memory peak 142 MiB is 148% of its limit 96
- aggregate-worker: cpu peak 0.249 cores is 100% of its limit 0.25
- simulate-worker: memory peak 565 MiB is 88% of its limit 640
- kindnet: memory peak 129 MiB is 258% of its limit 50

None is filed here.

## Measurements

| name | n | p50 | p99 | max | unit |
| --- | --- | --- | --- | --- | --- |
| idle_admission_cpu_cores | 16 | 0.02895 | 0.02984 | 0.02988 | cores |
| idle_admission_memory_mib | 20 | 92.03 | 92.26 | 92.27 | MiB |
| idle_aggregate_worker_cpu_cores | 17 | 0.01091 | 0.0118 | 0.01188 | cores |
| idle_aggregate_worker_memory_mib | 20 | 149.8 | 153 | 153 | MiB |
| idle_appdb_cpu_cores | 18 | 0.04676 | 0.1002 | 0.1013 | cores |
| idle_appdb_memory_mib | 20 | 537.2 | 555.4 | 555.4 | MiB |
| idle_collector_cpu_cores | 18 | 0.002757 | 0.003379 | 0.003379 | cores |
| idle_collector_memory_mib | 20 | 52.05 | 72.93 | 72.93 | MiB |
| idle_compile_worker_cpu_cores | 16 | 0.01095 | 0.0118 | 0.0118 | cores |
| idle_compile_worker_memory_mib | 20 | 124.3 | 126.5 | 126.5 | MiB |
| idle_coredns_cpu_cores | 18 | 0.00935 | 0.01086 | 0.01097 | cores |
| idle_coredns_memory_mib | 20 | 18.72 | 19.08 | 19.08 | MiB |
| idle_dispatch_cpu_cores | 19 | 0.02077 | 0.02183 | 0.02183 | cores |
| idle_dispatch_memory_mib | 20 | 119.8 | 120 | 120 | MiB |
| idle_dummy_control_cpu_cores | 18 | 0 | 0 | 0 | cores |
| idle_dummy_control_memory_mib | 20 | 0.2344 | 0.2344 | 0.2344 | MiB |
| idle_dummy_infra_cpu_cores | 17 | 0 | 0 | 0 | cores |
| idle_dummy_infra_memory_mib | 20 | 0.2422 | 0.2422 | 0.2422 | MiB |
| idle_dummy_workers_cpu_cores | 19 | 0 | 0 | 0 | cores |
| idle_dummy_workers_memory_mib | 20 | 0.207 | 0.207 | 0.207 | MiB |
| idle_grafana_cpu_cores | 18 | 0.009277 | 0.01106 | 0.0111 | cores |
| idle_grafana_memory_mib | 20 | 239.1 | 239.2 | 239.2 | MiB |
| idle_kindnet_cpu_cores | 20 | 0.0029 | 0.004048 | 0.004066 | cores |
| idle_kindnet_memory_mib | 20 | 121.2 | 122.5 | 122.5 | MiB |
| idle_kube_proxy_cpu_cores | 20 | 0.001691 | 0.002165 | 0.002195 | cores |
| idle_kube_proxy_memory_mib | 20 | 114.4 | 114.7 | 114.7 | MiB |
| idle_kube_state_metrics_cpu_cores | 19 | 0.0004391 | 0.0005518 | 0.0005554 | cores |
| idle_kube_state_metrics_memory_mib | 20 | 16.41 | 16.54 | 16.54 | MiB |
| idle_loki_cpu_cores | 18 | 0.006643 | 0.007425 | 0.007508 | cores |
| idle_loki_memory_mib | 20 | 111 | 113 | 113 | MiB |
| idle_mirror_cpu_cores | 20 | 7.806e-05 | 8.668e-05 | 8.668e-05 | cores |
| idle_mirror_memory_mib | 20 | 0.3438 | 0.3477 | 0.3477 | MiB |
| idle_node_reader_cpu_cores | 20 | 0 | 0.006134 | 0.006386 | cores |
| idle_node_reader_memory_mib | 20 | 17.25 | 17.86 | 17.86 | MiB |
| idle_objectstore_cpu_cores | 20 | 0.009678 | 0.02097 | 0.02306 | cores |
| idle_objectstore_memory_mib | 20 | 288.3 | 291.8 | 291.8 | MiB |
| idle_placement_cpu_cores | 18 | 0.01105 | 0.01146 | 0.01148 | cores |
| idle_placement_memory_mib | 20 | 56.54 | 56.57 | 56.57 | MiB |
| idle_prometheus_cpu_cores | 19 | 0.00807 | 0.01107 | 0.01107 | cores |
| idle_prometheus_memory_mib | 20 | 291.2 | 291.9 | 291.9 | MiB |
| idle_pyroscope_cpu_cores | 19 | 0.008873 | 0.01171 | 0.01171 | cores |
| idle_pyroscope_memory_mib | 20 | 91.98 | 118.6 | 118.6 | MiB |
| idle_rabbitmq_cpu_cores | 17 | 0.01161 | 0.01228 | 0.01237 | cores |
| idle_rabbitmq_memory_mib | 20 | 152.4 | 153 | 153.1 | MiB |
| idle_role_aggregate_cpu_cores | 17 | 0.01091 | 0.0118 | 0.01188 | cores |
| idle_role_aggregate_memory_mib | 20 | 149.8 | 153 | 153 | MiB |
| idle_role_compile_cpu_cores | 16 | 0.01095 | 0.0118 | 0.0118 | cores |
| idle_role_compile_memory_mib | 20 | 124.3 | 126.5 | 126.5 | MiB |
| idle_role_control_plane_cpu_cores | 20 | 0.09234 | 0.1156 | 0.1186 | cores |
| idle_role_control_plane_memory_mib | 20 | 705 | 705.2 | 705.2 | MiB |
| idle_role_infra_cpu_cores | 20 | 0.1634 | 0.2228 | 0.2252 | cores |
| idle_role_infra_memory_mib | 20 | 2273 | 2339 | 2339 | MiB |
| idle_role_obs_cpu_cores | 20 | 0.0471 | 0.05969 | 0.06038 | cores |
| idle_role_obs_memory_mib | 20 | 1011 | 1143 | 1144 | MiB |
| idle_role_simulate_cpu_cores | 20 | 0.02159 | 0.02253 | 0.02253 | cores |
| idle_role_simulate_memory_mib | 20 | 259.1 | 264.8 | 264.8 | MiB |
| idle_role_system_cpu_cores | 20 | 0.01393 | 0.02181 | 0.02229 | cores |
| idle_role_system_memory_mib | 20 | 272.1 | 272.9 | 273 | MiB |
| idle_role_workers_other_cpu_cores | 19 | 0 | 0 | 0 | cores |
| idle_role_workers_other_memory_mib | 20 | 0.207 | 0.207 | 0.207 | MiB |
| idle_simulate_worker_cpu_cores | 20 | 0.02159 | 0.02253 | 0.02253 | cores |
| idle_simulate_worker_memory_mib | 20 | 259.1 | 264.8 | 264.8 | MiB |
| idle_state_inputs_cpu_cores | 18 | 0.01113 | 0.01362 | 0.01362 | cores |
| idle_state_inputs_memory_mib | 20 | 69.67 | 72.48 | 72.48 | MiB |
| idle_tempo_cpu_cores | 18 | 0.002865 | 0.0158 | 0.01813 | cores |
| idle_tempo_memory_mib | 20 | 120.2 | 237.3 | 237.4 | MiB |
| idle_temporal_frontend_cpu_cores | 20 | 0.0088 | 0.009828 | 0.009828 | cores |
| idle_temporal_frontend_memory_mib | 20 | 62.39 | 62.39 | 62.39 | MiB |
| idle_temporal_history_cpu_cores | 19 | 0.04227 | 0.05035 | 0.05035 | cores |
| idle_temporal_history_memory_mib | 20 | 445.4 | 453.1 | 453.1 | MiB |
| idle_temporal_matching_cpu_cores | 20 | 0.01463 | 0.01603 | 0.01603 | cores |
| idle_temporal_matching_memory_mib | 20 | 97.68 | 98.97 | 98.97 | MiB |
| idle_temporal_web_cpu_cores | 19 | 8.479e-05 | 0.0001736 | 0.0001736 | cores |
| idle_temporal_web_memory_mib | 20 | 11.46 | 12.38 | 12.38 | MiB |
| idle_temporal_worker_cpu_cores | 17 | 0.006333 | 0.007099 | 0.007099 | cores |
| idle_temporal_worker_memory_mib | 20 | 50.16 | 50.17 | 50.17 | MiB |
| idle_temporaldb_cpu_cores | 19 | 0.024 | 0.03349 | 0.03349 | cores |
| idle_temporaldb_memory_mib | 20 | 633.9 | 664.7 | 664.7 | MiB |
| idle_total_cpu_cores | 20 | 0.3531 | 0.4218 | 0.4252 | cores |
| idle_total_memory_mib | 20 | 4790 | 5002 | 5002 | MiB |
| idle_workflow_worker_4b70729e_cpu_cores | 17 | 0.01121 | 0.01159 | 0.01159 | cores |
| idle_workflow_worker_4b70729e_memory_mib | 20 | 104.4 | 104.4 | 104.4 | MiB |
| idle_workflow_worker_60faebbb_cpu_cores | 20 | 0.01135 | 0.03519 | 0.03721 | cores |
| idle_workflow_worker_60faebbb_memory_mib | 20 | 104.9 | 105.1 | 105.1 | MiB |
| idle_workflow_worker_67ab3713_cpu_cores | 18 | 0.01439 | 0.01519 | 0.01523 | cores |
| idle_workflow_worker_67ab3713_memory_mib | 20 | 227 | 227.1 | 227.1 | MiB |
| load_admission_cpu_cores | 35 | 0.02833 | 0.03152 | 0.03152 | cores |
| load_admission_memory_mib | 41 | 91.3 | 92.05 | 92.05 | MiB |
| load_aggregate_worker_cpu_cores | 40 | 0.1185 | 0.249 | 0.249 | cores |
| load_aggregate_worker_memory_mib | 41 | 169.9 | 230.8 | 230.8 | MiB |
| load_appdb_cpu_cores | 37 | 0.09223 | 0.1393 | 0.1393 | cores |
| load_appdb_memory_mib | 41 | 488.5 | 539.9 | 540.1 | MiB |
| load_collector_cpu_cores | 34 | 0.004383 | 0.004896 | 0.004898 | cores |
| load_collector_memory_mib | 41 | 55.16 | 56 | 56 | MiB |
| load_compile_worker_cpu_cores | 36 | 0.01039 | 0.01199 | 0.01199 | cores |
| load_compile_worker_memory_mib | 41 | 116.6 | 124.3 | 124.3 | MiB |
| load_coredns_cpu_cores | 34 | 0.01172 | 0.01431 | 0.01431 | cores |
| load_coredns_memory_mib | 41 | 18.54 | 19.07 | 19.07 | MiB |
| load_dispatch_cpu_cores | 36 | 0.02333 | 0.02747 | 0.02866 | cores |
| load_dispatch_memory_mib | 41 | 118.7 | 120.5 | 120.5 | MiB |
| load_dummy_control_cpu_cores | 35 | 0 | 0 | 0 | cores |
| load_dummy_control_memory_mib | 41 | 0.2344 | 0.2344 | 0.2344 | MiB |
| load_dummy_infra_cpu_cores | 36 | 0 | 0 | 0 | cores |
| load_dummy_infra_memory_mib | 41 | 0.2422 | 0.2422 | 0.2422 | MiB |
| load_dummy_workers_cpu_cores | 36 | 0 | 0 | 0 | cores |
| load_dummy_workers_memory_mib | 41 | 0.207 | 0.207 | 0.207 | MiB |
| load_grafana_cpu_cores | 36 | 0.009223 | 0.01491 | 0.01586 | cores |
| load_grafana_memory_mib | 41 | 238.8 | 239.5 | 239.5 | MiB |
| load_kindnet_cpu_cores | 41 | 0.003234 | 0.004797 | 0.005163 | cores |
| load_kindnet_memory_mib | 41 | 118.5 | 121.2 | 121.4 | MiB |
| load_kube_proxy_cpu_cores | 41 | 0.001548 | 0.002587 | 0.002591 | cores |
| load_kube_proxy_memory_mib | 41 | 112.1 | 117.8 | 117.8 | MiB |
| load_kube_state_metrics_cpu_cores | 36 | 0.0004212 | 0.0005887 | 0.0005887 | cores |
| load_kube_state_metrics_memory_mib | 41 | 16.91 | 17.08 | 17.08 | MiB |
| load_loki_cpu_cores | 38 | 0.007065 | 0.008164 | 0.008164 | cores |
| load_loki_memory_mib | 41 | 107.1 | 115 | 115 | MiB |
| load_mirror_cpu_cores | 38 | 6.914e-05 | 9.433e-05 | 9.476e-05 | cores |
| load_mirror_memory_mib | 41 | 0.3438 | 0.3438 | 0.3438 | MiB |
| load_node_reader_cpu_cores | 41 | 0 | 0 | 0 | cores |
| load_node_reader_memory_mib | 41 | 14.91 | 17.23 | 17.25 | MiB |
| load_objectstore_cpu_cores | 41 | 0.05117 | 0.05988 | 0.06123 | cores |
| load_objectstore_memory_mib | 41 | 261.9 | 285.4 | 285.5 | MiB |
| load_placement_cpu_cores | 36 | 0.01138 | 0.01237 | 0.0124 | cores |
| load_placement_memory_mib | 41 | 56.54 | 57.32 | 57.32 | MiB |
| load_prometheus_cpu_cores | 35 | 0.008227 | 0.01184 | 0.01209 | cores |
| load_prometheus_memory_mib | 41 | 288.5 | 291.3 | 291.3 | MiB |
| load_pyroscope_cpu_cores | 36 | 0.01009 | 0.01274 | 0.01288 | cores |
| load_pyroscope_memory_mib | 41 | 94.77 | 110.1 | 110.1 | MiB |
| load_rabbitmq_cpu_cores | 37 | 0.01142 | 0.01251 | 0.01257 | cores |
| load_rabbitmq_memory_mib | 41 | 150.6 | 152.9 | 152.9 | MiB |
| load_role_aggregate_cpu_cores | 40 | 0.1185 | 0.249 | 0.249 | cores |
| load_role_aggregate_memory_mib | 41 | 169.9 | 230.8 | 230.8 | MiB |
| load_role_compile_cpu_cores | 36 | 0.01039 | 0.01199 | 0.01199 | cores |
| load_role_compile_memory_mib | 41 | 116.6 | 124.3 | 124.3 | MiB |
| load_role_control_plane_cpu_cores | 41 | 0.1089 | 0.1236 | 0.1239 | cores |
| load_role_control_plane_memory_mib | 41 | 699.2 | 702.4 | 702.4 | MiB |
| load_role_infra_cpu_cores | 41 | 0.2269 | 0.3041 | 0.3049 | cores |
| load_role_infra_memory_mib | 41 | 2077 | 2256 | 2266 | MiB |
| load_role_obs_cpu_cores | 40 | 0.04861 | 0.06841 | 0.07202 | cores |
| load_role_obs_memory_mib | 41 | 1068 | 1140 | 1142 | MiB |
| load_role_simulate_cpu_cores | 41 | 0.04427 | 0.07352 | 0.08413 | cores |
| load_role_simulate_memory_mib | 41 | 240.4 | 259.9 | 260.1 | MiB |
| load_role_system_cpu_cores | 41 | 0.01569 | 0.01961 | 0.01963 | cores |
| load_role_system_memory_mib | 41 | 264.2 | 270.1 | 270.2 | MiB |
| load_role_workers_other_cpu_cores | 36 | 0 | 0 | 0 | cores |
| load_role_workers_other_memory_mib | 41 | 0.207 | 0.207 | 0.207 | MiB |
| load_simulate_worker_cpu_cores | 41 | 0.04427 | 0.07352 | 0.08413 | cores |
| load_simulate_worker_memory_mib | 41 | 240.4 | 259.9 | 260.1 | MiB |
| load_state_inputs_cpu_cores | 39 | 0.01039 | 0.01383 | 0.01383 | cores |
| load_state_inputs_memory_mib | 41 | 68.8 | 71.86 | 71.86 | MiB |
| load_tempo_cpu_cores | 36 | 0.004146 | 0.01701 | 0.01933 | cores |
| load_tempo_memory_mib | 41 | 174 | 252.8 | 252.8 | MiB |
| load_temporal_frontend_cpu_cores | 37 | 0.01155 | 0.01504 | 0.01599 | cores |
| load_temporal_frontend_memory_mib | 41 | 62.4 | 63.03 | 63.03 | MiB |
| load_temporal_history_cpu_cores | 37 | 0.04248 | 0.05299 | 0.05399 | cores |
| load_temporal_history_memory_mib | 41 | 439 | 439.2 | 439.2 | MiB |
| load_temporal_matching_cpu_cores | 37 | 0.01626 | 0.01974 | 0.01974 | cores |
| load_temporal_matching_memory_mib | 41 | 97.44 | 97.46 | 97.46 | MiB |
| load_temporal_web_cpu_cores | 37 | 8.053e-05 | 0.0002226 | 0.0002226 | cores |
| load_temporal_web_memory_mib | 41 | 11.18 | 11.25 | 11.25 | MiB |
| load_temporal_worker_cpu_cores | 39 | 0.005679 | 0.00715 | 0.00715 | cores |
| load_temporal_worker_memory_mib | 41 | 50.11 | 50.18 | 50.18 | MiB |
| load_temporaldb_cpu_cores | 38 | 0.02216 | 0.0321 | 0.03247 | cores |
| load_temporaldb_memory_mib | 41 | 524.1 | 626.5 | 634.5 | MiB |
| load_total_cpu_cores | 41 | 0.5618 | 0.7312 | 0.7686 | cores |
| load_total_memory_mib | 41 | 4644 | 4920 | 4923 | MiB |
| load_workflow_worker_4b70729e_cpu_cores | 36 | 0.01072 | 0.01218 | 0.01218 | cores |
| load_workflow_worker_4b70729e_memory_mib | 41 | 104.6 | 104.7 | 104.7 | MiB |
| load_workflow_worker_60faebbb_cpu_cores | 36 | 0.01068 | 0.01189 | 0.01208 | cores |
| load_workflow_worker_60faebbb_memory_mib | 41 | 104.9 | 105 | 105 | MiB |
| load_workflow_worker_67ab3713_cpu_cores | 37 | 0.03393 | 0.03676 | 0.03698 | cores |
| load_workflow_worker_67ab3713_memory_mib | 41 | 223 | 223.8 | 223.8 | MiB |
| load_plain_admission_cpu_cores | 36 | 0.02201 | 0.02308 | 0.02308 | cores |
| load_plain_admission_memory_mib | 40 | 87.53 | 179.8 | 179.8 | MiB |
| load_plain_aggregate_worker_cpu_cores | 39 | 0.1099 | 0.2199 | 0.2199 | cores |
| load_plain_aggregate_worker_memory_mib | 40 | 165.1 | 272.5 | 272.5 | MiB |
| load_plain_appdb_cpu_cores | 37 | 0.08482 | 0.1374 | 0.1445 | cores |
| load_plain_appdb_memory_mib | 40 | 454 | 477.3 | 477.3 | MiB |
| load_plain_collector_cpu_cores | 36 | 0.004054 | 0.005043 | 0.005051 | cores |
| load_plain_collector_memory_mib | 40 | 56.18 | 56.25 | 56.25 | MiB |
| load_plain_compile_worker_cpu_cores | 36 | 0.003962 | 0.004531 | 0.004531 | cores |
| load_plain_compile_worker_memory_mib | 40 | 99.01 | 214.5 | 215.7 | MiB |
| load_plain_coredns_cpu_cores | 38 | 0.01231 | 0.01388 | 0.01389 | cores |
| load_plain_coredns_memory_mib | 40 | 18.89 | 19.41 | 19.41 | MiB |
| load_plain_dispatch_cpu_cores | 34 | 0.01572 | 0.01708 | 0.01716 | cores |
| load_plain_dispatch_memory_mib | 40 | 103 | 222.8 | 222.9 | MiB |
| load_plain_dummy_control_cpu_cores | 33 | 0 | 0 | 0 | cores |
| load_plain_dummy_control_memory_mib | 40 | 0.2344 | 0.2344 | 0.2344 | MiB |
| load_plain_dummy_infra_cpu_cores | 36 | 0 | 0 | 0 | cores |
| load_plain_dummy_infra_memory_mib | 40 | 0.2422 | 0.2422 | 0.2422 | MiB |
| load_plain_dummy_workers_cpu_cores | 34 | 0 | 0 | 0 | cores |
| load_plain_dummy_workers_memory_mib | 40 | 0.207 | 0.207 | 0.207 | MiB |
| load_plain_grafana_cpu_cores | 36 | 0.009436 | 0.01146 | 0.01146 | cores |
| load_plain_grafana_memory_mib | 40 | 238.6 | 239 | 239 | MiB |
| load_plain_kindnet_cpu_cores | 40 | 0.003163 | 0.004965 | 0.005091 | cores |
| load_plain_kindnet_memory_mib | 40 | 125.1 | 128.8 | 128.9 | MiB |
| load_plain_kube_proxy_cpu_cores | 40 | 0.00158 | 0.003414 | 0.003513 | cores |
| load_plain_kube_proxy_memory_mib | 40 | 119.1 | 121.4 | 121.5 | MiB |
| load_plain_kube_state_metrics_cpu_cores | 36 | 0.0004006 | 0.0005625 | 0.0005782 | cores |
| load_plain_kube_state_metrics_memory_mib | 40 | 17.15 | 17.21 | 17.21 | MiB |
| load_plain_loki_cpu_cores | 37 | 0.007427 | 0.008225 | 0.008303 | cores |
| load_plain_loki_memory_mib | 40 | 99.96 | 103.2 | 103.2 | MiB |
| load_plain_mirror_cpu_cores | 35 | 7.267e-05 | 9.52e-05 | 9.52e-05 | cores |
| load_plain_mirror_memory_mib | 40 | 0.3438 | 0.3438 | 0.3438 | MiB |
| load_plain_node_reader_cpu_cores | 40 | 0 | 0 | 0 | cores |
| load_plain_node_reader_memory_mib | 40 | 12.4 | 12.82 | 12.88 | MiB |
| load_plain_objectstore_cpu_cores | 39 | 0.09743 | 0.113 | 0.1134 | cores |
| load_plain_objectstore_memory_mib | 40 | 234.7 | 255.6 | 258.8 | MiB |
| load_plain_placement_cpu_cores | 35 | 0.004866 | 0.005962 | 0.005971 | cores |
| load_plain_placement_memory_mib | 40 | 55.9 | 112.8 | 112.9 | MiB |
| load_plain_prometheus_cpu_cores | 37 | 0.008154 | 0.01096 | 0.01096 | cores |
| load_plain_prometheus_memory_mib | 40 | 287.9 | 290.6 | 291.1 | MiB |
| load_plain_pyroscope_cpu_cores | 34 | 0.007205 | 0.008773 | 0.008773 | cores |
| load_plain_pyroscope_memory_mib | 40 | 80.14 | 86.54 | 86.54 | MiB |
| load_plain_rabbitmq_cpu_cores | 35 | 0.01184 | 0.01255 | 0.01256 | cores |
| load_plain_rabbitmq_memory_mib | 40 | 149.1 | 150.8 | 150.8 | MiB |
| load_plain_role_aggregate_cpu_cores | 39 | 0.1099 | 0.2199 | 0.2199 | cores |
| load_plain_role_aggregate_memory_mib | 40 | 165.1 | 272.5 | 272.5 | MiB |
| load_plain_role_compile_cpu_cores | 36 | 0.003962 | 0.004531 | 0.004531 | cores |
| load_plain_role_compile_memory_mib | 40 | 99.01 | 214.5 | 215.7 | MiB |
| load_plain_role_control_plane_cpu_cores | 40 | 0.06497 | 0.07756 | 0.0781 | cores |
| load_plain_role_control_plane_memory_mib | 40 | 574.3 | 1301 | 1304 | MiB |
| load_plain_role_infra_cpu_cores | 40 | 0.2839 | 0.3615 | 0.3714 | cores |
| load_plain_role_infra_memory_mib | 40 | 1876 | 1935 | 1942 | MiB |
| load_plain_role_obs_cpu_cores | 40 | 0.04305 | 0.05446 | 0.05604 | cores |
| load_plain_role_obs_memory_mib | 40 | 1078 | 1236 | 1237 | MiB |
| load_plain_role_simulate_cpu_cores | 40 | 0.02874 | 0.07067 | 0.08947 | cores |
| load_plain_role_simulate_memory_mib | 40 | 263.2 | 565.2 | 565.2 | MiB |
| load_plain_role_system_cpu_cores | 40 | 0.01687 | 0.02015 | 0.02035 | cores |
| load_plain_role_system_memory_mib | 40 | 275.8 | 279.8 | 279.8 | MiB |
| load_plain_role_workers_other_cpu_cores | 34 | 0 | 0 | 0 | cores |
| load_plain_role_workers_other_memory_mib | 40 | 0.207 | 0.207 | 0.207 | MiB |
| load_plain_simulate_worker_cpu_cores | 40 | 0.02874 | 0.07067 | 0.08947 | cores |
| load_plain_simulate_worker_memory_mib | 40 | 263.2 | 565.2 | 565.2 | MiB |
| load_plain_state_inputs_cpu_cores | 37 | 0.00537 | 0.007994 | 0.00816 | cores |
| load_plain_state_inputs_memory_mib | 40 | 67.1 | 141.1 | 141.8 | MiB |
| load_plain_tempo_cpu_cores | 37 | 0.00397 | 0.01981 | 0.02048 | cores |
| load_plain_tempo_memory_mib | 40 | 220.8 | 326.2 | 326.2 | MiB |
| load_plain_temporal_frontend_cpu_cores | 35 | 0.01223 | 0.01448 | 0.01473 | cores |
| load_plain_temporal_frontend_memory_mib | 40 | 62.36 | 62.84 | 62.84 | MiB |
| load_plain_temporal_history_cpu_cores | 37 | 0.04607 | 0.05516 | 0.05516 | cores |
| load_plain_temporal_history_memory_mib | 40 | 428.5 | 428.8 | 428.8 | MiB |
| load_plain_temporal_matching_cpu_cores | 35 | 0.01671 | 0.01981 | 0.01989 | cores |
| load_plain_temporal_matching_memory_mib | 40 | 96.28 | 96.46 | 96.46 | MiB |
| load_plain_temporal_web_cpu_cores | 35 | 8.294e-05 | 0.0001975 | 0.0001975 | cores |
| load_plain_temporal_web_memory_mib | 40 | 11.43 | 11.48 | 11.48 | MiB |
| load_plain_temporal_worker_cpu_cores | 37 | 0.006162 | 0.006924 | 0.006924 | cores |
| load_plain_temporal_worker_memory_mib | 40 | 50.12 | 50.14 | 50.14 | MiB |
| load_plain_temporaldb_cpu_cores | 37 | 0.02393 | 0.04554 | 0.04584 | cores |
| load_plain_temporaldb_memory_mib | 40 | 393.4 | 445.3 | 462.2 | MiB |
| load_plain_total_cpu_cores | 40 | 0.5459 | 0.6786 | 0.7069 | cores |
| load_plain_total_memory_mib | 40 | 4326 | 5739 | 5741 | MiB |
| load_plain_workflow_worker_4b70729e_cpu_cores | 35 | 0.00415 | 0.00481 | 0.00481 | cores |
| load_plain_workflow_worker_4b70729e_memory_mib | 40 | 107 | 221.5 | 222.8 | MiB |
| load_plain_workflow_worker_60faebbb_cpu_cores | 37 | 0.004021 | 0.004692 | 0.004692 | cores |
| load_plain_workflow_worker_60faebbb_memory_mib | 40 | 108 | 221 | 222.3 | MiB |
| load_plain_workflow_worker_67ab3713_cpu_cores | 36 | 0.02268 | 0.02568 | 0.02568 | cores |
| load_plain_workflow_worker_67ab3713_memory_mib | 40 | 113.1 | 343.4 | 343.4 | MiB |
| admission_memory_limit_mib | 1 | 128 | 128 | 128 | MiB |
| admission_cpu_limit_cores | 1 | 0.25 | 0.25 | 0.25 | cores |
| dispatch_memory_limit_mib | 1 | 256 | 256 | 256 | MiB |
| dispatch_cpu_limit_cores | 1 | 2 | 2 | 2 | cores |
| dummy_control_memory_limit_mib | 1 | 16 | 16 | 16 | MiB |
| dummy_control_cpu_limit_cores | 1 | 0.05 | 0.05 | 0.05 | cores |
| placement_memory_limit_mib | 1 | 128 | 128 | 128 | MiB |
| placement_cpu_limit_cores | 1 | 0.25 | 0.25 | 0.25 | cores |
| workflow_worker_4b70729e_memory_limit_mib | 1 | 256 | 256 | 256 | MiB |
| workflow_worker_4b70729e_cpu_limit_cores | 1 | 0.5 | 0.5 | 0.5 | cores |
| workflow_worker_60faebbb_memory_limit_mib | 1 | 256 | 256 | 256 | MiB |
| workflow_worker_60faebbb_cpu_limit_cores | 1 | 0.5 | 0.5 | 0.5 | cores |
| workflow_worker_67ab3713_memory_limit_mib | 1 | 256 | 256 | 256 | MiB |
| workflow_worker_67ab3713_cpu_limit_cores | 1 | 0.5 | 0.5 | 0.5 | cores |
| appdb_memory_limit_mib | 1 | 832 | 832 | 832 | MiB |
| appdb_cpu_limit_cores | 1 | 2 | 2 | 2 | cores |
| dummy_infra_memory_limit_mib | 1 | 16 | 16 | 16 | MiB |
| dummy_infra_cpu_limit_cores | 1 | 0.05 | 0.05 | 0.05 | cores |
| mirror_memory_limit_mib | 1 | 32 | 32 | 32 | MiB |
| mirror_cpu_limit_cores | 1 | 0.05 | 0.05 | 0.05 | cores |
| objectstore_memory_limit_mib | 1 | 384 | 384 | 384 | MiB |
| objectstore_cpu_limit_cores | 1 | 0.3 | 0.3 | 0.3 | cores |
| rabbitmq_memory_limit_mib | 1 | 512 | 512 | 512 | MiB |
| rabbitmq_cpu_limit_cores | 1 | 0.5 | 0.5 | 0.5 | cores |
| temporal_frontend_memory_limit_mib | 1 | 192 | 192 | 192 | MiB |
| temporal_frontend_cpu_limit_cores | 1 | 0.2 | 0.2 | 0.2 | cores |
| temporal_history_memory_limit_mib | 1 | 576 | 576 | 576 | MiB |
| temporal_history_cpu_limit_cores | 1 | 0.45 | 0.45 | 0.45 | cores |
| temporal_matching_memory_limit_mib | 1 | 128 | 128 | 128 | MiB |
| temporal_matching_cpu_limit_cores | 1 | 0.2 | 0.2 | 0.2 | cores |
| temporal_web_memory_limit_mib | 1 | 64 | 64 | 64 | MiB |
| temporal_web_cpu_limit_cores | 1 | 0.05 | 0.05 | 0.05 | cores |
| temporal_worker_memory_limit_mib | 1 | 128 | 128 | 128 | MiB |
| temporal_worker_cpu_limit_cores | 1 | 0.15 | 0.15 | 0.15 | cores |
| temporaldb_memory_limit_mib | 1 | 1024 | 1024 | 1024 | MiB |
| temporaldb_cpu_limit_cores | 1 | 0.45 | 0.45 | 0.45 | cores |
| node_reader_memory_limit_mib | 1 | 32 | 32 | 32 | MiB |
| collector_memory_limit_mib | 1 | 160 | 160 | 160 | MiB |
| collector_cpu_limit_cores | 1 | 0.05 | 0.05 | 0.05 | cores |
| grafana_memory_limit_mib | 1 | 512 | 512 | 512 | MiB |
| grafana_cpu_limit_cores | 1 | 0.1 | 0.1 | 0.1 | cores |
| kube_state_metrics_memory_limit_mib | 1 | 64 | 64 | 64 | MiB |
| kube_state_metrics_cpu_limit_cores | 1 | 0.02 | 0.02 | 0.02 | cores |
| loki_memory_limit_mib | 1 | 256 | 256 | 256 | MiB |
| loki_cpu_limit_cores | 1 | 0.1 | 0.1 | 0.1 | cores |
| prometheus_memory_limit_mib | 1 | 640 | 640 | 640 | MiB |
| prometheus_cpu_limit_cores | 1 | 0.1 | 0.1 | 0.1 | cores |
| pyroscope_memory_limit_mib | 1 | 256 | 256 | 256 | MiB |
| pyroscope_cpu_limit_cores | 1 | 0.1 | 0.1 | 0.1 | cores |
| state_inputs_memory_limit_mib | 1 | 96 | 96 | 96 | MiB |
| state_inputs_cpu_limit_cores | 1 | 0.02 | 0.02 | 0.02 | cores |
| tempo_memory_limit_mib | 1 | 1024 | 1024 | 1024 | MiB |
| tempo_cpu_limit_cores | 1 | 0.2 | 0.2 | 0.2 | cores |
| aggregate_worker_memory_limit_mib | 1 | 1024 | 1024 | 1024 | MiB |
| aggregate_worker_cpu_limit_cores | 1 | 0.25 | 0.25 | 0.25 | cores |
| compile_worker_memory_limit_mib | 1 | 1024 | 1024 | 1024 | MiB |
| compile_worker_cpu_limit_cores | 1 | 0.25 | 0.25 | 0.25 | cores |
| dummy_workers_memory_limit_mib | 1 | 16 | 16 | 16 | MiB |
| dummy_workers_cpu_limit_cores | 1 | 0.05 | 0.05 | 0.05 | cores |
| simulate_worker_memory_limit_mib | 1 | 640 | 640 | 640 | MiB |
| simulate_worker_cpu_limit_cores | 1 | 0.25 | 0.25 | 0.25 | cores |
| coredns_memory_limit_mib | 1 | 170 | 170 | 170 | MiB |
| kindnet_memory_limit_mib | 1 | 50 | 50 | 50 | MiB |
| kindnet_cpu_limit_cores | 1 | 0.1 | 0.1 | 0.1 | cores |
| disk_data_appdb_0_idle_mib | 1 | 657.8 | 657.8 | 657.8 | MiB |
| disk_data_objectstore_0_idle_mib | 1 | 436.1 | 436.1 | 436.1 | MiB |
| disk_data_rabbitmq_0_idle_mib | 1 | 33.33 | 33.33 | 33.33 | MiB |
| disk_data_temporaldb_0_idle_mib | 1 | 1298 | 1298 | 1298 | MiB |
| disk_grafana_data_idle_mib | 1 | 2.113 | 2.113 | 2.113 | MiB |
| disk_loki_data_idle_mib | 1 | 36.11 | 36.11 | 36.11 | MiB |
| disk_prometheus_data_idle_mib | 1 | 771.9 | 771.9 | 771.9 | MiB |
| disk_pyroscope_data_idle_mib | 1 | 149.2 | 149.2 | 149.2 | MiB |
| disk_tempo_data_idle_mib | 1 | 138.2 | 138.2 | 138.2 | MiB |
| disk_data_appdb_0_load_mib | 1 | 659.1 | 659.1 | 659.1 | MiB |
| disk_data_objectstore_0_load_mib | 1 | 437.1 | 437.1 | 437.1 | MiB |
| disk_data_rabbitmq_0_load_mib | 1 | 34.5 | 34.5 | 34.5 | MiB |
| disk_data_temporaldb_0_load_mib | 1 | 1284 | 1284 | 1284 | MiB |
| disk_grafana_data_load_mib | 1 | 2.137 | 2.137 | 2.137 | MiB |
| disk_loki_data_load_mib | 1 | 35.77 | 35.77 | 35.77 | MiB |
| disk_prometheus_data_load_mib | 1 | 782.1 | 782.1 | 782.1 | MiB |
| disk_pyroscope_data_load_mib | 1 | 144 | 144 | 144 | MiB |
| disk_tempo_data_load_mib | 1 | 142.5 | 142.5 | 142.5 | MiB |
| disk_data_appdb_0_load_plain_mib | 1 | 660.4 | 660.4 | 660.4 | MiB |
| disk_data_objectstore_0_load_plain_mib | 1 | 438.1 | 438.1 | 438.1 | MiB |
| disk_data_rabbitmq_0_load_plain_mib | 1 | 35.89 | 35.89 | 35.89 | MiB |
| disk_data_temporaldb_0_load_plain_mib | 1 | 1221 | 1221 | 1221 | MiB |
| disk_grafana_data_load_plain_mib | 1 | 2.133 | 2.133 | 2.133 | MiB |
| disk_loki_data_load_plain_mib | 1 | 35.5 | 35.5 | 35.5 | MiB |
| disk_prometheus_data_load_plain_mib | 1 | 794.4 | 794.4 | 794.4 | MiB |
| disk_pyroscope_data_load_plain_mib | 1 | 142.8 | 142.8 | 142.8 | MiB |
| disk_tempo_data_load_plain_mib | 1 | 153.3 | 153.3 | 153.3 | MiB |
| profiling_admission_cpu_cores_delta | 1 | 0.006315 | 0.006315 | 0.006315 | cores |
| profiling_admission_memory_mib_delta | 1 | 3.777 | 3.777 | 3.777 | MiB |
| profiling_dispatch_cpu_cores_delta | 1 | 0.00761 | 0.00761 | 0.00761 | cores |
| profiling_dispatch_memory_mib_delta | 1 | 15.7 | 15.7 | 15.7 | MiB |
| profiling_placement_cpu_cores_delta | 1 | 0.006509 | 0.006509 | 0.006509 | cores |
| profiling_placement_memory_mib_delta | 1 | 0.6348 | 0.6348 | 0.6348 | MiB |
| profiling_workflow_worker_4b70729e_cpu_cores_delta | 1 | 0.006571 | 0.006571 | 0.006571 | cores |
| profiling_workflow_worker_4b70729e_memory_mib_delta | 1 | -2.328 | -2.328 | -2.328 | MiB |
| profiling_workflow_worker_60faebbb_cpu_cores_delta | 1 | 0.006655 | 0.006655 | 0.006655 | cores |
| profiling_workflow_worker_60faebbb_memory_mib_delta | 1 | -3.074 | -3.074 | -3.074 | MiB |
| profiling_workflow_worker_67ab3713_cpu_cores_delta | 1 | 0.01125 | 0.01125 | 0.01125 | cores |
| profiling_workflow_worker_67ab3713_memory_mib_delta | 1 | 109.9 | 109.9 | 109.9 | MiB |
| profiling_state_inputs_cpu_cores_delta | 1 | 0.005016 | 0.005016 | 0.005016 | cores |
| profiling_state_inputs_memory_mib_delta | 1 | 1.707 | 1.707 | 1.707 | MiB |
| profiling_aggregate_worker_cpu_cores_delta | 1 | 0.00863 | 0.00863 | 0.00863 | cores |
| profiling_aggregate_worker_memory_mib_delta | 1 | 4.738 | 4.738 | 4.738 | MiB |
| profiling_compile_worker_cpu_cores_delta | 1 | 0.006432 | 0.006432 | 0.006432 | cores |
| profiling_compile_worker_memory_mib_delta | 1 | 17.63 | 17.63 | 17.63 | MiB |
| profiling_simulate_worker_cpu_cores_delta | 1 | 0.01553 | 0.01553 | 0.01553 | cores |
| profiling_simulate_worker_memory_mib_delta | 1 | -22.75 | -22.75 | -22.75 | MiB |
| candidate_admission_memory_share | 1 | 1.405 | 1.405 | 1.405 | ratio |
| candidate_dispatch_memory_share | 1 | 0.8707 | 0.8707 | 0.8707 | ratio |
| candidate_placement_memory_share | 1 | 0.8822 | 0.8822 | 0.8822 | ratio |
| candidate_workflow_worker_4b70729e_memory_share | 1 | 0.8702 | 0.8702 | 0.8702 | ratio |
| candidate_workflow_worker_60faebbb_memory_share | 1 | 0.8684 | 0.8684 | 0.8684 | ratio |
| candidate_workflow_worker_67ab3713_memory_share | 1 | 1.342 | 1.342 | 1.342 | ratio |
| candidate_state_inputs_memory_share | 1 | 1.477 | 1.477 | 1.477 | ratio |
| candidate_aggregate_worker_cpu_share | 1 | 0.9959 | 0.9959 | 0.9959 | ratio |
| candidate_simulate_worker_memory_share | 1 | 0.8831 | 0.8831 | 0.8831 | ratio |
| candidate_kindnet_memory_share | 1 | 2.577 | 2.577 | 2.577 | ratio |
| envelope_cpu_cores | 1 | 6 | 6 | 6 | cores |
| envelope_memory_mib | 1 | 1.894e+04 | 1.894e+04 | 1.894e+04 | MiB |
