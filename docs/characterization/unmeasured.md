# The unmeasured numbers

The eight numbers that other epics listed as unmeasured, each with the value the first soak baseline measured, the report it comes from, and the epic whose spec or contract it restates.
Every figure is from preset `soak` on host class `wsl-8c-23g`, one repeat (`single_run`). A number that no run could measure says why.
Nothing here changes a cap or a limit: an argued change is listed as input to a value pull request of the owning epic.

| # | Number | Epic | Value | Report |
| --- | --- | --- | --- | --- |
| 1 | Event rows per job and the insert rate of a 100,000-job batch | #3 | 0 event rows per job at 1,000, 10,000 and 100,000 jobs (a job cancelled before admission writes none). `accepted_job` inserts: 14.1 rows/s at 1,000, 103.3 at 10,000 and 227.7 at 100,000 | [controlplane, 100,000](2026-12-15-soak-controlplane-a368929a.md); [controlplane, 1,000 and 10,000](2026-12-14-soak-controlplane-4e99fa60.md) |
| 2 | History events per job and the cap on re-schedules | #6 | 22.4 events per workflow that ran at 1,000 and 10,000 jobs, 30.8 at 100,000. The cap on re-schedules was not measured: no point drives a task to re-schedule, so no history length is tied to a count of them | same |
| 3 | Pulls per second across many queues | #8 | Task polls that succeeded, summed over all queues: median 18 to 24 per second, peak 28.4 at 1,000 jobs, 25.2 at 10,000 and 44.7 at 100,000. The cluster has three pool queues, so this is not a figure across many queues | same |
| 4 | Freshness of the backlog read | #9 | `approximate_backlog_age_seconds` read 16.8 s against 54.6 s for the ledger's oldest accepted job at 1,000 jobs, 29.8 s against 80.4 s at 10,000 and 307.2 s against 423.2 s at 100,000: the read runs behind the oldest job by 38 to 116 s | same |
| 5 | 100,000 compile cache lookups | #6, #12 | 1.87 s, 18.7 µs each, inside the database on a cache of few entries (a second run: 1.74 s) | [aggregate](2026-12-14-soak-aggregate-a9080eca.md) |
| 6 | 100,000 small result objects | #12 | 5.1 ms per object to put 100,000 with 16 threads (513.7 s in all) and 1.13 s to build the index of 100,000. The 100,000-result aggregate job ran past the aggregate pool's deadline after 692.9 s (`deadline_exceeded`, from `aggregate_timeout`), so the job stopped and its row is the first limit; the 1,000 and 10,000 sizes did not run in this report. Earlier: 9.6 ms per object to put 10,000 with 16 threads and 0.17 s to build the index of 10,000 | [aggregate, 100,000](2026-12-15-soak-aggregate-3aa3a228.md); [aggregate, 1,000 and 10,000](2026-12-14-soak-aggregate-a9080eca.md) |
| 7 | The compile peak for heavier bundles | #2, #11 | Not measured. The compile pod peaked at 97 MiB of working set, but every one of 400 jobs hit the cache, so no batch built a module and one bundle shape was loaded. A bundle with a new name added no cache entry | [compile](2026-12-14-soak-compile-a9080eca.md) |
| 8 | The batch limits of the dispatch API | #24 | One call of 100,000 entries was accepted in 421.7 s (237 entries/s), against 145.3 s and 149.2 s for the load CLI on `ci`; the API's own limit is 100,000 entries per call. Cancelling that batch took 1,888 s and the drain 1,454 s. At 100,000 jobs the event ingest lag reached 8,706 s and its median was 0.07 s | [controlplane, 100,000](2026-12-15-soak-controlplane-a368929a.md) |

## Input to value pull requests

- #12: the compile point must tell a cold build from a cache hit and count builds per key before the cache-collapse criterion of the soak can be read; the 100,000-result aggregate job needs a longer pool deadline, or a smaller result count per job, before it can end.
- #3 and #9: the ingest lag at 100,000 jobs (8,706 s at its peak) is the largest delay measured and is what the soak's long reads should expect after a large burst.
