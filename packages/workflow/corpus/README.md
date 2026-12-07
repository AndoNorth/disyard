# JobWorkflow replay corpus

Recorded histories of `JobWorkflow`, one per behaviour, which every change to the workflow must still replay.
The file format, the runner and the retirement of a release are those of the [`dsy_temporal` replay corpus](../../temporal/README.md#replay-corpus).
`owners.yaml` maps the workflow type to the epic that owns these histories.

## The gate

`tests/replay/test_replay.py` replays every history here with `dsy_temporal.corpus.replay_corpus([JobWorkflow], root)`.
It needs no container, so it runs in `just test` and in CI.
It also checks from the committed files that each history holds the behaviour it was recorded for, and `test_replay_detects_reordered_activity` shows that a changed workflow fails the replay while a build that only delegates passes it.

```sh
nix develop -c uv run --frozen pytest packages/temporal packages/workflow -v -k replay
```

| History | Releases | Behaviour |
| --- | --- | --- |
| `plain.json` | `v1`, `v2`, `v3`, `v4` | a compile, two simulate tasks and an aggregate, each succeeding at its first attempt |
| `retry.json` | `v1`, `v2`, `v3`, `v4` | a simulate task that times out once and succeeds at its second attempt from the guest budget |
| `cache-hit.json` | `v1`, `v2`, `v3`, `v4` | a second job whose compile is skipped on the cache entry the first job recorded |
| `compile-recheck.json` | `v2` | two compiles of one bundle that miss the cache together, the first cancelled while it builds and skipped on the entry the other recorded; not recorded from `v3`, where the claim holds the second compile |
| `compile-claim.json` | `v3`, `v4` | two compiles of one bundle, the first taking the claim and building, the second finding the key held, waiting and asking again, and skipped on the entry the first recorded |
| `partial-aggregate.json` | `v1`, `v2`, `v3`, `v4` | an `allow_partial` aggregate over one failed input, ending the job `partial` |
| `cancel.json` | `v1`, `v2`, `v3`, `v4` | a `cancel` signal while a task runs, ending the job `cancelled` |
| `pause-resume.json` | `v1`, `v2`, `v3`, `v4` | a checkpointed task that exhausts its budget, a pause, and a `resume` that runs it to success |
| `segments.json` | `v4` | a checkpointed simulate task of 18 simulated hours run as three segments, each after the first from the checkpoint the previous one uploaded |
| `format-refusal.json` | `v4` | a resume refused for a checkpoint format the patched module cannot read, the job paused again with its reason, and the next resume running to success |
| `checkpoint-fallback.json` | `v4` | both checkpoints of a task corrupt: a resume falls back to the previous checkpoint and then to the start of the task, the job pauses with `checkpoint-lost`, and a resume runs to success |
| `pause-expired.json` | `v4` | a job paused with no resume, ending `failed` with `pause-expired` once its pause limit passed; recorded on a day of 4 seconds, since replay compares commands and not timer lengths |

`v2` was recorded on the build whose compiles look the cache up again while they wait on their pool or run, so its histories of a compile that ran carry the `compile-cache-recheck` patch marker, and `v1`'s replay without those lookups.
`v3` was recorded on the build whose compiles claim their cache key before an attempt, so its histories of a compile carry the `compile-cache-claim` patch marker and a `cache_claim` activity in place of the `cache_lookup` before the attempt, and the histories of `v1` and `v2` replay with the lookup.

`v4` was recorded on the build whose paused jobs wait on timers for the half and the end of their pause limit, so its histories of a pause carry the `pause-limit` patch marker and a timer, and the histories of `v1` to `v3` replay with the wait that has no timer.

## Recording a release

```sh
nix develop -c uv run --frozen python packages/workflow/tests/replay/record.py <release>
```

The recorder runs each behaviour on one dev server through `dsy_itest`, with `StaticPlacer`, `FakeControl` and a `FakePool` per pool.
Its workers poll the queues the service polls, the workflow worker under worker versioning, and its client carries the tracing interceptor as the service's does.
The build label of `dsy_temporal.corpus` names the recording build, and a fixed identity and empty failure stack traces keep host names, process ids and local paths out of the files.
It refuses a release directory that exists, since the corpus only grows.

## Rules for changing the workflow

The workflow is `dsy_workflow.job` and every module it runs inside a workflow, such as `taskpath`, `ready`, `result`, `budgets` and `aggregate`.

1. A change to the workflow passes the gate as it is, or it is guarded.
2. A change to the commands a recorded history expects goes behind `workflow.patched("<change>")` and keeps the old branch for histories without the marker.
   Such a change adds, removes, reorders or renames an activity, a local activity or a timer, or changes when the workflow completes.
3. Replay compares the commands of the workflow with the history, and not their arguments, task queues or the job's result, so a change of those alone passes the gate and is reviewed for what a running job would see.
4. A failing replay is never fixed by editing, re-recording or deleting a history.
5. A history is never edited by hand, and a release is never recorded again.
   A behaviour that the corpus lacks is recorded as a new release beside the old ones, and its histories are added to `RECORDED` in the test.
6. A `patched` branch is removed, through `workflow.deprecate_patch` first, only once the release whose histories need it is retired.

Every job is pinned to the build that started it, so a new build meets an open job only when `dsy_workflow.versioning.move` puts it on a fixed build.
That build replays the whole history, and the move reverts when it cannot, so these rules are what keeps a fix able to land on a running job.
