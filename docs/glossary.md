# Glossary

The terms that mean something specific in this repository, grouped by domain.
Each entry gives a one-sentence definition, the source that owns the term, and the terms it is easily confused with.
The glossary links to the owning source and never copies it, so when a source and an entry disagree, the source wins and the entry is a bug.
`scripts/check-links.sh` fails when a link or a file path in this page does not resolve.

General software terms are left out, and so is per-package API documentation.
A term the epic specs use without defining is added here, with a link to the place that settles it.

## Delivery method

How work is planned, split, built, verified and closed.
The method is in [the delivery method](delivery/method.md).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| captain | The human who reviews each epic breakdown spec once and answers its decisions. | [Alignment rule](delivery/method.md#alignment-rule) | firstmate, the agent that orchestrates workers for the captain |
| epic | A broad unit of delivery, one GitHub issue labelled `epic` that is split into lanes by a breakdown spec. | [Artifacts](delivery/method.md#artifacts-one-source-of-truth-each) | an architecture note, which explains the design and does not plan work |
| breakdown spec | The one file per epic, `docs/delivery/epics/NN-<slug>.md`, that the captain reviews and that the lanes are filed from. | [Epic template](delivery/templates/epic-breakdown.md) | a design spec, which uses the `spec-template` skill |
| lane | One owner of a set of exclusive path globs inside an epic, delivered as issues that run in parallel with the other lanes. | [Lane isolation](delivery/method.md#lane-isolation-and-merging) | a pool, a different thing that runs tasks |
| lane 0 | The first lane of an epic, merged alone, that carries the pinned contracts, the stubs and the justfile module. | [Build](delivery/method.md#build) | a tier T0 issue, which names a kind of test and not an order |
| lane issue | One unit of work of a lane, a sub-issue of the epic, filed from the lane issue template. | [Lane issue template](../.github/ISSUE_TEMPLATE/lane-issue.md) | the epic issue |
| exit test | The command checklist of an epic, run on a clean export of `main` by a worker who did not write the lanes. | [Verify](delivery/method.md#verify) | a unit test, and the retired verifier convention |
| closure | The last section of a breakdown spec, filled at close with the commit, the CI run and what moved. | [Epic template](delivery/templates/epic-breakdown.md) | closing the epic issue, which is one step of closing |
| revisit | A child issue of a closed epic, labelled `revisit`, that carries a change a later domain exposed, so the closed epic text is not rewritten. | [Revisiting a closed epic](delivery/method.md#revisiting-a-closed-epic) | a contract-change PR, which does not need a revisit issue |
| spike | A timeboxed issue labelled `spike` with a binary pass line, whose result file settles a question that can change a design. | [Contracts and spikes](delivery/method.md#contracts-and-spikes) | a lane issue, which delivers product code |
| gate | A point the next epic waits for, such as the smoke gate, where ten consecutive passes of `just smoke` open the next epic. | [Epic order](delivery/method.md#epic-order) | a CI job |
| tier (T0 to T2) | The label on a lane issue for the kind of test it waits for: T0 is level 1, T1 is level 2, and T2 is level 3 and up. | [Platform seams epic](delivery/epics/19-platform-seams.md) | a test tier, the pytest marker expression, and the priority class |
| pre-PR gate | The local check, `just pre-pr`, that a worker runs and pastes before opening a pull request. | [Verifier convention](delivery/method.md#the-verifier-convention) | the CI `check` job, which is the full gate |
| worker slot | The number that shifts the container project name and the host ports of one worktree, so parallel workers do not collide. | [Lane isolation](delivery/method.md#lane-isolation-and-merging) | a task slot of a pool worker |

## Platform components

The path of a job from submission to a stored result.
The domain map with the packages and deployables of each component is in [domains and access](architecture/21-domains-and-access.md).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| job | A JSON document of tasks keyed by id, of exactly three types, that the platform validates and runs. | [Job contract](../contracts/job/README.md) | a Kubernetes Job, and a task |
| task | One unit of a job, of type compile, simulate or aggregate, that runs on a pool as one activity attempt. | [Job contract](../contracts/job/README.md) | a Temporal task queue entry |
| dispatch API | The front door that takes a batch of jobs in one call, answers per job, and controls each job. | [API contract](../contracts/api/README.md) | the load tool, which is a client of it |
| intake queue | The RabbitMQ quorum queue of one tenant and priority class, where an accepted job waits for admission. | [Broker contract](../contracts/broker/README.md) | a pool queue |
| dead letter | An intake message that cannot be processed, held with a reason that says how to recover it. | [Broker contract](../contracts/broker/README.md) | a failed job, whose state lives in Temporal and Postgres |
| admission (layer 1) | The scheduling step that decides when a submitted job may start, by claiming the row and starting its workflow, under the caps of the tenancy profile. | [Admission epic](delivery/epics/12-admission.md) | placement, and the API accepting a job |
| placement (layer 2) | The stateless service that picks the pool queue and the timeouts of each ready task. | [Placement epic](delivery/epics/14-placement.md) | admission |
| workflow engine | Temporal and the workflow code that own job lifecycle, task dependencies, retries and the task backlog, one workflow for each admitted job. | [Workflow engine epic](delivery/epics/08-workflow-engine.md) | the broker, which only buffers intake |
| pool | A set of nodes labelled and tainted for one task type, with its own worker and task queue, named compile, simulate or aggregate. | [Topology contract](../contracts/topology/README.md) | a lane, and a connection pool |
| worker | The long-lived single-slot pod of a pool that polls the pool queue and serves `run_task`. | [Workers epic](delivery/epics/11-workers.md) | a worktree agent that delivers an issue |
| event | A CloudEvent 1.0 in structured mode, the same bytes on every hop, that records a step of a job. | [Events contract](../contracts/events/README.md) | a Temporal event in a workflow history |
| status | The stored value on the job row, set by one job lifecycle event type, among ten values from `accepted` to `terminated`. | [Status contract](../contracts/status/README.md) | the status query of a workflow |
| stage | One step of the platform in the stage table, with the source it writes under and the event types it emits. | [Stages contract](../contracts/stages/README.md) | a CI stage |
| state | The three Postgres table families: the accepted job row, the event history and the artifact index. | [State contract](../contracts/state/README.md) | the workflow state that Temporal owns |
| artifact | An object in the store that a reference points to, such as a source, a compile output, a result or a checkpoint. | [Artifact contract](../contracts/artifact/README.md) | a build artifact of CI |
| checkpoint | An object that an attempt uploads so a paused or killed task resumes from it, kept in its own bucket. | [Artifact contract](../contracts/artifact/README.md) | a Temporal heartbeat, which carries the latest reference |
| reaper | The module hosted in the workflow process that deletes objects when their retention window ends. | [Artifact contract](../contracts/artifact/README.md) | the dead-letter recovery |
| module | One component's manifest and Tilt file under `deploy/<component>/`, by which it plugs into the cluster. | [Module contract](../contracts/module/README.md) | a Python module, and a workflow module of the workflow host |

## Contracts and tenancy

How the boundaries between components are pinned.
The map of every contract is [contracts](contracts.md), and the rule for changing one is in [the delivery method](delivery/method.md#contracts-and-spikes).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| contract | A directory under `contracts/` of schemas, tables, vectors and a loader that states what crosses a boundary between components. | [Contracts](contracts.md) | an API route, and the code in `packages/` that implements it |
| pin | To fix a contract at a version in lane 0, merged before any issue that consumes it is filed. | [Contracts and spikes](delivery/method.md#contracts-and-spikes) | a pinned dependency in `deploy/versions.yaml` |
| contract-change PR | A pull request that touches `contracts/` only, labelled `contract-change`, that lists the consumers and bumps the `VERSION` file. | [Changing a contract](contracts.md#changing-a-contract) | a revisit issue |
| owner epic | The epic that a contract README names as the one that owns it. | [Contracts map](contracts.md#map) | the code owner of a path, which is a lane |
| tenancy profile | The tenants, ordered priority classes and admission caps of one preset, in one file read by the broker, admission and dispatch. | [Tenancy contract](../contracts/tenancy/README.md) | a preset, which sizes the cluster |
| tenant | A submitter that has its own intake queues and its own quota in the tenancy profile. | [Tenancy contract](../contracts/tenancy/README.md) | a Kubernetes namespace |
| priority class | One ordered class of a tenant, such as `urgent`, `standard` or `bulk`, that names an intake queue. | [Tenancy contract](../contracts/tenancy/README.md) | a Kubernetes priority class |
| cap | A limit of the tenancy profile that admission applies, on open workflows, on global workflows or on a job class, next to a quota for each tenant. | [Tenancy contract](../contracts/tenancy/README.md) | an object size cap of the store |
| preset | A file that fixes the numbers of one cluster size, and the repository runs at each of `ci`, `dev` and `soak`. | [Preset contract](../contracts/preset/README.md) | the tenancy profile of the same name |
| estimate | A figure marked `estimate: true` in a table, which a value PR may change and a contract-change PR is not needed for. | [Tenancy contract](../contracts/tenancy/README.md) | a measured figure |
| fingerprint | The SHA-256 of the canonical JSON of a job's class, manifest hash, parameters, priority class and seed, which tells a duplicate resend from a conflicting reuse of a key. | [API contract](../contracts/api/README.md#fingerprint) | the integrity digest of an object |

## Workloads

What runs inside a task.

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| guest | A WebAssembly command component built from Python by the compile task and run by `wasmtime` on the simulate pool. | [Workload contract](../contracts/workload/README.md) | a Kubernetes pod, and the host process |
| WIT world | The interface file that declares what a guest imports and exports, versioned on its own. | [Workload contract](../contracts/workload/README.md) | the contract `VERSION` file |
| compile task | The task that builds a guest from a source bundle, whose output is cached under a compile cache key. | [Job contract](../contracts/job/README.md) | the build of the platform images |
| simulate task | The task that runs a guest with its arguments and seed on the simulate pool and writes its results. | [Job contract](../contracts/job/README.md) | the load tool, which drives the API |
| aggregate task | The native Python task that applies one aggregation of the registry to the results of other tasks, and is not a guest. | [Workload contract](../contracts/workload/README.md) | the aggregate index of the artifact contract |
| exit class | The class that a worker assigns to the end of a pool's process, from the exit class table, with a flag for whether a retry fails the same way. | [Workload contract](../contracts/workload/README.md) | the exit code of the process |
| level 0 workload | A workload whose output is a known value, shared as a fixture by the integration, smoke and end-to-end levels. | [Test ladder](acceptance-ladder.md) | a level of the test ladder |
| level 1 workload | A workload beyond the known-output fixtures, run with distinct seeds by the acceptance job and the end-to-end level. | [Test ladder](acceptance-ladder.md) | a level of the test ladder |
| workload library | The bundle `dsy_workloads` with the workloads that guests are built from. | [Workload contract](../contracts/workload/README.md) | a job template |

## Testing and CI

How a change is proven.
Which check to run for a change is in [the validation matrix](runbooks/validation-matrix.md).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| level | One rung of the test ladder, from 1 unit to 8 soak, each with an owner, an entry and a budget. | [Test ladder](acceptance-ladder.md#the-levels) | a tier label of a lane issue |
| test tier | A pytest marker expression written once in `scripts/lib/tiers.sh`, such as `unit` or `integration`. | [Tiers](acceptance-ladder.md#tiers) | the T0 to T2 label of a lane issue |
| smoke | The check after a deploy that every layer answers and one level 0 job produces the known answer, run by `just smoke`. | [Test ladder](acceptance-ladder.md) | the seam smoke, which needs no cluster |
| seam smoke | Level 3a, `just seam`, which boots every service on the shared start-up code in containers without a cluster. | [Test ladder](acceptance-ladder.md) | the smoke gate |
| end to end | Level 4, `just e2e`, that proves the platform on public surfaces after the smoke gate. | [Test ladder](acceptance-ladder.md) | an acceptance test of one package |
| T1 lock | The two lock files that keep the host to two integration containers at a time, shared by every worktree. | [Dev setup](dev-setup.md#t1-lock) | the tier T1 label |
| cluster lock | The `/tmp/dsy-cluster.lock` file that every recipe touching the one kind cluster takes. | [Operator runbook](runbooks/operator.md) | the T1 lock |
| shard | One of the parallel CI jobs that run a group of packages' unit and integration tests. | [Validation matrix](runbooks/validation-matrix.md) | a Postgres shard |
| seam | A place where a new part is added without editing a core package, such as a workflow module. | [Domains and access](architecture/21-domains-and-access.md#seams-that-remain) | the seam smoke level |
| link check | The check that fails on a dead relative Markdown link, or on a file path in this glossary that does not exist. | `scripts/check-links.sh` | the contracts map check |

## Load and characterization

How the platform is driven and measured at scale.

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| load tool (`dsy-load`) | The host command that drives the dispatch API from a scenario file and keeps its own record of what it sent. | [Load contract](../contracts/load/README.md) | the load test runbook, which is how to run it |
| scenario | The file the load tool reads, whose entries name a tenant with its weight, priority class, job class and one of the scenario's shapes. | [Load contract](../contracts/load/README.md) | an end-to-end scenario of the ladder |
| ledger | The JSON Lines file the load tool writes, one line for each request, on disk before the call is sent, as the independent record of what it sent. | [Load contract](../contracts/load/README.md#ledger) | the event history in Postgres |
| reconcile | The report that puts each ledger entry in a class such as `completed`, `lost` or `duplicated`, so a lost or duplicated job shows. | [Load contract](../contracts/load/README.md) | the reconciler of the dispatch API |
| calibrate | The report of the ceiling of the client against a null server and, optionally, the API. | [Load contract](../contracts/load/README.md) | a drill |
| characterization | The runs that measure throughput, latency and compile cost, owned by a later epic and not delivered yet. | [Test ladder](acceptance-ladder.md#the-levels) | the load test |
| soak | A run of days that checks durability and correctness, and also the name of a preset. | [Test ladder](acceptance-ladder.md#the-levels) | the `soak` preset alone |

## Observability

How the platform is watched.
The design is in [the observability epic](delivery/epics/18-observability.md).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| instrumentation contract | The rules for metric names, bounded labels, log fields and trace propagation, with the catalogue of platform metrics. | [Instrumentation contract](../contracts/instrumentation/README.md) | the dashboards, which read it |
| catalogue | The file `contracts/instrumentation/metrics.yaml` that lists every metric a dashboard or a rule reads. | [Instrumentation contract](../contracts/instrumentation/README.md) | the event catalogue of the events contract |
| alert response | The runbook page that gives, for each alert, what it means and what to do. | [Alerts runbook](runbooks/alerts.md) | the triage page, which starts from a symptom |
| drill | A planned break of one component, run on a live cluster, that records what the stack shows and how recovery works. | [Failure drills](runbooks/drills/README.md) | a test, which runs unattended |
| live check | The pass over every dashboard that proves each service's metrics, logs and traces reach the stack. | [Live check](runbooks/drills/live-check.md) | the smoke gate |
| state-inputs exporter | The exporter of the observability stack that reads Postgres and exposes the state of the platform as metrics. | [Observability epic](delivery/epics/18-observability.md) | a service's own metrics endpoint |
