# The test ladder

The levels of testing, the rules that keep each behaviour at one level, the recipe and budget of each level, and the order in which they gate each other.
The ladder is owned by epic #17.
Levels 1 to 4 and the seam level 3a are delivered, and so are the tools of levels 5 to 8; the load, performance and soak runs are recorded as they are made, see the reports in `docs/characterization/`.
Level 4 was proven on a fresh cluster in the exit test of pass 2, see the closure in [the epic](delivery/epics/17-acceptance-smoke.md#10-pass-2-closure).

Which check to run for a change is in the [validation matrix](runbooks/validation-matrix.md).
The cluster rules are in the [operator runbook](runbooks/operator.md).

## The levels

| Level | What it proves | Owner | When it runs | Entry and budget | State |
| --- | --- | --- | --- | --- | --- |
| 1 Unit | One function or module in isolation, with no network and no containers | Each epic, for its own code | Every change, locally and in CI | `just test` | delivered |
| 2 Integration | One component against its real dependencies, without the whole cluster: Postgres, RabbitMQ, Temporal, the object store, the real compile toolchain | Each epic, for its own component | Every change in CI, and locally for one domain | `just itest [domain]` | delivered |
| 3 Smoke | After a deploy every layer answers and one level 0 job produces the known answer | Epic #17 owns the suite, and the cluster epic owns `just cluster-verify` as its infrastructure half | After every `just up` and deploy, and first in every higher level | `just smoke`, 300 s budget | delivered |
| 3a Seam smoke (tier T1) | Every service boots and drains on the shared start-up code, and a new workflow module is added without a core edit | Epic #19 | After every change to a service entrypoint, to `dsy_servicekit`, to `dsy_workflow.service` or to a module, and before `just smoke` | `just seam`, 2 minutes, measured at 80 s, containers and no cluster | delivered |
| 4 End to end | The platform works on public surfaces: a level 1 job with several result blocks, the native aggregate, observability, and one canonical case of each negative and control behaviour | Epic #17, pass 2 | Nightly or locally, and before the proof of concept is called done | `just e2e`, 600 s budget, measured at 174 s of scenarios on a warm deploy and 319 s on a fresh one, plus the smoke gate | delivered |
| 5 Failure and recovery | The guarantees hold under injected failures | Epics #15 and #18, with the [failure drills](runbooks/drills/README.md) for the observable half | On demand | `just failures` and the drills | delivered |
| 6 Load | Behaviour at saturation: caps hold, no job is lost or duplicated | #14 provides the tool and #16 owns the runs | Before the soak, on a host sized for it | `just load-test`, hours, see the [load test runbook](runbooks/load-test.md) | tool delivered by #14, the runs are #16's |
| 7 Performance | Numbers: throughput, latency, compile cost | #16 | On demand | `just characterize`, hours | points delivered, reports in `docs/characterization/` |
| 8 Soak | Durability and correctness over days | #16 | A weekend run | `just soak shakedown`, `rehearsal` (6 hours) or `run` (72 hours), see [the soak runbook](runbooks/soak.md) | tool delivered; the first 72 hour run is in the [soak result](characterization/soak-2026-12-20.md), which failed four criteria (C2, C5, C10, C13) |

Each budget is enforced by a timer in the recipe, so a slow level fails loudly and is not skipped.
A time in the levels table is a budget, and a measured one is in [Tiers](#tiers) and [Measured](#measured).

## Tiers

A tier is a pytest marker expression, written once in `scripts/lib/tiers.sh`.
`scripts/tiers.test.sh` fails when a registered marker has no row there, so this table has a row for every tier of the file.
A tier name is the `--tier <name>` flag of `scripts/test.sh` and `scripts/itest.sh`, and an unknown name exits 2.

| Tier | Collected | Entry | Ladder level |
| --- | --- | --- | --- |
| `unit` | 4,023 | `just test`, `scripts/test.sh` | 1 |
| `integration` | 820, of which 282 carry `pair` | `just itest [domain]`, `scripts/itest.sh` | 2 |
| `seam` | 38 | `just seam`, `scripts/seam.sh` | 3a |
| `e2e` | 9 | `just e2e`, `scripts/e2e.sh` | 4 |
| `pair` | 282 | taken by the integration entries, see [T1 lock](dev-setup.md#t1-lock) | 2 |
| `isolated` | 45 | `scripts/itest.sh --tier isolated` | 2 |
| `cluster` | 9 | `scripts/test.sh --tier cluster`, and each skips unless its environment variable is set | none |
| `slow` | 7 | `scripts/test.sh --tier slow` | 1 |
| `failure` | 0 | `just failures` | 5 |
| `characterize` | 0 | `just characterize` | 7 |

The counts are `--collect-only` totals on the commit of the run below, out of 4,913 collected, and they move with every test added.
A marker that must be asked for (`isolated`, `cluster`, `failure`, `characterize`, `slow`, `e2e`) is deselected from every other tier, so a deselected test is counted in the pytest summary line.

The measured times are from [CI run 46204122957](https://github.com/AndoNorth/disyard/actions/runs/46204122957) on `main`, taken from the JUnit reports of its six `test` jobs on 4-core hosted runners.
The shards run in parallel, so the wall time of `ci` is the slowest job.

| Shard | Unit s | Integration s | Job s |
| --- | --- | --- | --- |
| workflow | 38 | 494 | 586 |
| admission | 75 | 491 | 626 |
| dispatchapi | 102 | 415 | 572 |
| worker | 95 | 442 | 592 |
| artifacts | 31 | 502 | 582 |
| rest | 327 | 282 | 662 |
| sum | 668 | 2,626 | 3,620 |

Integration is 80 percent of the test time and runs serially in each shard.
The `checks` job took 60 s.
The `check` job, which sums the others, is the required name.
A full local `just ci` runs the shards one after another on one host, so it is the sum and not the wall time, and `just ci --shard <name>` is about one row of the table plus the queue on the integration lock.

## The rules

1. A behaviour is proven at the lowest level that can show it, by the epic that owns the code.
   Cache semantics are proven at integration level, and the e2e asserts one canonical hit.
2. A failure that only a higher level catches is a gap in a lower level.
   The fix adds a lower level test, and the e2e does not grow variants.
3. Smoke is a gate and not a behaviour test.
   It stays fast and green whenever the platform is healthy, and it uses a level 0 workload so a failure points at the platform and not at a workload.
   Pass 2 does not add rows to it.
4. Level 0 workloads are the shared fixtures of the integration, smoke and e2e levels, because their outputs are known values.
5. A level only runs when the level below it is green.
   `just e2e` runs the smoke gate first under the lock it already holds, and a characterization baseline is only accepted from a run that started on a green smoke.
6. One canonical case per negative behaviour at level 4, and each case names the lower level test that proves its variants.
   Where none exists, a lower level test is added and the e2e does not absorb the variants.
7. Assertions use public surfaces where possible, and every direct read of an internal store is listed in [Direct reads](#direct-reads).
8. Stored hashes are compared with manifests, and parsed result values with values the host recomputes from the contracts and the kernel.
   Builds are not byte reproducible and XML bytes are not a contract, so neither is compared against a fixed value.
9. Names are read from the contracts (`naming()`, `contracts/artifact/layout.yaml`, `contracts/events`) and not written as literals, so a rename edits no test logic.
10. Waiting is polling with a timeout and never a fixed sleep, because the observability backends lag.
11. Counters are asserted as a change from a quiet baseline.
    The cluster lock is what makes the baseline quiet, because a job counter has no tenant label.
12. Every run uses unique ids, a batch key of the form `e2e-<12 hex>`, under a tenant of its own, so runs cannot affect each other.
    The tenancy profile of preset `ci` has the tenant `e2e` for the acceptance run, next to `acme`.

## Seams

Level 3a proves the platform stays extensible and its services keep one shape.
It runs `pytest -m seam` in four groups: boot, contract, example module and layering, and prints one summary line per group that has tests.
It needs Docker and no cluster, so it takes the T1 lock and not the cluster lock, and `just smoke` is unchanged.
A failure that only level 3a catches means a missing lower-level test, and the fix adds one (rule 2).
The gate order becomes `just ci`, `just seam`, then the cluster steps.
The design is in [the platform seams epic](delivery/epics/19-platform-seams.md#5-the-seam-smoke-level) and the domain map in [the architecture note](architecture/21-domains-and-access.md).

## Recipes, gates and the lock

| Recipe | Does | Needs | Exit codes |
| --- | --- | --- | --- |
| `just test` | Unit tests of the whole tree, or `scripts/test.sh <path>` for one package | the flake | 0 or the failing test run's code |
| `just itest [domain]` | Integration tests against containers started by `dsy_itest` | Docker | as above, 4 refused: the T1 lock wait ran out |
| `just ci` | Everything CI's `check` job runs | Docker | as above, 4 refused: the T1 lock wait ran out |
| `just seam` | Level 3a: the seam tests, one summary line per group, in a 120 s budget | Docker | 0 ok, 1 a group failed or the budget ran out, 4 refused: the T1 lock wait ran out |
| `just smoke` | The smoke gate, see [the rows](runbooks/validation-matrix.md#the-smoke-rows) | a running `ci` or `soak` cluster | 0 ok, 1 a row failed or the budget ran out, 2 usage, 4 refused |
| `just e2e` | Level 4: the smoke gate first, then the scenarios, in a 600 s budget | a running `ci` cluster with the observability stack on | 0 ok, 1 a scenario or smoke failed or the budget ran out, 2 usage, 4 refused: no cluster, the stack off or the lock not taken |

Exit 3 is what a recipe or characterization point that is not built returns on purpose, so a script never mistakes it for success; none returns it today.

Every cluster recipe takes `/tmp/dsy-cluster.lock` and waits up to 900 s for it, unless `DSY_CLUSTER_LOCK_HELD` says the caller holds it.
A wait that runs out is a refusal (exit 4) and not a failure, so a queued gate is not mistaken for a failed one.
`just e2e` takes the lock once, exports `DSY_CLUSTER_LOCK_HELD`, and run smoke as its first step under that hold.
A run of about 10 minutes is under the 900 s wait of a queued lane, and a slow run can exceed it, which that lane sees as a refusal.

The integration tests of `just itest` and `just ci` queue the same way for the two T1 lock files of `dsy_itest` and wait up to 1800 s.
A wait that runs out is also a refusal (exit 4, a message beginning `refused:`), see [T1 lock](dev-setup.md#t1-lock).

The gate order is: `just ci` on the change, `just seam`, a cluster from `just up` and the module deploy, `just cluster-verify`, `just smoke`, then `just e2e`.
Load, performance and soak need a green smoke on the same deploy.

### The flake loop

The proof of concept is called done after ten consecutive e2e passes on one deploy.
The loop holds the cluster lock once for all ten passes and runs only in the exit-test window, announced to the other lanes, because releasing the lock between passes would lose "consecutive on one deploy".
It prints one summary line per pass and a pass count, and stops at the first failure.

### Where it runs

The e2e needs the observability stack for its query step, so its home is preset `ci` with `DSY_OBS=on`, which needs a host `MemTotal` of 16,000 MiB (`obs_memory_mib` in `deploy/presets/ci.yaml`).
Nothing else may use memory heavily during a run, and a `just itest` beside the cluster risks an out-of-memory kill of a node.
Changing the preset or the stack value costs a `just nuke`, a `just up` and a module deploy, so a session does not alternate configurations.

No CI job runs the e2e, and this is decided from the measured run, see [Measured](#measured).
The inputs are a pass of about 205 s on a warm deploy (smoke gate 27 s, scenarios 174 s) and about 6 minutes on a fresh one, after a bring-up of about 5.5 minutes (`just up` 48 to 58 s, then Tilt 264 to 308 s).
The preset needs 16,000 MiB of host memory with the stack on and 12,544 MiB with it off, on a hosted runner of about 15,983 MiB, and the stack is never deployed on a hosted runner (decision 22 of [the observability epic](delivery/epics/18-observability.md)).
No runner has deployed the services, and the measured run does not change that: the bring-up alone is about 6 minutes of a runner that has nothing else to do, and the query step needs the stack.
It runs nightly or locally.
A nightly job on `ci` with the stack off that skips H2 is the one option the numbers leave open, and nothing is added to the workflows until the captain asks for it.

## Measured

The exit test of pass 2 (2026-11-26, host with 20,002 MiB `MemTotal` and 8 CPUs, preset `ci`, `DSY_OBS=on`, one named commit of the export) gave these seconds for each scenario.
A fresh deploy is the first `just e2e` after `just up` and the module deploy, and a warm one is a later pass of the ten pass loop.

| Scenario | Fresh deploy, first cycle | Warm, loop pass 2 | Fresh deploy, second cycle |
| --- | --- | --- | --- |
| H1 | 85 | 85 | 84 |
| H2 | 3 | 2 | 3 |
| N6 | 3 | 3 | 4 |
| N1 | 57 | 20 | 56 |
| N2 | 4 | 3 | 3 |
| N3 | 2 | 2 | 2 |
| N4 | 55 | 5 | 56 |
| C1 | 99 | 42 | 98 |
| N5 | 11 | 11 | 10 |
| Scenarios in total | 319 | 174 | 316 |

H1 compiles two bundles that are new every run, so it costs the same on every pass.
N1, N4 and C1 cost about three times as much on a fresh deploy, and no scenario is slower on a later pass.
The budget of 600 s covers the scenarios and not the smoke gate, so the slowest measured run uses 53 percent of it, and it stays at 600 s.
A whole pass with the smoke gate took 205 s on average over the loop (2,055 s for ten passes, one lock hold), and 360 s and 349 s on the two fresh deploys.

## Scenarios of level 4

The first live run of each scenario replaces its estimate, and the budget is then set from measurement, as the smoke budget was.
A scenario that changes shared state restores it in a `finally`, and runs last, so a failed run leaves the cluster as `just smoke` expects.

| Id | Scenario | One canonical assertion | Lower level proof of the variants |
| --- | --- | --- | --- |
| H1 | The acceptance job: two chains of compile then simulate, and one native aggregate that waits for both, over level 1 workloads with distinct seeds | Status runs accepted, admitted, running, succeeded. A and B are two distinct bundles and both cache misses. Each wasm sits under its own sha256 and equals the hash in its `build-info.json`. Parsed blocks equal the blocks the host recomputes for that seed. The `summary.json` equals the summary the host computes from both seeds | the workflow and aggregate suites of `just itest` |
| H2 | Query: status and Temporal history after H1, with the stack on | The completed counter rose by one from a quiet baseline. Every CloudEvent in the workflow history is valid and matches its `dataschema`, and the history holds a task request for each simulate and for the aggregate. Every stored event is valid, and a result ready event exists per simulate and for the aggregate. One trace holds spans from the CLI, dispatch, admission and the workflow start. Logs for the job id exist from each component | the catalogue contract test and the [live check](runbooks/drills/live-check.md) |
| N6 | Compile cache hit: H1's bundle again as a new job with another seed | No compile attempt, the simulate uses the same wasm hash, and the blocks are those of the new seed | the cache tests of the compile and workflow packages |
| N1 | Failing compile as chain B, and a variant that allows partial results | Chain B stops without a retry, chain A finishes, partial results are kept, aggregate does not run, and the job ends `failed` with a typed reason. The variant runs aggregate on A and ends `partial` | the workflow failure tests |
| N2 | A simulate that writes a result block outside the schema, through the `bad_block` fault mode | The aggregate fails with `aggregate_parse_failed`, which is not retried and names its input, and the job ends `failed` with a typed reason | `packages/aggregate/tests/test_hardening.py` |
| N3 | The same tenant and submission key twice | One job row, one workflow and one `duplicate` answer | the dispatch API suite |
| N4 | A malformed intake message, and an event with an unsupported major version | Both land in the dead-letter queue with a reason code and the original message, and another job is unaffected. The queue is purged at the end, inside the delay of the dead-letter alert | `dsy_broker.suite deadletter` |
| C1 | Pause and resume of a running 35 s `paced_sim` job that saves a checkpoint, then the same with a patched source bundle | Status `pausing` then `paused` with a checkpoint row, the slot is released, and the resumed attempt restores that checkpoint, goes on past its progress and ends `succeeded` with the straight run's result. With the patch the compile runs again as a cache miss and the checkpoint is restored the same way | the dispatch driver's `pause-resume` scenario, and the guest conformance tests of `packages/runtime/tests` |
| N5 | Cancel before admission, with admission held at zero replicas | A job cancelled while `accepted` never starts, so no workflow exists. Runs last | the dispatch driver's `cancel-before-start` scenario |

One order of a run is: smoke gate, H1, H2, N6, N1, N2, N3, N4, C1, N5.

Not in the e2e:

- Two compile pods on different nodes with overlapping attempts.
  Preset `ci` has one compile node and one compile pod, so it is checked later in a local fixture or a load test.
- A pause after a checkpoint, and a resume with a patched bundle, until the checkpoint epic delivers it.
- Injected infrastructure faults, which stay with the failure drills.

## Direct reads

The e2e reads these through a surface other than the dispatch API and the observability read APIs.
Anything not in the table is read through the API or the stack.
Every row is read-only.
The smoke gate reads none of them, and adds no row to this table.

| Read | Through | Why it is not a public surface |
| --- | --- | --- |
| The job row, the events of a job (`events_for_job`) and the compile cache entry row that names a wasm and its build-info | a named read-only Postgres client of `dsy_acceptance`, with a read-only login | The accepted row existing before the publish is confirmed, and one job row for a repeated key, are not visible through the API |
| Workflow history and describe, search by workflow id, and the pending activity's last heartbeat | the Temporal client | One workflow per job. C1 pauses once its simulate attempt's heartbeat names a checkpoint, because the event table gets no `task.started` row until the attempt ends, and the attempt's start comes before its guest by the time a worker takes to stage and warm a component it has not run yet. The history holds the input of each task, the `task.requested` event, which the event table does not store, and the CloudEvents it carries |
| The checkpoints of C1: `checkpoint.json` and its data object, by the reference the status names | the object store, with the `simulate` identity | Only the `simulate` role reads the checkpoint bucket, and the API gives the reference and not the stored progress or the guest's state |
| The wasm objects and their build-info | the object store, with the `workflow` role as an extra read-only identity (get and list on sources, components and results) | The read-only `export` identity has the results bucket only |
| Stored results, `results.xml` and `summary.json`, by reference | the object store, with the `export` identity | Results are read by the references the API returns |
| The dead-letter queue, its letters with their reason codes and bodies, and the purge of N4's own letters | the broker client of `dsy_acceptance` and the dead-letter tool, with the `dispatch` broker user publishing the two poison events to the intake queue | A rejected intake message is visible only in the queue, and a malformed event cannot be submitted through the API |
| Pods of the pool and process lists | `kubectl exec` | The aggregate runs as a native task with no `wasmtime` process, which no API shows |
| Admission replicas | `kubectl scale`, a write | Held at zero by N5 so a job stays `accepted`, and restored in a `finally` |

N5 and N4 are the two scenarios that write shared state, which is why they run last and restore it.

## Not covered

- Load, performance and soak, see levels 6 to 8.
- A UI for results.
- Infrastructure faults: killing a pool, filling the store.
  The [failure drills](runbooks/drills/README.md) hold them.
