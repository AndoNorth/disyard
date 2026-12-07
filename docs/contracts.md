# Contracts

The `contracts/` directory holds the machine-checkable interfaces that components share: schemas, version files, error tables and test vectors.
A contract states what crosses a boundary, and the code that produces or consumes it lives in `packages/`, `scripts/` and `deploy/`.
There are many because each boundary between two components or epics has its own contract, and each contract ships its own schema, loader and vectors, so a drift between two sides fails a check instead of surfacing at integration.
Only some of them are needed to run the proof of concept, and the table and the diagram below separate those from the rest.

![Contracts](architecture/15-contracts.drawio.svg)

## Roles

- **PoC-essential interface**: a boundary that two components cross at run time, such as an event, a submitted job document or a reference to an object.
- **Shared data format**: a value, table or file shape that several components read and write, without being a call or message boundary.
- **Test and process scaffolding**: a check or a rule that keeps other contracts consistent, and that no running component reads.

The role column is a judgement made from the READMEs and from what reads each contract in the repository today.
The contracts do not state a role themselves.

## Map

The owner column names the epic that owns the contract, as each README states it.
Epic numbers link to the epic issues on GitHub.

| Contract | Owner epic | Produced by | Consumed by | Role |
| --- | --- | --- | --- | --- |
| [events](../contracts/events/README.md) | #4 | `packages/events` and `packages/keys` generate the data schemas and the key formulas | every epic | PoC-essential interface |
| [job](../contracts/job/README.md) | #5 | `packages/jobdoc` and its sibling packages generate the schemas, registry and limits schema | #24, #6, #8, #9, #3, #14, #15, #17, #18 | PoC-essential interface |
| [artifact](../contracts/artifact/README.md) | #4, extended by #12 | the `dsy_artifactclient` models generate the failure, staging, retention and index schemas | #3, #4, #5, #6, #10, #11, #13, #15, #16, #17, #18, #24 | PoC-essential interface |
| [store](../contracts/store/README.md) | #3 | `packages/storecheck` generates the schema from its models | #12, #13, #16, #17, #24, the object store module and the store contract script | PoC-essential interface |
| [topology](../contracts/topology/README.md) | #2 | a hand-written table, validated by its schema | placement and workers, observability, load and chaos, and the cluster work of #2 | PoC-essential interface |
| [module](../contracts/module/README.md) | #2 | each component ships its own `deploy/<component>/module.yaml` | the epics that ship an infrastructure component, and the Tilt skeleton | PoC-essential interface |
| [activity](../contracts/activity/README.md) | #6 | the `dsy_workflow` models generate the task input, task result, failure details, heartbeat and failure class schemas | #9, #10, #13, #15, #18 | PoC-essential interface |
| [temporal](../contracts/temporal/README.md) | #6 | the `dsy_workflow` models generate the naming, pool table, signal and status query schemas | #8, #9, #10, #12, #13, #15, #16, #18, #24 | PoC-essential interface |
| [broker](../contracts/broker/README.md) | #7 | the `dsy_broker` models generate the topology and reason schemas | #8, #24, #13, #15, #17 | PoC-essential interface |
| [api](../contracts/api/README.md) | #24 | the `dsy_dispatchapi` models generate the route, reason, control table, fingerprint and body schemas | #14, #15, #16, #17, #18 | PoC-essential interface |
| [state](../contracts/state/README.md) | #3 | `packages/jobstate`, `packages/eventstore` and `packages/artifactindex` generate the row schemas | #24, #8, #6, #7, #12, #13, #16, #17 | Shared data format |
| [checkpoint](../contracts/checkpoint/README.md) | #18 | the `dsy_runtime` models generate the line and layout schemas, and `dsy_runtime.checkpoint_contract` loads them | #6, #10, #11, #15, #16 | Shared data format |
| [workload](../contracts/workload/README.md) | #11 | the `dsy_runtime` models generate the input, error, results, exit class, summary and build info schemas, and `dsy_kernel.format` holds the result format rules | #6, #10, #13, #15, #17, #18, #24 | Shared data format |
| [status](../contracts/status/README.md) | #4 | a hand-written table, validated by its schema | #3, #6, #8, #18, #24 | Shared data format |
| [tenancy](../contracts/tenancy/README.md) | #7 | the `dsy_broker` models generate the tenancy schema | #8, #24, #16 | Shared data format |
| [load](../contracts/load/README.md) | #14 | the `dsy_loadgen` models generate the scenario, ledger, summary, reconcile and calibrate schemas | #15, #16, #17 | Shared data format |
| [scenario](../contracts/scenario/README.md) | #15 | the `dsy_faults` models generate the catalogue and record schemas | #16 and the scenario lanes of #15 | Shared data format |
| [baseline](../contracts/baseline/README.md) | #16 | the `dsy_characterize` models generate the report and soak result schemas, and the timetable schema is hand-written | #16's points, soak runner and write-up, and #15's guarantees document | Test and process scaffolding |
| [instrumentation](../contracts/instrumentation/README.md) | #13, taken over from #4 | a hand-written metrics file, the platform catalogue, validated by its schema | every component that emits a metric, a log line or a span, #14, #15, #16, #17, #18 | Shared data format |
| [preset](../contracts/preset/README.md) | #2 | the files in `deploy/presets/`, validated by its schema | every epic through `just up`, plus `just doctor` and the cluster renderer | Shared data format |
| [versions](../contracts/versions.schema.json) (a schema only, see [versions policy](versions-policy.md)) | #1 | `deploy/versions.yaml`, checked by `just versions --check` | #2, #3, #6, #7, #13 | Shared data format |
| [stages](../contracts/stages/README.md) | #4 | a hand-written table, validated by its schema and the event catalogue | #3, #6, #8, #9, #10, #24 | Test and process scaffolding |

