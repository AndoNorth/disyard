# Node-size table

Temporal-only rows: the memory a Temporal and a Postgres container need for 100,000 jobs, measured on the harness (`python -m dsy_characterize.nodesize`) with 100 jobs in flight, 512 history shards, one run per row, Temporal at 1 CPU and Postgres at 1 CPU.
Each row links to its report in the [baseline contract](../../contracts/baseline/README.md) format.
The whole-platform rows and the host statement are added by the later node-size issues.

| Variant | Result | Jobs per second | Peak Temporal memory (MiB) | Peak Postgres disk (MiB) | First limit | Report | Spike S3b, other host |
| --- | --- | --- | --- | --- | --- | --- | --- |
| temporal 2 GiB, default cache keys | stalled | 24.38 | 2,041 | 1,208 | temporal memory_stall | [2026-12-08-harness-nodesize-default-2g-33f536fe](2026-12-08-harness-nodesize-default-2g-33f536fe.md) | wedged at 24,125 |
| temporal 3 GiB, default cache keys | stalled | 24.4 | 3,061 | 1,793 | temporal memory_stall | [2026-12-08-harness-nodesize-default-3g-33f536fe](2026-12-08-harness-nodesize-default-3g-33f536fe.md) | wedged at 39,412 |
| temporal 2 GiB, history cache cap only | stalled | 23.0 | 2,040 | 3,413 | temporal memory_stall | [2026-12-08-harness-nodesize-history-cap-2g-33f536fe](2026-12-08-harness-nodesize-history-cap-2g-33f536fe.md) | wedged at 70,957 |
| temporal 2 GiB, both cache keys capped | completed | 26.16 | 660 | 3,463 | none | [2026-12-08-harness-nodesize-capped-2g-33f536fe](2026-12-08-harness-nodesize-capped-2g-33f536fe.md) | 100,000 done, 32.4 jobs/s, 678 MiB |
| temporal 1 GiB, both cache keys capped | completed | 25.95 | 657 | 3,439 | none | [2026-12-08-harness-nodesize-capped-1g-33f536fe](2026-12-08-harness-nodesize-capped-1g-33f536fe.md) | 99,998 done, 34.1 jobs/s, 686 MiB |
| temporal 1 GiB, both cache keys capped, postgres 512 MiB | completed | 25.19 | 665 | 3,412 | none | [2026-12-08-harness-nodesize-capped-1g-pg-512m-33f536fe](2026-12-08-harness-nodesize-capped-1g-pg-512m-33f536fe.md) | none |
| temporal 2 GiB and 2 CPU, both cache keys capped | not_run: optional row, not run: host time went to the six required rows | n/a | n/a | n/a | none | [2026-12-08-harness-nodesize-capped-2g-2cpu-33f536fe](2026-12-08-harness-nodesize-capped-2g-2cpu-33f536fe.md) | none |
| temporal 4 GiB, default cache keys | not_run: optional row, not run: host time went to the six required rows | n/a | n/a | n/a | none | [2026-12-08-harness-nodesize-default-4g-33f536fe](2026-12-08-harness-nodesize-default-4g-33f536fe.md) | none |

Peak memory is anonymous memory of the container's cgroup. Postgres has 1 GiB of memory except in the last required row, where it has 512 MiB.
Spike S3b's figures are printed for the reader: a different host, so no row is checked against them ([spike](../delivery/spikes/temporal.md)).

## What the rows show

- With Temporal's default cache keys the container wedges at 2 GiB and at 3 GiB: `memory.events` `max` begins to rise, throughput crawls, and the detector names `memory_stall` a few minutes later. `OOMKilled` stayed false.
- The history cache cap alone also wedged a 2 GiB container, late: `max` first rose at 81,956 jobs, and the detector fired only when the last job was the one left in flight, at 99,999 jobs done. The throughput had already crawled for about 17 minutes, so the row counts as stalled and not as a pass.
- With both keys capped, 2 GiB and 1 GiB complete 100,000 jobs with 0 failed, with Temporal's peak memory near 660 MiB. Postgres at 512 MiB also completes, so the sixth row found no Postgres memory limit; Postgres' anonymous memory stayed under 175 MiB in every row.
- Rates here (23 to 26 jobs per second) are lower than spike S3b's (30 to 34), on a host with more memory; both runs used a 50 ms task, so only the order of the rows is comparable.

## Rows not run

The two optional rows, Temporal at 2 CPU against 1 and the default keys at 4 GiB, were recorded as `not_run` because host time went to the six required rows.

## Host

All rows ran on one WSL2 host class, `wsl-8c-20g` (8 cores, 20,002 MiB), with other containers on the daemon (flag `shared_daemon`). The host's available memory was recorded at every sample of each row; the lowest was 13,454 MiB, far above spike S3b's 1.65 GiB because the spike's host had 7.8 GiB.
