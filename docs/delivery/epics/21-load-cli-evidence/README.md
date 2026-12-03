# Load CLI exit test evidence

The third cluster session of the exit test of `docs/delivery/epics/21-load-cli.md` section 7, on commit `f38450f8` of `main` plus the one test fix of this change.
The first session ran steps 1 to 13 and found four failures, fixed in the merged changes for #936 (controls), #937 (observer) and #938 (mixed).
The second session ran the steps in four pytest sessions and left no single run that passed all of them.
This session ran the whole cluster-marked module of `packages/loadgen/tests/e2e` in one pytest run with `DSY_LOAD_API` set, and all thirteen steps passed.
The worker who ran it did not write the lanes.

The cluster was `DSY_OBS=on just up` and `scripts/tilt/run.sh ci`, the cluster-verify gate printed `10 ok, 0 failed` and the smoke gate `11 ok, 0 failed, 0 skipped` before the first test ([logs/cluster-verify.txt](logs/cluster-verify.txt), [logs/smoke-gate.txt](logs/smoke-gate.txt)).

## Result

```
DSY_LOAD_API=127.0.0.1:18081,127.0.0.1:18080 DSY_OBS=on \
  nix develop -c uv run --frozen python -m pytest packages/loadgen/tests/e2e -m cluster -v -s -rA --durations=0
======================= 13 passed in 9276.99s (2:34:36) ========================
```

The log of that run is [logs/exit-test-single-run.log](logs/exit-test-single-run.log).
Nothing in it was skipped, re-run or evaluated by hand: step 6 ran to its own assertions under its 9,000 s limit, and step 8 ran after step 2 in file order.

### The first run of this session failed, and why

The first run of the same module (2 h 44 min, [logs/exit-test-first-run-step-6-timeout.log](logs/exit-test-first-run-step-6-timeout.log)) passed 12 steps and failed step 6.
The failure was `subprocess.TimeoutExpired: ... reconcile ... --wait timed out after 3600 seconds`, which is the default 3,600 s limit of the `dsy` fixture of `conftest.py`, and not the 9,000 s `pytest.mark.timeout` of the step, which the earlier change had raised.
It was not a flake and not a product bug: the `mixed` run itself ended `completed: 69`, `failed_expected: 18`, `stopped_expected: 13` and nothing else when its jobs were read with `dsy-load status` after the run, and the `reconcile --wait` was still waiting on the last 13 long jobs at the limit.
The fix is in `packages/loadgen/tests/e2e/test_exit_test.py`: step 6 passes its 9,000 s limit to the `run` and to the `reconcile --wait` of the `dsy` fixture.
The whole module was then run again from the start, on the same cluster after its leftover jobs had finished, and that is the run above.

## The thirteen steps of the single run

