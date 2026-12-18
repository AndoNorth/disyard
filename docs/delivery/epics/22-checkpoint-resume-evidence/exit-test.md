# Exit test record

Run on a clean clone of `main` at c615c6af, on the shared `ci` cluster with observability on (`dsy`, six nodes), by the worker that closed the epic and did not write the lanes.
Steps 2 to 7 ran one after another under `/tmp/dsy-cluster.lock`; the cluster was never rebuilt.
Dates: 11 December.

## Result by step

| # | Step | Result |
| --- | --- | --- |
| 1 | vectors, contracts map, diagrams | pass |
| 2 | `worker_kill` | pass, 730 s |
| 3 | `fail_at_97` | pass, 621 s |
| 4 | `corrupt_head` | pass, 793 s |
| 5 | `format_refused` | pass, 648 s |
| 6 | `compressed_30d` | pass, 2,811 s |
| 7 | `just e2e -k c1` and the long preset | the preset validates and its 45 tests pass. `just e2e -k c1` as written fails at the smoke gate (see below). Run past the gate, C1 passed twice and failed once. |
| 8 | `promtool test rules` | pass |
| 9 | `just pre-pr` and `just ci --checks` | both exit 0 |

## Step 1

Every valid vector exits 0 and every invalid vector exits 1 with a `reason:` line using `--as line` and `--as meta` as the directory names them.
`scripts/check-contracts-map.sh`, `scripts/export-diagrams.sh --check` and `promtool test rules deploy/obs/prometheus/rules/tests/checkpoint.yaml` all exit 0.
The vector outputs are kept with the run; the first lines of the invalid ones:

```
contracts/checkpoint/vectors/line/invalid/bad-line/not-json.json --as line: exit 1 | reason: bad-line: the JSON of a CHECKPOINT line has whitespace
contracts/checkpoint/vectors/line/invalid/bad-line/spaced-json.json --as line: exit 1 | reason: bad-line: the JSON of a CHECKPOINT line has whitespace
contracts/checkpoint/vectors/line/invalid/bad-line/unsorted-keys.json --as line: exit 1 | reason: bad-line: the keys ['sequence', 'progress', 'path', 'sha256',
contracts/checkpoint/vectors/line/invalid/path-not-relative/absolute-path.json --as line: exit 1 | reason: path-not-relative: '/ckpt/state.bin' is not a clean p
contracts/checkpoint/vectors/line/invalid/path-not-relative/parent-segment.json --as line: exit 1 | reason: path-not-relative: '../state.bin' is not a clean pat
contracts/checkpoint/vectors/line/invalid/path-not-relative/stop-marker.json --as line: exit 1 | reason: path-not-relative: '.stop' names a temp file or the sto
```

## Step 2, `worker_kill`

```
scripts/checkpoint-e2e.sh -k worker_kill
job 735f6309-c241-573e-8055-af610315bd4a
killing pod simulate-worker-64f4f98658-hkhx4 hard at heartbeat progress 0.500
job succeeded
first attempt a1 ended timed_out:TIMEOUT_TYPE_HEARTBEAT, last beat {'checkpoint': {'kind': 'checkpoint', 'name': 'checkpoint.json', 'producer': {'attempt': 'r0a1', 'job': '735f6309-c241-573e-8055-af610315bd4a', 'task': 'sim'}, 'sha256': 'f2f6ed71bf22864809c5db321e8542fec5d3718aa1b81bfe34c50c6007bfecf2', 'size': 495, 'uri': 's3://dsy-checkpoints/e2e/d3a344d5-f1ac-5c58-962f-0a9aa84d72c7/735f6309-c241-573e-8055-af610315bd4a/0/sim/r0a1/5/checkpoint.json'}, 'progress': 0.5, 'started_at': '2026-12-11T16:25:05.325605Z', 'step': 300, 'steps': 600}
attempt a2 resumed from s3://dsy-checkpoints/e2e/d3a344d5-f1ac-5c58-962f-0a9aa84d72c7/735f6309-c241-573e-8055-af610315bd4a/0/sim/r0a1/5/checkpoint.json
the checkpoint is at progress 0.500
1 task.checkpoint.committed events
progress at the kill 0.500, resumed 0.500
lost 0.000, allowed 0.200
.
1 passed in 730.83s (0:12:10)
```

## Step 3, `fail_at_97`

