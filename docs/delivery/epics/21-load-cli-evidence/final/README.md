# Final cluster session for #958 and #965

Refs #958, Refs #965. Follows [the re-measurement of PR #973](../rerun-962-970/README.md), which ran `burst-2k` at 2,000 jobs and one module run at commit `8ea4e18a`.

Two cluster sessions on 2026-12-03 and 2026-12-04 (preset `ci`, `DSY_OBS=on`, commit `dde2b5a9` of `main`, both in [data/session-1/commit.txt](data/session-1/commit.txt) and [data/session-2/commit.txt](data/session-2/commit.txt)). The session changed no product code and ran no instrumented pod.
It used [tools/driver.sh](tools/driver.sh), the driver of the PR #973 session with one switch added (`SOAK_ONLY=1` runs the module alone and skips the burst, the reads and the 100,000 reads).
Session 1 ran a smoke gate, `burst-2k` from a scratch copy with `jobs: 2000` ([data/session-1/burst-2k-jobs.txt](data/session-1/burst-2k-jobs.txt); the preset in the repository stays at 500), then the cluster module.
`just nuke` and `just up` came between, then session 2 ran the smoke gate and the module alone, and a final `just nuke` removed the cluster.
Same host class as before (WSL2, 8 logical CPUs), shared with other sessions. Every figure is one measurement.

## Result in short

| Question | Result | Verdict |
| --- | --- | --- |
| #958: drain of `burst-2k` at 2,000 jobs, call to end of `reconcile --wait` | 2,235 s (37 min); 2,337 s in the PR #973 session | the 1,920 s estimate is not met, 16 percent above it |
| #965: module run 1 | 13 passed in 4,001 s | met |
| #965: module run 2 (fresh cluster) | 13 passed in 4,205 s | met |
| #965: any pod with a restart, exit 139, or `Fatal Python error` or `Thread 0x` in a log | none in 2 sessions, 42 pod logs, 0 `--previous` logs exist | no crash |
| #965: `segfault` lines in the host kernel log during the sessions | none | no crash |

## The drain (#958)

The call of 2,000 entries was accepted in 18.5 s ([session-1/burst_run.txt](data/session-1/burst_run.txt)), and `reconcile --wait` ended 2,216 s later with `completed: 2000` and every other class 0 ([session-1/burst_reconcile.txt](data/session-1/burst_reconcile.txt)).
From the call to the end of reconcile that is 2,235 s ([session-1/phases.txt](data/session-1/phases.txt): `burst_run_start` to `burst_reconcile_end`).

The pool figures below come from the `task ended` lines of the simulate, compile and aggregate worker logs inside the drain window, committed as [session-1/drain-task-ended.tsv](data/session-1/drain-task-ended.tsv) (columns: time, pool, task seconds, result), because the cluster, and with it Prometheus, was removed at the end of the driver before the series could be queried. They are not the Prometheus series of the PR #973 session, and a 1-minute window of log lines is not the same measure as a Prometheus rate.

| Measure | Value |
| --- | --- |
| Simulate tasks ended in the drain | 2,000 |
| Simulate rate, average over the drain (includes the 66 s before the first simulate task ended and the 150 s after the last, when only the aggregate pool ran) | 0.89 tasks/s |
| Simulate rate over its working time (first to last simulate task, 2,019 s) | 0.99 tasks/s |
| Simulate rate, best 60 s window and best 300 s window | 1.10 and 1.08 tasks/s |
| Simulate rate while compiles still ran (1,450 tasks up to the last compile, 1,568 s) and after (550 tasks in 517 s) | 0.97 and 1.06 tasks/s; mean task 1.04 s and 0.92 s |
| Compile pool tasks ended in the drain | 138, from 14 s to 1,568 s after the call, median 11.3 s, 1,565 s of work in all |
| Simulate tasks of 34.6 s or more | 1 of 2,000 (42.4 s), median task 0.9 s |
| Pods evicted, scratch volume peak of the simulate pod | 0 in 301 samples, 67 MiB |

The 138 compile tasks agree with the 135 builds of the PR #973 session (three more here). The simulate pool, limited to 250m, averaged 0.89 tasks/s over the drain, a little under the 1.04 tasks/s that 1,920 s needs.
The simulate pool was slower while compiles still ran: 1,450 tasks at a mean 1.04 s against 0.92 s for the last 550, which costs about 130 to 140 s over the 1,450 tasks (1,502 s at 0.97 tasks/s against 1,362 s at 1.06 tasks/s is 140 s; leaving out the one 42.4 s task that ran first, whatever the compiles, the mean while compiles ran is 1.01 s and the cost about 130 s). That supports the earlier read's estimate of about 120 s for the duplicate compiles rather than refuting it; the host was shared and not controlled, so it is one measurement, not a proof of cause.
The drain is 100 s shorter than before; host load from other sessions was not controlled, so this is not evidence of a fix.

