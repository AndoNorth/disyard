# Glossary

The broad concepts and the language of this repository, for someone starting in the project, grouped by domain.
It is not exhaustive: narrow or component-internal terms are left to the document that owns them.
Each entry gives a one-sentence definition, the source that owns the term, and the terms it is easily confused with.
The glossary links to the owning source and never copies it, so when a source and an entry disagree, the source wins and the entry is a bug.
`scripts/check-links.sh` fails when a link or a file path in this page does not resolve.

General software terms are left out, and so is per-package API documentation.

## Delivery method

How work is planned, split, built, verified and closed.
The method is in [the delivery method](delivery/method.md).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| captain | The human who reviews each epic breakdown spec once and answers its decisions. | [Alignment rule](delivery/method.md#alignment-rule) | - |
| epic | A broad unit of delivery, one GitHub issue labelled `epic` that is split into lanes by a breakdown spec. | [Artifacts](delivery/method.md#artifacts-one-source-of-truth-each) | - |
| breakdown spec | The one file per epic, `docs/delivery/epics/NN-<slug>.md`, that the captain reviews and that the lanes are filed from. | [Epic template](delivery/templates/epic-breakdown.md) | a design spec, which uses the `spec-template` skill |
| lane | One owner of a set of exclusive path globs inside an epic, delivered as issues that run in parallel with the other lanes. | [Lane isolation](delivery/method.md#lane-isolation-and-merging) | a pool, a different thing that runs tasks |
| lane 0 | The first lane of an epic, merged alone, that carries the pinned contracts, the stubs and the justfile module. | [Build](delivery/method.md#build) | - |
| exit test | The command checklist of an epic, run on a clean export of `main` by a worker who did not write the lanes. | [Verify](delivery/method.md#verify) | - |
| closure | The last section of a breakdown spec, filled at close with the commit, the CI run and what moved. | [Epic template](delivery/templates/epic-breakdown.md) | - |
| revisit | A child issue of a closed epic, labelled `revisit`, that carries a change a later domain exposed, so the closed epic text is not rewritten. | [Revisiting a closed epic](delivery/method.md#revisiting-a-closed-epic) | a contract-change PR, which does not need a revisit issue |
| spike | A timeboxed issue labelled `spike` with a binary pass line, whose result file settles a question that can change a design. | [Contracts and spikes](delivery/method.md#contracts-and-spikes) | - |
| tier (T0 to T2) | The label on a lane issue for the kind of test it waits for: T0 is level 1, T1 is level 2, and T2 is level 3 and up. | [Platform seams epic](delivery/epics/19-platform-seams.md) | a test tier, the pytest marker expression, and the priority class |

## Platform components

The path of a job from submission to a stored result.
The domain map with the packages and deployables of each component is in [domains and access](architecture/21-domains-and-access.md).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| job | A JSON document of tasks keyed by id, of exactly three types, that the platform validates and runs. | [Job contract](../contracts/job/README.md) | - |
| task | One unit of a job, of type compile, simulate or aggregate, that runs on a pool as one activity attempt. | [Job contract](../contracts/job/README.md) | - |
| dispatch API | The front door that takes a batch of jobs in one call, answers per job, and controls each job. | [API contract](../contracts/api/README.md) | - |
| intake queue | The RabbitMQ quorum queue of one tenant and priority class, where an accepted job waits for admission. | [Broker contract](../contracts/broker/README.md) | a pool queue |
| dead letter | An intake message that cannot be processed, held with a reason that says how to recover it. | [Broker contract](../contracts/broker/README.md) | - |
| admission (layer 1) | The scheduling step that decides when a submitted job may start, by claiming the row and starting its workflow, under the caps of the tenancy profile. | [Admission epic](delivery/epics/12-admission.md) | placement, and the API accepting a job |
| placement (layer 2) | The stateless service that picks the pool queue, the memory class and the timeouts of each ready task. | [Placement epic](delivery/epics/14-placement.md) | admission |
| workflow engine | Temporal and the workflow code that own job lifecycle, task dependencies, retries and the task backlog, one workflow for each admitted job. | [Workflow engine epic](delivery/epics/08-workflow-engine.md) | - |
| pool | A set of nodes labelled and tainted for one task type, with its own worker and task queue, named compile, simulate or aggregate. | [Topology contract](../contracts/topology/README.md) | a lane, and a connection pool |
| worker | The long-lived single-slot pod of a pool that polls the pool queue and serves `run_task`. | [Workers epic](delivery/epics/11-workers.md) | - |
| event | A CloudEvent 1.0 in structured mode, the same bytes on every hop, that records a step of a job. | [Events contract](../contracts/events/README.md) | - |
| status | The stored value on the job row, set by one job lifecycle event type, among ten values from `accepted` to `terminated`. | [Status contract](../contracts/status/README.md) | - |
| artifact | An object in the store that a reference points to, such as a source, a compile output, a result or a checkpoint. | [Artifact contract](../contracts/artifact/README.md) | - |
| batch | A group of jobs sent in one call to the dispatch API under one batch key, answered per job. | [API contract](../contracts/api/README.md) | a job, which is one document of tasks |
| compile cache | The index rows that map the key of a compile task to its output, so a job that repeats a source, entry and toolchain reuses the build instead of compiling again. | [State contract](../contracts/state/README.md), [Artifact contract](../contracts/artifact/README.md) for its retention | the artifact index, which also holds plain references |
| memory class | The memory size a pool slot offers a task, which placement picks with the pool queue; each pool has one class today. | [Placement](../packages/placement/README.md) | a preset node size |
| reaper | The Temporal Schedule, with its worker hosted in the workflow worker's process, that deletes artifact objects and index rows once their retention window passes. | [Artifact reaper](../packages/artifactreaper/README.md) | - |
| checkpoint segment | One run of a checkpointed simulate task of up to `segment_s` seconds, which the worker ends with the stop marker so the workflow starts the next. | [Checkpoint contract](../contracts/checkpoint/README.md#interval-and-segment) | the checkpoint interval, which is how often a guest writes inside a segment |
| source bundle | The uncompressed POSIX tar archive of a compile task's sources, uploaded before submit and named by `params.source`. | [Workload contract](../contracts/workload/README.md) | an `inputs` entry, which links tasks of one job |
| publish receipt | The time on the job row, set once, that records the broker accepted the intake publish of the job. | [State contract](../contracts/state/README.md) | the broker's own acknowledgement |
| checkpoint | An object that an attempt uploads so a paused or killed task resumes from it, kept in its own bucket. | [Artifact contract](../contracts/artifact/README.md), [Checkpoint contract](../contracts/checkpoint/README.md) for what a guest writes and prints | a Temporal heartbeat, which carries the latest reference |

## Contracts and tenancy

How the boundaries between components are pinned.
The map of every contract is [contracts](contracts.md), and the rule for changing one is in [the delivery method](delivery/method.md#contracts-and-spikes).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| contract | A directory under `contracts/` of schemas, tables, vectors and a loader that states what crosses a boundary between components. | [Contracts](contracts.md) | - |
| pin | To fix a contract at a version in lane 0, merged before any issue that consumes it is filed. | [Contracts and spikes](delivery/method.md#contracts-and-spikes) | - |
| contract-change PR | A pull request that touches `contracts/` only, labelled `contract-change`, that lists the consumers and bumps the `VERSION` file. | [Changing a contract](contracts.md#changing-a-contract) | - |
| tenancy profile | The tenants, ordered priority classes and admission caps of one preset, in one file read by the broker, admission and dispatch. | [Tenancy contract](../contracts/tenancy/README.md) | a preset, which sizes the cluster |
| tenant | A submitter that has its own intake queues and its own quota in the tenancy profile. | [Tenancy contract](../contracts/tenancy/README.md) | - |
| priority class | One ordered class of a tenant, such as `urgent`, `standard` or `bulk`, that names an intake queue. | [Tenancy contract](../contracts/tenancy/README.md) | - |
| preset | A file that fixes the numbers of one cluster size, and the repository runs at each of `ci`, `dev` and `soak`. | [Preset contract](../contracts/preset/README.md) | the tenancy profile of the same name |

## Workloads

What runs inside a task.

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| guest | A WebAssembly command component built from Python by the compile task and run by `wasmtime` on the simulate pool. | [Workload contract](../contracts/workload/README.md) | - |
| level 0 workload | A workload whose output is a known value, shared as a fixture by the integration, smoke and end-to-end levels. | [Test ladder](acceptance-ladder.md) | - |

## Testing and CI

How a change is proven.
Which check to run for a change is in [the validation matrix](runbooks/validation-matrix.md).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| level | One rung of the test ladder, from 1 unit to 8 soak, each with an owner, an entry and a budget. | [Test ladder](acceptance-ladder.md#the-levels) | a tier label of a lane issue |
| test tier | A pytest marker expression written once in `scripts/lib/tiers.sh`, such as `unit` or `integration`. | [Tiers](acceptance-ladder.md#tiers) | the T0 to T2 label of a lane issue |
| smoke | The check after a deploy that every layer answers and one level 0 job produces the known answer, run by `just smoke`. | [Test ladder](acceptance-ladder.md) | the seam smoke, which needs no cluster |
| seam smoke | Level 3a, `just seam`, which boots every service on the shared start-up code in containers without a cluster. | [Test ladder](acceptance-ladder.md) | the smoke gate |
| end to end | Level 4, `just e2e`, that proves the platform on public surfaces after the smoke gate. | [Test ladder](acceptance-ladder.md) | - |

## Load and characterization

How the platform is driven and measured at scale.

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| load tool (`dsy-load`) | The host command that drives the dispatch API from a scenario file and keeps its own record of what it sent. | [Load contract](../contracts/load/README.md) | - |
| ledger | The JSON Lines file the load tool writes, one line for each request, on disk before the call is sent, as the independent record of what it sent. | [Load contract](../contracts/load/README.md#ledger) | the event history in Postgres |
| failure catalogue | The list of failure cases, each with one injected fault, the observed state it fires on, the expected outcome, the invariants it must keep and a bound formula. | [Scenario contract](../contracts/scenario/README.md) | a load scenario, the plan file of the load tool |
| scenario record | The result of one run of a catalogue entry: expected and observed outcomes, verdict, durations, the derived bound and whether the recovery went over it. | [Scenario contract](../contracts/scenario/README.md) | the ledger of the load tool |
| injector | A method of the `Cluster` interface in `dsy_faults` that causes one fault, such as deleting a pod, scaling a deployment or stopping a node, and returns at once. | [Faults package](../packages/faults/README.md) | a load shape, which sends requests |
| guarantee | A statement the platform makes about what survives a failure, traced to the catalogue ids whose runs show it. | [Scenario contract](../contracts/scenario/README.md) | an invariant, which is one property a single run keeps or breaks |
| baseline | A measured report of one characterization point or node-size row on one preset and one host class, whose correctness invariants all held. | [Baseline contract](../contracts/baseline/README.md) | a load scenario, which is the plan the load tool runs |
| characterization point | One named measurement run, such as throughput or footprint, that drives the platform and writes a report. | [Characterization](characterization/README.md) | a failure catalogue entry, which injects a fault |
| node-size row | One line of the node-size table: a variant of component sizes, whether the load completed, its jobs per second, peak memory and disk, and the first limit that broke. | [Characterization](characterization/README.md) | a preset node, which is a size of the cluster |
| soak | A run of days that checks durability and correctness, and also the name of a preset. | [Test ladder](acceptance-ladder.md#the-levels) | the `soak` preset alone |
| criterion | One of the 15 pass or fail tests, C1 to C15, that a soak result carries, each with a value, a bound and the direction the value must keep. | [Baseline contract](../contracts/baseline/README.md#the-15-criteria) | an acceptance criterion of a lane issue |

## Observability

How the platform is watched.
The design is in [the observability epic](delivery/epics/18-observability.md).

| Term | Definition | Owner | Not to be confused with |
| --- | --- | --- | --- |
| instrumentation contract | The rules for metric names, bounded labels, log fields and trace propagation, with the catalogue of platform metrics. | [Instrumentation contract](../contracts/instrumentation/README.md) | - |
| drill | A planned break of one component, run on a live cluster, that records what the stack shows and how recovery works. | [Failure drills](runbooks/drills/README.md) | a test, which runs unattended |
