# nodesize-platform on soak, 2026-12-14

Run `2026-12-14-soak-nodesize-platform-6939d22f` at `6939d22f` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). One run of 1.21 h: a limit was reached. Flags: cpu_throttled, single_run.

Slots: {'compile': 1, 'simulate': 2, 'aggregate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}. Observability on, no preset switch.

## Jobs

- Completed: 1,051 at 0.2404 jobs per second.
- Cancelled at the end and counted `stopped_expected`: 1,108.
- Reconcile: lost 0, duplicated 0, unknown 0 (any of these above zero fails the row); unexpected 0, stuck 0.

## Against the two-slot rate

The throughput report `2026-12-13-soak-throughput-d5465aa7.json` records 0.2743 jobs per second at two simulate slots on level 0, which for 16 h is 15,797 jobs [estimate]. The run completed 1,051, -93.3%.

Why the gap is over 25%: The run stopped at its first limit after 73 minutes, 7.6% of the window: the objectstore store container reached its 160 MiB memory limit and was OOM-killed, as it had at 00:55 and again at 02:55 UTC, two hours apart, just after its S3 lifecycle worker subscribed to the bucket metadata. The jobs completed are those of the 73 minutes, at 0.240 jobs per second, 12% under the two-slot rate.

## Quarters

| quarter | jobs per second | host load per CPU | host available MiB |
| --- | --- | --- | --- |
| 1 | 0.2177 | 0.56 | 15,345 |
| 2 | 0.2516 | 0.23 | 15,471 |
| 3 | 0.2488 | 0.29 | 15,445 |
| 4 | 0.2424 | 0.23 | 15,385 |

The last quarter ran +11.3% against the first.

## Long-lived components

| component | peak memory MiB |
| --- | --- |
| admission | 94 |
| aggregate_worker | 306 |
| appdb | 622 |
| compile_worker | 209 |
| dispatch | 118 |
| dummy_control | 0 |
| dummy_infra | 0 |
| dummy_workers | 0 |
| mirror | 0 |
| node_reader | 17 |
| objectstore | 451 |
| placement | 58 |
| rabbitmq | 156 |
| simulate_worker | 650 |
| temporal_frontend | 62 |
| temporal_history | 459 |
| temporal_matching | 96 |
| temporal_web | 13 |
| temporal_worker | 51 |
| temporaldb | 623 |
| workflow_worker_4b70729e | 104 |
| workflow_worker_60faebbb | 105 |
| workflow_worker_67ab3713 | 250 |

## Stores

Growth per 10,000 jobs is the slope of the store's size against jobs ended. The size at 100,000 jobs continues that slope from the last reading, so it is an estimate.

| store | peak MiB | MiB per 10,000 jobs (estimate) | MiB at 100,000 jobs (estimate) |
| --- | --- | --- | --- |
| appdb | 516 | 323.5 | 3,723 |
| objectstore | 430 | 568.4 | 6,064 |
| rabbitmq | 25 | 40.1 | 423 |
| temporaldb | 1,154 | -351.5 | -2,391 |

## First limit

objectstore reached oom_killed at 4371 s.