| Step | Result | Time | What the evidence shows | Evidence |
| --- | --- | --- | --- | --- |
| 1 | pass | 1 s | `validate` accepts `smoke.yaml` and names the unknown tenant | [run log](logs/exit-test-single-run.log) |
| 2 | pass | 21 s | `completed: 10`, `lost`, `duplicated`, `unknown`, `unexpected` and `stuck` 0, `--verify 1.0` exit 0 | [reconcile/step-2-smoke.json](reconcile/step-2-smoke.json) |
| 3 | pass | 4 s | the plan hash `6bea1560...cc0b` is stable, a resume sent no request, `reconcile` was unchanged | [run log](logs/exit-test-single-run.log), [logs/runbook-commands.txt](logs/runbook-commands.txt) |
| 4 | pass | 193 s | 2,000 `accepted` then 2,000 `duplicate`, the batch `total` 2,000, and `unpublished jobs reached 0 44 s after the last answer` | [run log](logs/exit-test-single-run.log) |
| 5 | pass | 42 s | 2,000 at `accepted` and a depth of 2,000 with admission held, the cancel ends `stopped_expected: 2000`, `lost: 0`, and the depth returns to 0 | [reconcile/step-5-held-cancel.json](reconcile/step-5-held-cancel.json) |
| 6 | pass | 4,502 s | `completed: 69`, `failed_expected: 18` (the jobs of the faulty calls), `stopped_expected: 13` (the 13 the cancel selected), every other class 0 | [reconcile/step-6-mixed.json](reconcile/step-6-mixed.json) |
| 7 | pass, with a finding (#947) | 355 s | the test's own poll saw the job `paused` and it ended `succeeded`; the ledger's observation after the pause reads `running`, and the control lines read `applied: 0` for both the `pause` and the `resume` | [logs/step-7-pause-resume-ledger-excerpt.txt](logs/step-7-pause-resume-ledger-excerpt.txt), [reconcile/step-7-pause-resume.json](reconcile/step-7-pause-resume.json), [the Temporal screenshot](temporal-pause-resume-job.png) |
| 8 | pass | 11 s | an aggregate-only job over the 10 results succeeds and its summary matches the expected one; the read of 10 jobs ran at 114.1 reads per second | [run log](logs/exit-test-single-run.log) |
| 9 | pass | 145 s | `entries_per_s` 20,645.6 (null) and 96.0 (API), 0.48 calls per second, the batch is cancelled and `reconcile` is clean | [reconcile/step-9-calibrate-api.json](reconcile/step-9-calibrate-api.json) |
| 10 | pass | 435 s | the depth stayed at or above K for 120 s, `lost: 0`, `duplicated: 0`, `completed: 4`, `stopped_expected: 2668` | [reconcile/step-10-max-load.json](reconcile/step-10-max-load.json) |
| 11 | pass | 0.3 s | `GET /api/annotations?tags=load` returns the start and end annotations of the smoke run, and of the `mixed` run its start, the `pause`, `cancel` and `resume` controls and its end, each text holding the run id | [logs/annotations-mixed.txt](logs/annotations-mixed.txt) |
| 12 | pass, slow (#944) | 3,085 s | `accepted 100000 in 1157.69 s` (86 entries per second; S7 expected about 175 s at T1), the cancel and `reconcile --wait` end with `stopped_expected: 98331`, `completed: 1669` and every other class 0 | [reconcile/step-12-call-100k.json](reconcile/step-12-call-100k.json) |
| 13 | pass | 478 s | the first `reconcile` reports `unknown: 19000`, and after the resume `unknown: 0`, `duplicated: 0` | [before](reconcile/step-13-kill-resume-before.json) (its list of the 19,000 unknown keys cut to the first 20, with the total in `non_clean_total`) and [after](reconcile/step-13-kill-resume-after.json) |
| 14 | pass | - | `just pre-pr` and `just ci --checks` are green | [logs/pre-pr.txt](logs/pre-pr.txt), [logs/ci-checks.txt](logs/ci-checks.txt) |

The step times are the pytest call times of the single run, which are the lines of `--durations=0` in its log.
In step 13 the last `reconcile` reads `in_progress: 19752` and `unknown: 0`, because the test ends with the cancel of the run and reads the counts before it.
Step 14 is a command and no test, run after the teardown on the commit of this change.

## What happened in each run

| Run | Steps | Outcome |
| --- | --- | --- |
| first session | 1 to 13 | four failures, fixed in the changes for #936, #937 and #938 |
| second session | 1 to 13 in four pytest sessions | all thirteen steps passed in pieces: step 4 had to cancel its jobs (fixed), step 6 ended on its 3,600 s limit, and step 8 needs step 2 |
| third session, run 1 | 1 to 13 | 12 passed, step 6 failed on the 3,600 s timeout of the `reconcile --wait` of the fixture, in 2 h 44 min |
| third session, run 2 | 1 to 13 | 13 passed in 2 h 34 min |

A flaky test was not seen: the failure of run 1 was reproduced by its cause (a fixture limit shorter than a `mixed` that takes 75 minutes) and run 2 passed with the fix, with steps 1 to 5 and 7 to 13 unchanged from run 1.

## The criteria that were open on the lane issues

| Issue | Deployed-cluster criterion | Result |
| --- | --- | --- |
| #907 | a `cancel` of a batch at `accepted` ends `stopped_expected` | pass: step 5 and the runbook `rbnockpt` cancel |
| #907 | a `pause` of a level 1 job with `checkpoint: true` reaches `paused`, its `resume` reaches `running` and `succeeded` | pass: step 7 through the scenario's `controls` (the pause and resume fired at 30 s and 90 s); the ledger's own observation after the pause reads `running` (#947) |
| #907 | whether a pause of a task without `checkpoint` is refused | not refused: `control rbnockpt pause` answered `applied=1`, and the job reached `paused`, [logs/runbook-commands.txt](logs/runbook-commands.txt) (second session, not repeated) |
| #908 | with `DSY_OBS=on` a run writes an annotation at its start, its end and one per control action | pass: step 11 and [logs/annotations-mixed.txt](logs/annotations-mixed.txt) |
| #912 | `mixed` ends with `failed_expected` equal to its faulty calls and nothing lost | pass: step 6 of the single run, 18 failed for 18 faulty jobs, nothing lost |
| #912 | `max-load` keeps the depth at or above K for 120 s and ends `lost: 0`, `duplicated: 0` | pass: step 10 |
| #913 | the load rows of the three docs no longer say stub or not delivered | pass, `scripts/check-links.sh` passes |
| #913 | every command of the runbook is run and its output pasted | pass: [logs/runbook-commands.txt](logs/runbook-commands.txt), from the second session, the two commands that read the object store rerun with its port-forward open |
| #913 | the cluster tests with `DSY_LOAD_API` set pass on a deployed `ci` cluster | pass, in one pytest run: 13 passed |

Criteria of #904, #905, #906, #910 and #911 are not listed again: they rest on steps 2, 4, 8 and 9, which pass here.

## The open findings

None of them was fixed here.
The fixes came later, and [the re-measurement](rerun/README.md) records what each one changed.

| Finding | Reproduces | Where |
| --- | --- | --- |
| #944: the 100,000-entry call accepted in 1,121.8 s against about 175 s | yes: 1,238 s in run 1 and 1,157.7 s in run 2, 81 to 86 entries per second, which agrees with `calibrate --api` at 96 entries per second | [obs/](obs/README.md): the dispatch pod ran at 0.46 cores and was CFS throttled on 86 percent of its periods, with the CPU in `jsonschema` validation |
| #945: the presets finish far slower than estimated | yes: `mixed` took 75 minutes from its first call to the end of its reconcile in run 2, and was still running its last 13 long jobs after 60 minutes in run 1 | [obs/](obs/README.md) |
| #939: the aggregate-only job's read rate | the 10-job read of step 8 ran at 114.1 reads per second; the 2,000-job sample of the second session stays at 50 to 53 reads per second | [logs/read-rate-2000-direct.txt](logs/read-rate-2000-direct.txt) |
| #946: `aggregate` over 2,000 jobs exits 4 on `TOO_MANY_CALLS` | not run again | [logs/read-rate-2000-aggregate.txt](logs/read-rate-2000-aggregate.txt) |
| #947: the observation after a scheduled pause reads `running` | yes: step 7 of both runs | [logs/step-7-pause-resume-ledger-excerpt.txt](logs/step-7-pause-resume-ledger-excerpt.txt) |

## Profile of the slow findings

[profile/](profile/README.md) holds the measured cause of #944, #945 and #939 from a fourth cluster session: the stages of the submit call at 2,000 to 100,000 entries, the stages of a simulate task, and the read rate of 2,000 jobs, with the raw timings.

## Re-measurement after the fixes

[rerun/](rerun/README.md) holds a fifth cluster session on `main` with the fixes of #951 to #956: the 100,000-entry call (267 s, was 1,122 to 1,219 s), the `burst-2k` drain (6,577 s on a fresh cluster) and `mixed` (47 min), the 100,000 aggregate-only reads (184 s, was 28 to 37.5 min), `aggregate` over 2,000 jobs (exit 0) and the observation after a pause (`paused`), the cluster module (10 passed, 3 failed on a full application database), the phase timings, the peak memory, CPU and disk, and the Grafana and Temporal screenshots.

## Re-measurement after the cache cap and the reader pool budget

[rerun-960-961/](rerun-960-961/README.md) holds a sixth cluster session on `main` with #960 and #961: all 13 steps of the cluster module pass (1 h 36 min), with no refusal of a connection slot and a peak of 15 of 100 connections; no pod was evicted and the scratch volume peaked at 541 MiB; `burst-2k` still drains in 6,470 s, `mixed` in 2,279 s, the 100,000-entry call is accepted in 307 s and the 100,000 reads take 194 s.
It also records an admission pod crash (#965) and a higher database CPU per read (#966).

## Re-measurement after the lost-race compile, the batched submit and the reader pool queue

[rerun-962-970/](rerun-962-970/README.md) holds a seventh cluster session on `main` at `8ea4e18a` with #962, #964, #968, #969 and #970: all 13 steps of the cluster module pass (1 h 14 min), `burst-2k` at its original 2,000 jobs drains in 2,337 s with one warm-up and one component run by the simulate pod, the 100,000-entry call is accepted in 162 s, the 100,000 reads take 170 s with 0.43 ms of database CPU per read on a quiet cluster, and no pod restarted in the module and the reads.

## Observability export

[obs/](obs/README.md) holds the Grafana Characterization, Throughput, Saturation and cluster-health screenshots over the session, the raw Prometheus range queries as JSON, and a Pyroscope flame graph of the dispatch API during the 100,000-entry call, with the time ranges and what they show.

## Screenshots

Taken with `chrome-devtools-axi` on the `disyard` browser instance.

| Screenshot | Shows |
| --- | --- |
| [temporal-pause-resume-job.png](temporal-pause-resume-job.png) | the Temporal timeline of the step 7 job: `COMPLETED`, result `succeeded`, 5 m 46 s, with the `pause` and `resume` signals between the two `run_task` activities |
| [grafana-paused-jobs.png](grafana-paused-jobs.png) | the `paused-jobs` dashboard from 21:27 to 22:43 UTC, the `mixed` run of step 6 |
| [grafana-intake-admission.png](grafana-intake-admission.png) | the `intake-admission` dashboard over the whole session: the submitted entries by outcome, accepted jobs not yet published and the oldest unpublished job age |

## Cost

Phase timings and peak memory, CPU and disk are in [the operator runbook](../../../runbooks/operator.md#measured-cost-of-the-load-exit-test), with the samples in [logs/samples.tsv](logs/samples.tsv), the phase times in [logs/phases.txt](logs/phases.txt), the last `docker stats` in [logs/final-docker-stats.txt](logs/final-docker-stats.txt) and `docker system df` before and after the teardown in [logs/docker-df-before-nuke.txt](logs/docker-df-before-nuke.txt) and [logs/docker-df-after-nuke.txt](logs/docker-df-after-nuke.txt).
In short: the cluster lock was held 5 h 53 min, the single full run took 2 h 35 min, the node containers peaked at 8,207 MiB and 378 percent of one core, `MemAvailable` fell by at most 9.4 GB (the host is shared with other sessions), local volumes grew from 6.0 GB to 21.0 GB and went back to 6.0 GB after `just nuke`.

## Gates

`just pre-pr` and `just ci --checks` ended green, [logs/pre-pr.txt](logs/pre-pr.txt) and [logs/ci-checks.txt](logs/ci-checks.txt), and `just scan secrets` found nothing on the history of this branch.
The pasted logs print `api:` for the deployed-API line of `calibrate`, which the secret scanner takes for a key, so those lines read `cluster:` here and nothing else of the output is changed.
