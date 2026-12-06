# Engine maintenance

Take Temporal, the app database or the Temporal database down on purpose, know what the platform does meanwhile, and confirm it recovered.
Each outage here is one of the six `engine_` scenarios of the [catalogue](../../contracts/scenario/catalogue.yaml), which the lane E run of epic #15 performs, so the steps and the expected results are the ones that run checks.
What the platform promises is in [guarantees](../guarantees.md#guarantee-1-no-accepted-job-is-lost).

Take the cluster lock first, as in [the cluster rules](operator.md#the-cluster-rules), and run on a cluster with the observability stack on ([observability on](operator.md#observability-on)) so the alerts below are readable.
Do one outage at a time, and confirm recovery before the next.

## The two lengths

The pool workers heartbeat to Temporal, and the heartbeat timeout is 60 s (`heartbeat_s` of [pools.yaml](../../contracts/temporal/pools.yaml)).
Temporal keeps the heartbeats in the Temporal database, so an outage of either stops them, and whether a running task is disturbed depends on whether the outage outlasts the timeout.
The heartbeats do not need the app database, so its outage leaves a running task running whatever its length.

| Outage | What the platform does | Scenario |
| --- | --- | --- |
| any engine, shorter than 60 s (the scenarios use half of it) | nothing re-runs: heartbeats resume before they time out, and each job succeeds once | `engine_temporal_short`, `engine_appdb_short`, `engine_tempdb_short` |
| Temporal or the Temporal database, longer than 60 s (the scenarios use twice it) | the attempts that missed their heartbeat time out and re-run as a new attempt each, outputs stay scoped to their attempt, and each job still succeeds once | `engine_temporal_long`, `engine_tempdb_long` |
| the app database, longer than 60 s (the scenario uses twice it) | nothing re-runs and no heartbeat times out: the running attempts keep heartbeating to Temporal, and each job succeeds once | `engine_appdb_long` |

A planned outage of Temporal or the Temporal database that must not re-run tasks therefore stays under 60 s, or starts when no task is running.
Such an outage over 60 s may raise `DsyHeartbeatTimeoutStorm` when many tasks time out together, see [alert response](alerts.md).

## Take an engine down

Each engine is scaled to zero and back, which is the failure a rollout mistake or an eviction produces, and no data is deleted.

| Engine | Workload | Namespace |
| --- | --- | --- |
| Temporal | `deploy/temporal-frontend` | `dsy-infra` |
| App database | `statefulset/appdb` | `dsy-infra` |
| Temporal database | `statefulset/temporaldb` | `dsy-infra` |

1. Note the running jobs, so the end can be compared with the start:

   ```sh
   uv run --frozen python -m dsy_dispatchapi.smoke --scenario submit --jobs 1
   ```

2. Take the engine down, here the app database, and note the time:

   ```sh
   kubectl --context kind-dsy -n dsy-infra scale statefulset/appdb --replicas=0
   ```

3. Wait for the length being tested, then bring it back:

   ```sh
   kubectl --context kind-dsy -n dsy-infra scale statefulset/appdb --replicas=1
   ```

   For Temporal use `deploy/temporal-frontend`, and for the Temporal database `statefulset/temporaldb`.

While Temporal is down the control API still accepts cancel and pause requests, holds them in its outbox and delivers them after Temporal returns, see [the Temporal drill](drills/temporal-down.md) (`control_in_outage`).
While the app database is down, both API ports answer 503 on `/readyz`, and a batch submit answers 503 `DATABASE_UNAVAILABLE` and writes nothing ([reason codes](../../contracts/api/reasons.yaml)), so the submitter resends it once the database is back.

## Confirm recovery

1. The pods are ready: `kubectl --context kind-dsy -n dsy-infra get pods`.
2. Both API ports answer `200` on `/readyz`, see [check health](operator.md#check-health).
3. A running job finishes once: its status reaches `succeeded`, and no job is missing or doubled.
4. Only `DsyWatchdog` is left in the [alerts](alerts.md#reading-the-firing-alerts), allowing the alerts of the outage to resolve within their windows.
5. `nix develop -c just smoke` passes.

The scenario for the same outage records the same checks with the timings and a bound derived from the contracts: `nix develop -c just failures -k engine_appdb_long`.
