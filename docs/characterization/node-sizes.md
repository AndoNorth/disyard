# Node-size table

Temporal-only rows: the memory a Temporal and a Postgres container need for 100,000 jobs, measured on the harness (`python -m dsy_characterize.nodesize`) with 100 jobs in flight, 512 history shards, one run per row, Temporal at 1 CPU and Postgres at 1 CPU.
Each row links to its report in the [baseline contract](../../contracts/baseline/README.md) format.
The whole-platform row is the one `nodesize-platform` run, a 16 hour window at full load on preset `soak` that ends earlier at 100,000 jobs; the table generator ([N.3](../delivery/epics/24-characterization-soak.md#4-issues)) adds it from its report with these cells: the variant names the preset, the simulate slots and the window; the result is `completed`, or `stopped` with a first limit; jobs per second is the jobs completed over the run; the two peak cells are the highest peak of any one long-lived component's memory and of any one store's disk (the Temporal-only rows' cells are Temporal's memory and Postgres's disk), and the report's `.detail.md` names each component and store with its growth per 10,000 jobs, projected to 100,000 jobs and marked estimate.
The host statement is added by the later node-size issues.

| Variant | Result | Jobs per second | Peak Temporal memory (MiB) | Peak Postgres disk (MiB) | First limit | Report | Spike S3b, other host |
| --- | --- | --- | --- | --- | --- | --- | --- |
| temporal 2 GiB, default cache keys | stalled | 24.38 | 2,041 | 1,208 | temporal memory_stall | [2026-12-08-harness-nodesize-default-2g-33f536fe](2026-12-08-harness-nodesize-default-2g-33f536fe.md) | wedged at 24,125 jobs |
| temporal 3 GiB, default cache keys | stalled | 24.4 | 3,061 | 1,793 | temporal memory_stall | [2026-12-08-harness-nodesize-default-3g-33f536fe](2026-12-08-harness-nodesize-default-3g-33f536fe.md) | wedged at 39,412 jobs |
| temporal 2 GiB, history cache cap only | stalled | 23.0 | 2,040 | 3,413 | temporal memory_stall | [2026-12-08-harness-nodesize-history-cap-2g-33f536fe](2026-12-08-harness-nodesize-history-cap-2g-33f536fe.md) | wedged at 70,957 jobs |
| temporal 2 GiB, both cache keys capped | completed | 26.16 | 660 | 3,463 | none | [2026-12-08-harness-nodesize-capped-2g-33f536fe](2026-12-08-harness-nodesize-capped-2g-33f536fe.md) | 100,000 of 100,000 jobs, 32.4 jobs/s |
| temporal 1 GiB, both cache keys capped | completed | 25.95 | 657 | 3,439 | none | [2026-12-08-harness-nodesize-capped-1g-33f536fe](2026-12-08-harness-nodesize-capped-1g-33f536fe.md) | 99,998 of 100,000 jobs, 2 failed, 34.1 jobs/s |
| temporal 1 GiB, both cache keys capped, postgres 512 MiB | completed | 25.19 | 665 | 3,412 | none | [2026-12-08-harness-nodesize-capped-1g-pg-512m-33f536fe](2026-12-08-harness-nodesize-capped-1g-pg-512m-33f536fe.md) | none |
| temporal 2 GiB and 2 CPU, both cache keys capped | not_run: optional row, not run: host time went to the six required rows | n/a | n/a | n/a | none | [2026-12-08-harness-nodesize-capped-2g-2cpu-33f536fe](2026-12-08-harness-nodesize-capped-2g-2cpu-33f536fe.md) | none |
| temporal 4 GiB, default cache keys | not_run: optional row, not run: host time went to the six required rows | n/a | n/a | n/a | none | [2026-12-08-harness-nodesize-default-4g-33f536fe](2026-12-08-harness-nodesize-default-4g-33f536fe.md) | none |
| whole platform on preset soak, 100,000 jobs | not_run: the whole-platform row of N.2 (#1050) has not run, and at the measured rates its 100,000 jobs take more than the 16 to 31 h the spec estimated | n/a | n/a | n/a | none | none | none |

Peak memory is anonymous memory of the container's cgroup. Postgres has 1 GiB of memory except in the last required row, where it has 512 MiB.
Spike S3b's figures are printed for the reader: a different host, so no row is checked against them ([spike](../delivery/spikes/temporal.md)).

## What the rows show

- With Temporal's default cache keys the container wedges at 2 GiB and at 3 GiB: `memory.events` `max` begins to rise, throughput crawls, and the detector names `memory_stall` a few minutes later. `OOMKilled` stayed false.
- The history cache cap alone also wedged a 2 GiB container, late: `max` first rose at 81,956 jobs, and the detector fired only when the last job was the one left in flight, at 99,999 jobs done. The throughput had already crawled for about 17 minutes, so the row counts as stalled and not as a pass.
- With both keys capped, 2 GiB and 1 GiB complete 100,000 jobs with 0 failed, with Temporal's peak memory near 660 MiB. Postgres at 512 MiB also completes, so the sixth row found no Postgres memory limit; Postgres' anonymous memory stayed under 175 MiB in every row.
- Rates here (23 to 26 jobs per second) are lower than spike S3b's (30 to 34), on a host with more memory; both runs used a 50 ms task, so only the order of the rows is comparable.

## Rows not run

- temporal 2 GiB and 2 CPU, both cache keys capped: optional row, not run: host time went to the six required rows.
- temporal 4 GiB, default cache keys: optional row, not run: host time went to the six required rows.
- whole platform on preset soak, 100,000 jobs: the whole-platform row of N.2 (#1050) has not run, and at the measured rates its 100,000 jobs take more than the 16 to 31 h the spec estimated.

## Later experiments, not run

- `history.cacheTTL` as an alternative to the entry cap: spike S3b did not test it.
- split service pods, one pod per Temporal service: the harness runs the services in one process, so per-service limits are inferred from the heap profile.
- larger payloads: the harness task is a 50 ms sleep with payloads of about 400 bytes, so retained bytes per workflow will grow with real payloads.

## Not worth varying

- history shard count: it cannot change on an existing cluster, so the chart default of 512 is fixed (spike S3b, finding 8).
- history retention: it does not drive the memory growth, the caches do (spike S3b, finding 2).
- Postgres memory below 512 MiB: its anonymous memory stayed under 175 MiB in every row, so the sixth row found no limit to size.

## Host

- Host class of the harness rows: `wsl-8c-20g` (AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 20,002 MiB), one WSL2 host for all 8 rows.
- Memory pressure: the `memory_pressure` flag is set on 0 of 8 reports; the lowest host memory available at any sample was 13,454 MiB.
- CPU oversubscription: the `cpu_oversubscribed` flag is set on 0 of 8 reports; Temporal and Postgres have 1 CPU each of 8.
- Other work on the daemon: the `shared_daemon` flag is set on 6 of 8 reports.
- Whole-platform row: preset `soak` takes 6 CPUs and 18,944 MiB with observability on, on the same machine; it has no report yet.