## The cluster module twice (#965)

| Step | Run 1 | Run 2 |
| --- | --- | --- |
| 1 | 1.1 s | 1.0 s |
| 2 | 21.0 s | 101.2 s |
| 3 | 3.5 s | 3.5 s |
| 4 | 210.4 s | 184.1 s |
| 5 | 18.0 s | 18.1 s |
| 6 | 894.4 s | 1,054.9 s |
| 7 | 343.3 s | 343.2 s |
| 8 | 10.8 s | 10.8 s |
| 9 | 91.8 s | 88.4 s |
| 10 | 417.7 s | 428.1 s |
| 11 | 0.1 s | 0.0 s |
| 12 (`accepted 100000` in 149.2 s and 145.3 s) | 1,799.6 s | 1,781.3 s |
| 13 | 187.3 s | 188.1 s |
| Total | 13 passed, 4,001.27 s | 13 passed, 4,204.85 s |

Step 2 of run 2 took 101 s against 21 s in run 1; this session did not look into why.

Output (one line of the harness, `api: entries_per_s=...`, reads `dispatch: entries_per_s=...` in the committed copies because the secret scanner flags the original): [session-1/out/pytest.txt](data/session-1/out/pytest.txt), [session-2/out/pytest.txt](data/session-2/out/pytest.txt) and the junit files beside them.
Run 1 also ran the aggregate of the 2,000 jobs and the two read passes (2,000 reads at 600 to 700 reads/s, 100,000 reads in 158.6 s, every answer 200: [session-1/read-rate-100k.txt](data/session-1/read-rate-100k.txt)).

## The admission pod

- Restarts: the restart count of every pod was sampled every 30 s from the start of each session. No pod had a restart count above 0 ([session-1/restarts-max-by-pod.tsv](data/session-1/restarts-max-by-pod.tsv), [session-2/restarts-max-by-pod.tsv](data/session-2/restarts-max-by-pod.tsv)); the final pod lists show `RESTARTS 0` everywhere.
- Pod logs: the driver saves, with `--all-containers` and where a previous container existed `--previous`, the log of every pod alive at the end of a session: 21 per session, none previous. The two admission pods replaced at step 5 (the pods that ran 43.2 min and 6.5 min below) have no saved log and were not searched; the restart sampler and the kernel log are the only coverage of them. No log holds `Fatal Python error` or `Thread 0x` ([session-1/fatal-python-search.txt](data/session-1/fatal-python-search.txt), [session-2/fatal-python-search.txt](data/session-2/fatal-python-search.txt)).
- Kernel log: `dmesg` was read before the sessions and after them. The after reading starts at 424,745 s of uptime and the sessions ran from about 459,400 s to 470,770 s, so it covers them whole. It holds no `segfault` and no `cproton_ffi` line ([kernel-log-search.txt](data/kernel-log-search.txt)); the crash of the earlier session is in the before reading and had aged out of the ring by the after reading.
- Nothing was run inside the admission pod, which has a 128 Mi limit.
- The admission pod was replaced twice by the module, at step 5 (`admission_held` holds the intake by scaling it down and up), not by a crash: the new pods are `admission-869ffbcfb5-s96x7` and `admission-77dffc8485-62582`, each sampled for 64.7 min with 0 restarts, after pods that ran 43.2 min (session 1, covering the burst) and 6.5 min (session 2).

Clean time: the two module runs took 66.7 and 70.1 min, 136.8 min together; with the 72 min of the PR #973 session that is 208.8 min of module load without a crash. The crash came once in 64 min; if that rate still held, 208.8 clean minutes would happen with probability exp(-208.8/64), about 3.8 percent. This is evidence, not proof: a rare crash is not shown to be gone by a clean run. The crash itself was never reproduced.

## Not done

- The 1,920 s drain estimate is not met and was not re-measured with the duplicate compiles removed.
- The Prometheus series of the drain were not captured, see above.
- Why step 2 took 101 s in run 2 was not looked into.
- `faulthandler` being armed in the running admission process was not checked (a probe in the pod would risk the 128 Mi limit).

## Data

[data/](data/): per session the phases and timings, the sampler of host memory, load, disk and eviction (`samples.tsv`), restarts, pod lists and events, the pytest output and junit, and the searches ([fatal-python-search.txt](data/session-1/fatal-python-search.txt)); session 1 also holds the burst call, reconcile, aggregate and read figures. The pod logs themselves (about 50 MB per session) were searched and not committed; the drain-window `task ended` lines of the three worker pools are extracted in `session-1/drain-task-ended.tsv`.