Every contract directory also carries a `VERSION` file, a `check.sh` loader and valid and invalid vectors.
That common layer is scaffolding for all of them.
A new contract, or a change of owner or consumers, updates its row here and the diagram in the same PR, and `scripts/check-contracts-map.sh` fails when a row is missing or stale.

## Changing a contract

A change after the pin is a `contract-change` PR that touches `contracts/` only, lists the consumer issues and bumps the contract's `VERSION` file.
The one exception is a generated schema, which changes together with its model under `packages/` and the regenerated file, because the drift check fails otherwise.

## Essential to the proof of concept

### events

Every platform event is a CloudEvent 1.0 in structured mode, and the same bytes travel on every hop.
The contract pins the attribute profile, the data schema of each event type, the reader rule for versions and the key formulas for job, event and compile cache ids.
Details: [contracts/events/README.md](../contracts/events/README.md).

### job

A job is a JSON document of tasks keyed by id, of exactly three types: compile, simulate and aggregate.
The contract pins the document schema, the error table, the registries and the limits profiles that the validator applies.
Details: [contracts/job/README.md](../contracts/job/README.md).

### artifact

An artifact reference points to an object and holds no bytes.
The contract pins the reference shape, the four buckets and their key templates, and, since the artifacts epic, the failure taxonomy, staging, object caps, aggregate index format and reaper windows.
Details: [contracts/artifact/README.md](../contracts/artifact/README.md).

### store

The store contract says who may do what in the object store, which lifecycle rules each bucket carries and what each tested product is known not to do.
It reads the bucket names from the artifact layout and the windows from the state retention file, and it never retypes either.
Details: [contracts/store/README.md](../contracts/store/README.md).

### topology

The topology fixes how nodes are labelled and tainted into pools and which four namespaces exist.
Placement and workers read the pool label from it, and the pool roles come from the preset contract.
Details: [contracts/topology/README.md](../contracts/topology/README.md).

### module

A module is how one component plugs into the cluster, through a manifest and a Tilt file that it ships under `deploy/<component>/`.
The manifest ties the component to a group, a namespace, a pinned artifact and a readiness check, and nothing outside the `obs` group may depend on an `obs` resource.
Details: [contracts/module/README.md](../contracts/module/README.md).

### broker

RabbitMQ is the intake buffer between the dispatch API and admission, and nothing else.
The contract pins the intake topology, one quorum queue per tenant and priority class, the message shape, the publish outcomes, the settle calls, the dead-letter reasons with their recovery, the broker users and the alert rules.
Details: [contracts/broker/README.md](../contracts/broker/README.md).

### api

The dispatch and control API is the front door: a batch of jobs in one call with an answer per job, and the control of each job.
The contract pins the routes on the two listeners, the NDJSON and JSON bodies, the reason codes with their scopes, the control table and the job fingerprint.
Details: [contracts/api/README.md](../contracts/api/README.md).

## Shared data formats

### state

The state contract pins the three table families of the platform: the accepted job row, the event history and the artifact index.
It also pins the one writer of each kind of change and the retention windows of the safety net.
Temporal owns workflow lifecycle, and nothing here decides it.
Details: [contracts/state/README.md](../contracts/state/README.md).

### status

The job status is a stored value on the job row, and each status is set by one job lifecycle event type.
The table lists the ten stored statuses, the projection from event type to status and the allowed moves, and it keeps `pausing` and `cancelling` as views that are never stored.
Details: [contracts/status/README.md](../contracts/status/README.md).

### tenancy

The tenancy file holds, per preset, the tenants, the ordered priority classes and the admission caps, with every figure marked as an estimate.
The broker names its intake queues after it, admission reads its caps and dispatch refuses a tenant or a class outside it.
Details: [contracts/tenancy/README.md](../contracts/tenancy/README.md).

### load

The load contract pins the scenario file that `dsy-load` reads, the ledger line format that it writes, and the output of its `summary`, `reconcile` and `calibrate` reports.
The ledger is the independent record of what the tool sent, and a request line is on disk before its call is sent.
Details: [contracts/load/README.md](../contracts/load/README.md).

### instrumentation

The instrumentation contract pins naming rules for metrics, bounded label rules, structured log fields and trace propagation.
Its metrics file holds the metrics of the event contract and the counters of the broker client until the observability epic takes the file over and extends it.
Details: [contracts/instrumentation/README.md](../contracts/instrumentation/README.md).

### preset

A preset fixes the numbers of one cluster size, and the same repository runs at `ci`, `dev` and `soak`.
The contract also pins the kubelet reservation rule and the table that maps host ports to node ports on `127.0.0.1` only.
Details: [contracts/preset/README.md](../contracts/preset/README.md).

### versions

`contracts/versions.schema.json` validates `deploy/versions.yaml`, where each entry is a version and a digest.
It has no README, because the pinning policy lives in [versions-policy.md](versions-policy.md).
The module contract resolves its artifact pins against this file.

## Test and process scaffolding

### stages

The stage table says, for each stage, which source it writes under, which attributes and data fields it reads and which event types it emits.
Its loader cross-checks the table against the event catalogue, so a type emitted by two stages without a condition, or by none, fails.
Only test code reads the table today, `packages/stages` and the stage contract test of `packages/workflow` through `run_stage_contract`, and that is the reason for the scaffolding role.
Details: [contracts/stages/README.md](../contracts/stages/README.md).
