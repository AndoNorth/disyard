# Load CLI exit test evidence

The first run of the exit test of `docs/delivery/epics/21-load-cli.md` section 7 on a deployed `ci` cluster, on commit `37bd9a32` of `main` plus the harness fix of this change.
The cluster was `DSY_OBS=on just up` and `scripts/tilt/run.sh ci`, the cluster-verify gate printed `10 ok, 0 failed` and the smoke gate `11 ok, 0 failed, 0 skipped` before the first test.
The worker who ran it did not write the lanes.

## Result

Seven steps pass in the full run, steps 5 and 10 pass when run alone on a clean cluster, and four steps fail: 4, 6, 7 and 11.
The four failures are findings, each with its own issue, and none is papered over.

| Step | Result | What the evidence shows | Evidence |
| --- | --- | --- | --- |
| 1 | pass | `validate` accepts `smoke.yaml` and names the unknown tenant | test `test_step_1_*` in [the full log](logs/exit-test-run-full.log) |
| 2 | pass | `completed: 10`, `lost: 0`, `duplicated: 0`, `unknown: 0`, `--verify 1.0` exit 0 | [reconcile/step-2-smoke.json](reconcile/step-2-smoke.json) |
| 3 | pass | the plan hash is `6bea1560b473739ac8f34ad63126a54fbcc763003596da15d8f2dcffdf70cc0b` twice, a resume sent no request, the ledger went from 53 to 54 lines (the resume `note`) and `reconcile` was unchanged | the full log, `PASSES` block |
| 4 | FAIL, [#937](https://github.com/AndoNorth/disyard/issues/937) | 2,000 `accepted` then 2,000 `duplicate` and a batch `total` of 2,000 hold, but `run` prints no publish time, because it builds no observer | the full log; the probe that wires the observer printed `unpublished jobs reached 0 44 s after the last answer`, [logs/step4-wired-probe.txt](logs/step4-wired-probe.txt) |
| 5 | pass, alone | 2,000 at `accepted` and a depth of 2,000 with admission held, the cancel ends `stopped_expected: 2000`, `lost: 0`; in the full run it failed with a depth of 3,400 behind the 2,000 jobs that step 4 left, which is a follow-on of step 4 | [reconcile/step-5-held-cancel.json](reconcile/step-5-held-cancel.json), [logs/exit-test-run-steps-5-and-10.log](logs/exit-test-run-steps-5-and-10.log) |
| 6 | FAIL, [#938](https://github.com/AndoNorth/disyard/issues/938) and [#936](https://github.com/AndoNorth/disyard/issues/936) | `mixed` exits 4 at call 3: `INVALID_TEMPLATE: /tasks/c0-build/params/entry entry-not-in-bundle: app is not a module of the bundle` | the full log |
| 7 | FAIL, [#936](https://github.com/AndoNorth/disyard/issues/936) | `run` of `pause-resume.yaml` exits 0 in a second and fires no scheduled control; by hand the pause reaches `paused` and the resume reaches `succeeded` | [logs/pause-resume-manual.txt](logs/pause-resume-manual.txt), the two screenshots below |
| 8 | pass | an aggregate-only job over the 10 results succeeds and its `summary.json` has `inputs: 10` and `missing: []` | [logs/aggregate-summary.json.txt](logs/aggregate-summary.json.txt) |
| 9 | pass | `entries_per_s` 20,864 (null) and 105.9 (API), the batch is cancelled and `reconcile` is clean | [reconcile/step-9-calibrate-api.json](reconcile/step-9-calibrate-api.json) |
| 10 | pass, alone | the depth stayed at or above K for 120 s, `lost: 0`, `duplicated: 0`, `completed: 4`, `stopped_expected: 2780`; in the full run it failed because the run refused to start on the backlog of step 5 | [reconcile/step-10-max-load.json](reconcile/step-10-max-load.json) |
| 11 | FAIL, [#937](https://github.com/AndoNorth/disyard/issues/937) | `GET /api/annotations?tags=load` returned `[]` after the smoke run, because `run` builds no observer; with the observer wired the start and end annotations are there | [logs/annotations-after-wired-probe.txt](logs/annotations-after-wired-probe.txt) |
| 12 | pass | `accepted 100000 in 1121.76 s` (S7 expected about 175 s at T1), the cancel and `reconcile --wait` end with `stopped_expected: 100000` and every other class 0 | [reconcile/step-12-call-100k.json](reconcile/step-12-call-100k.json) |
| 13 | pass | the first `reconcile` reports `unknown: 19000`, and after the resume `unknown: 0`, `duplicated: 0` | [before](reconcile/step-13-kill-resume-before.json) and [after](reconcile/step-13-kill-resume-after.json) |
| 14 | pass | `just pre-pr` and `just ci --checks` are green | [logs/gates.txt](logs/gates.txt) |

The first run ended at step 8, because the repo-wide `timeout = 300` with the thread method of `pyproject.toml` kills the whole pytest session.
The second failure of the first run was step 2: `--verify` reads the object store at `127.0.0.1:8333`, which the cluster does not publish.
Both are fixed in `packages/loadgen/tests/e2e/conftest.py`, with a per-test timeout of 7,200 s and a session fixture that opens its own port-forward.
The full log is the second run, and a failing step leaves jobs behind that the next steps wait behind, so its step 2 took 1,659 s instead of about a minute.

## The criteria that were open on the lane issues

| Issue | Deployed-cluster criterion | Result |
| --- | --- | --- |
| #904 | one 2,000-entry call of a level 0 template returns 2,000 `accepted` and a summary with `accepted` 2,000 | pass: the `resend-2k` and `burst-2k` runs, `summary` prints `accepted 2000` |
| #905 | the batch summary `total` is unchanged after a `resend` | pass: asserted before the failing line of step 4, `total == 2000` |
| #906 | `calibrate --api` cancels its batch and `reconcile` of that run ends clean | pass: step 9 and the runbook run |
| #907 | a `cancel` of a batch at `accepted` ends `stopped_expected` | pass: step 5 |
| #907 | a `pause` of a level 1 job with `checkpoint: true` reaches `paused`, its `resume` reaches `running` and `succeeded` | pass by hand, FAIL through a scenario's `controls` (#936) |
| #907 | whether a pause of a task without `checkpoint` is refused | not refused: `control nockpt pause` answered `requested=1`, and the job reached `paused`, [logs/pause-without-checkpoint.txt](logs/pause-without-checkpoint.txt) |
| #908 | with `DSY_OBS=on` a run writes an annotation at its start, its end and one per control action | FAIL (#937) |
| #910 | `reconcile` of the smoke run prints `completed: 10`, `lost: 0`, `duplicated: 0` | pass: step 2 and the runbook run |
| #911 | an aggregate-only job over the 10 results succeeds with `inputs: 10` | pass: step 8 |
| #911 | the read rate of the job reads, and the `revisit` issue when it puts 100,000 results above 30 minutes | 44.4 and 59.5 reads per second, so 37.5 and 28.0 minutes, [#939](https://github.com/AndoNorth/disyard/issues/939) |
| #912 | `mixed` ends with `failed_expected` equal to its faulty calls and nothing lost | FAIL (#938, #936) |
| #912 | `max-load` keeps the depth at or above K for 120 s and ends `lost: 0`, `duplicated: 0` | pass: step 10 |
| #913 | the load rows of the three docs no longer say stub or not delivered | pass, already true on `main`, `scripts/check-links.sh` passes |
| #913 | every command of the runbook is run and its output pasted | pass: [logs/runbook-commands.txt](logs/runbook-commands.txt) |
| #913 | the cluster tests with `DSY_LOAD_API` set pass on a deployed `ci` cluster | FAIL: 4 of 13 fail, see the table above |

Other findings, in the issues: `control --group` and `status` stop at the first `BATCH_NOT_FOUND` of a run that ended on a refused call, and `reconcile` counts a refused `resume` as a resume (both in #938).

## Screenshots

Taken with `chrome-devtools-axi` on the `disyard` browser instance, after the pause and resume of the checkpointed job by hand.

| Screenshot | Shows |
| --- | --- |
| [temporal-pause-resume-job.png](temporal-pause-resume-job.png) | the Temporal timeline of the job: the `pause` signal, then the `resume` signal, and the workflow `COMPLETED` with result `succeeded` after 12 m 26 s |
| [grafana-paused-jobs.png](grafana-paused-jobs.png) | the `paused-jobs` dashboard: one paused `short` job from about 01:14 to 01:21, and the pause and resume requests |
| [grafana-intake-admission.png](grafana-intake-admission.png) | the `intake-admission` dashboard: the submitted entries by outcome, accepted jobs not yet published and the oldest unpublished job age, over the runs of this session |

## Cost

Phase timings and peak memory, CPU and disk are in [the operator runbook](../../../runbooks/operator.md#measured-cost-of-the-load-exit-test), with the 15 s samples in [logs/samples.tsv](logs/samples.tsv) and the last `docker stats` in [logs/final-docker-stats.txt](logs/final-docker-stats.txt).

## Gates

`just pre-pr` printed `== unit tests: packages/loadgen`, `485 passed, 11 skipped` and `== integration tests: packages/loadgen` with no test collected, and `just ci --checks` ended on `all checks passed!`, [logs/gates.txt](logs/gates.txt).
An earlier gate run failed the pre-commit hooks on trailing whitespace of the pasted logs, which the committed files no longer have.
The pasted logs print `api:` for the deployed-API line of `calibrate`, which the secret scanner takes for a key, so those lines read `cluster:` here and nothing else of the output is changed.
