# nodesize-platform on soak, 2026-12-14

Run `2026-12-14-soak-nodesize-platform-43982a2b` at `43982a2b` on host class `wsl-8c-23g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 24034 MiB). One run of 16.00 h: the 16 h window ended first. Flags: cpu_throttled, single_run.

Slots: {'compile': 1, 'simulate': 2, 'aggregate': 1}. Caps: {'open': 2000, 'global': 1000, 'short': 1000, 'long': 100}. Observability on, no preset switch.

## Jobs

- Completed: 15,409 at 0.2675 jobs per second.
- Cancelled at the end and counted `stopped_expected`: 1,108.
- Reconcile: lost 0, duplicated 0, unknown 0 (any of these above zero fails the row); unexpected 0, stuck 0.

## Against the two-slot rate

The throughput report `2026-12-13-soak-throughput-d5465aa7.json` records 0.2743 jobs per second at two simulate slots on level 0, which for 16 h is 15,797 jobs [estimate]. The run completed 15,409, -2.5%.

## Quarters

| quarter | jobs per second | host load per CPU | host available MiB |
| --- | --- | --- | --- |
| 1 | 0.2616 | 0.28 | 15,522 |
| 2 | 0.2617 | 0.24 | 15,952 |
| 3 | 0.2616 | 0.26 | 15,827 |
| 4 | 0.2849 | 0.25 | 15,633 |

The last quarter ran +8.9% against the first.

## Long-lived components

| component | peak memory MiB |
| --- | --- |
| admission | 95 |
| aggregate_worker | 642 |
| appdb | 790 |
| compile_worker | 106 |
| dispatch | 107 |
| dummy_control | 0 |
| dummy_infra | 0 |
| dummy_workers | 0 |
| mirror | 1 |
| node_reader | 23 |
| objectstore | 781 |
| placement | 60 |
| rabbitmq | 219 |
| simulate_worker | 638 |
| temporal_frontend | 60 |
| temporal_history | 460 |
| temporal_matching | 96 |
| temporal_web | 15 |
| temporal_worker | 53 |
| temporaldb | 682 |
| workflow_worker_c43ea52b | 243 |

## Stores

Growth per 10,000 jobs is the slope of the store's size against jobs ended. The size at 100,000 jobs continues that slope from the last reading, so it is an estimate.

| store | peak MiB | MiB per 10,000 jobs (estimate) | MiB at 100,000 jobs (estimate) |
| --- | --- | --- | --- |
| appdb | 995 | 206.8 | 2,748 |
| objectstore | 660 | 120.9 | 1,685 |
| rabbitmq | 74 | 21.9 | 258 |
| temporaldb | 1,552 | 254.3 | 3,707 |

## First limit

None: no component reached a limit.