```
scripts/checkpoint-e2e.sh -k fail_at_97
job 80681a86-d817-5971-8ee3-df8dea6e27d2
job paused
pause reason retries-exhausted
the paused task kept s3://dsy-checkpoints/e2e/de5fc11b-09ef-5376-8feb-6832293d1e2f/80681a86-d817-5971-8ee3-df8dea6e27d2/0/sim/r0a1/58/checkpoint.json at progress 0.967
resumed with the patched bundle
job succeeded
attempt a3 resumed from s3://dsy-checkpoints/e2e/de5fc11b-09ef-5376-8feb-6832293d1e2f/80681a86-d817-5971-8ee3-df8dea6e27d2/0/sim/r0a1/58/checkpoint.json
.
1 passed in 620.69s (0:10:20)
```

## Step 4, `corrupt_head`

```
scripts/checkpoint-e2e.sh -k corrupt_head
job 9372cd62-6581-5ab6-9754-66c5c8193923
killing pod simulate-worker-64f4f98658-mtrts hard at heartbeat progress 0.515
flipped byte 255 of the head s3://dsy-checkpoints/e2e/c3474ab6-c0db-5fa8-842a-b5c2e849bb12/9372cd62-6581-5ab6-9754-66c5c8193923/0/sim/r0a3/1/checkpoint.json
job succeeded
attempt a5 after it resumed from s3://dsy-checkpoints/e2e/c3474ab6-c0db-5fa8-842a-b5c2e849bb12/9372cd62-6581-5ab6-9754-66c5c8193923/0/sim/r0a2/3/checkpoint.json
fallbacks to previous 2 -> 3
.
1 passed in 792.61s (0:13:12)
```

## Step 5, `format_refused`

```
scripts/checkpoint-e2e.sh -k format_refused
job 3098a6d5-f3c5-5588-831d-0c99d84fa302
paused with s3://dsy-checkpoints/e2e/fc14ef33-cee7-5e08-bae7-613c4abe51ed/3098a6d5-f3c5-5588-831d-0c99d84fa302/0/sim/r0a1/3/checkpoint.json after 1 attempts
job paused, last refusal CHECKPOINT_FORMAT_UNREADABLE
pause reason checkpoint-format-unreadable
the refused resume ran failed:checkpoint_format_unreadable
job succeeded
.
1 passed in 648.03s (0:10:48)
```

## Step 6, `compressed_30d`

The daily kill lines are trimmed to the first and last two.

```
scripts/checkpoint-e2e.sh -k compressed_30d
job 55e9ac48-6fdd-55ce-bb02-b8564f3519c1
day 1: killing pod simulate-worker-64f4f98658-w8df5 gracefully at progress 0.041
day 2: killing pod simulate-worker-64f4f98658-jkxbb gracefully at progress 0.073
...
day 27: killing pod simulate-worker-64f4f98658-k6nq6 gracefully at progress 0.907
day 28: killing pod simulate-worker-64f4f98658-lzfr4 gracefully at progress 0.940
day 29: killing pod simulate-worker-64f4f98658-qvjf8 hard at progress 0.974
job succeeded after 2806 s, 29 kills, 3 hard
121 attempts, 120 resumed from a checkpoint
history 1865 events of 10000
digest 1423ca3de08368e0
.
1 passed in 2811.77s (0:46:51)
```

## Step 7, C1 and the preset

`just e2e -k c1` stops at the smoke gate, twice:

```
scripts/e2e.sh -k c1
FAIL cluster-verify drift over the budget on: obs; infra 2481m/2780m 5006Mi/5386Mi; obs 791m/790m 3062Mi/3058Mi
```

The obs node's pods and kindnet request exactly the 790m and 3,058 Mi budget, and the node-reader DaemonSet adds 1m and 4 Mi.
Run past the gate with `pytest packages/acceptance/tests/e2e -k c1` under the lock, three times: 215 s failed with `paused with no checkpoint row on sim` (the job then resumed and succeeded), 136 s and 140 s passed with 2 tests each.
`just load-test validate packages/loadgen/src/dsy_loadgen/presets/long.yaml` prints `ok:` and exits 0, and `pytest packages/loadgen/tests/presets` shows 45 passed.

## Step 9

`just pre-pr` and `just ci --checks` exit 0 on the export. The export equals `main`, so `pre-pr` selects no tests (`== unit tests: none`, `== integration tests: none`).

## Reruns of steps 6 and 7, 18 December

Both ran on the `ci` preset with observability on, from the branch that adds the loss and cap assertions to `compressed_30d`.
Step 6 passed with those assertions: see [e3-compressed-run.md](e3-compressed-run.md).
Step 7 passed: `nix develop -c just e2e -k c1` printed `smoke ci: 11 ok, 0 failed, 0 skipped, 71 s`, `ok C1 2 checks, 177 s` and `e2e ci: 1 ok, 0 failed, 0 skipped, 177 s`, so the node-reader budget drift (DISY-30) no longer stops the gate, and C1 passed with the checkpoint row present (DISY-31).
