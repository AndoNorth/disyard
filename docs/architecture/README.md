# Architecture overview

The shape of the platform, how to read its diagrams, an index of all 21 by area, and how the design drawn before any code compares with what was built.
The one-line summary is in [AGENTS.md](../../AGENTS.md): Temporal owns job state, RabbitMQ carries job intake only, layer 1 admission releases jobs, layer 2 placement picks a pool queue for each task, and Postgres with object storage hold the rest.
The terms are in the [glossary](../glossary.md).

## How to read the diagrams

- Every `NN-name.drawio` is the editable source and the same-named `NN-name.drawio.svg` is the export that these pages embed. [DIAGRAMS.md](../DIAGRAMS.md) says how to edit and regenerate them.
- Diagram 01 is the whole system, and each later diagram zooms into one area. Start with 01, then 02.
- Where a diagram uses a dashed box for something not built, the box is planned. A diagram that still draws the first design is listed under [changed while the old diagram stood](#the-initial-design-and-what-became-of-it); read the source that the table names instead.
- A diagram is a picture of intent, and the contract under `contracts/` or the code wins when they disagree. [Contracts](../contracts.md) maps each boundary to its owner.
- Diagram 21 has a note, [domains and access](21-domains-and-access.md), because it is derived from the code.
- Each diagram counts as the architecture note of its area, as [the delivery method](../delivery/method.md#alignment-rule) says.

## Index by area

| Area | Diagram | What it shows |
| --- | --- | --- |
| Whole system | [01 system context](01-system-context.drawio.svg) | the submitter, the platform and the stores around it |
| Whole system | [21 domains and access](21-domains-and-access.drawio.svg) | the eleven domains and which reaches which; [its note](21-domains-and-access.md) |
| Whole system | [15 contracts](15-contracts.drawio.svg) | the pinned contracts and who owns and consumes each |
| Scheduling | [02 two layers of scheduling](02-two-layers-of-scheduling.drawio.svg) | admission as layer 1 and placement as layer 2 |
| Scheduling | [10 intake and admission](10-intake-and-admission.drawio.svg) | the path from an accepted job to a started workflow |
| Scheduling | [17 admission cycle](17-admission-cycle.drawio.svg) | one pass of the admission loop and its caps |
| Scheduling | [11 placement and workers](11-placement-and-workers.drawio.svg) | placement's verdict and the pool workers that follow it |
| Intake | [04 intake, dedup and dead letter](04-intake-dedup-and-dead-letter.drawio.svg) | the submit sequence, duplicate handling and dead letters |
| Intake | [19 broker intake and dead letter](19-broker-intake-and-dead-letter.drawio.svg) | the broker queues and the dead-letter reasons |
| Intake | [20 dispatch and control](20-dispatch-and-control.drawio.svg) | the dispatch API's submit and control routes |
| Job and workflow | [03 batch job template](03-batch-job-template.drawio.svg) | the tasks of one batch job |
| Job and workflow | [12 DAG and workflow](12-dag-and-workflow.drawio.svg) | the workflow that runs a job's task graph |
| Job and workflow | [16 load plan and emit](16-load-plan-and-emit.drawio.svg) | the workflow's `load_plan` and `emit` activities, worked for one job |
| Job and workflow | [06 task path](06-task-path-option-a.drawio.svg) | one task from the workflow to a pool queue and back |
| Job and workflow | [07 pause and resume](07-pause-and-resume.drawio.svg) | retry exhaustion, patch and resume from a checkpoint |
| Workers and workloads | [18 pool worker](18-pool-worker.drawio.svg) | one worker's slot, heartbeat and checkpoints |
| Workers and workloads | [14 wasm workload library](14-wasm-workload-library.drawio.svg) | the workload library, its bundles and its fault modes |
| State and artifacts | [13 state, envelope, artifacts](13-state-envelope-artifacts.drawio.svg) | the database tables, the event envelope and the buckets |
| Observability | [05 observability data flow](05-observability-data-flow.drawio.svg) | the opt-in stack and its data flow |
| Environment | [08 dev environment](08-dev-environment.drawio.svg) | the host tools and the dev shell |
| Environment | [09 cluster and Tilt](09-cluster-and-tilt.drawio.svg) | the local cluster, its nodes and the Tilt modules |

## The initial design and what became of it

The first design was drawn on 25 and 26 October 2026, before the first code commit, as diagrams 01 to 14; the later diagrams were drawn as each area was built.
It made 16 decisions.
7 are kept, 5 changed and the diagrams show the change, and 4 changed while the old diagram still stands.

### Kept (7)

| Decision | Reason it held |
| --- | --- |
| The job row is written before the intake publish | The row is the record of acceptance; a reconciler now publishes rows whose publish was lost. |
| Admission releases jobs by capacity | Caps are counted from rows, so a restart loses nothing. |
| Temporal holds the task backlog on per-pool queues and workers poll (option A) | Option B, a scheduler that pushes tasks, was never built. |
| Placement keeps no backlog | The answer is recorded in the workflow history and the service holds no state. |
| A duplicate is stopped once, at submit, by a unique (tenant, key) | One check at one place; a same key with a different document is `KEY_CONFLICT`. |
| Dead letters are for unprocessable intake only | Now with four reasons, each saying how to recover. |
| A job pauses on retry exhaustion, can be patched and resumes from a checkpoint | The verified head resumes, two are kept and a fallback chain covers a bad one. |

### Changed and drawn (5)

| Decision as first drawn | What it became |
| --- | --- |
| Every task type runs as a WebAssembly guest | Compile and aggregate run natively, and only simulate is a guest, because only the testbench is untrusted workload code. |
| Placement picks a priority class and fairness weights | It picks the memory class and the timeouts, with no priority class and no fairness weights. |
| Observability is always on | It is opt-in with `DSY_OBS=on`, with traces end to end and Prometheus scraping directly. |
| A prebuilt wasm is uploaded by the submitter | The compile task builds from a source bundle and a compile cache removes repeated builds. |
| A `timeouts` control verb | Dropped: no operator verb sets timeouts, and placement answers them for each task. |

### Changed while the old diagram stood (4)

| Decision as first drawn | What it became, and where the diagram is stale |
| --- | --- |
| One aggregate once per batch | An aggregate task per job, plus an aggregate-only job the client builds with `dsy-load aggregate`; diagram 03 still says once per batch. |
| Temporal's own retries around `run_task` | `run_task` has one attempt and the workflow owns the retries with failure budgets; diagram 06 still draws Temporal's retries. |
| A backpressure gate on the layer 2 queue depth | Not built: [the admission epic](../delivery/epics/12-admission.md) defers it as later and not for the first version; diagram 10 still draws it solid. |
| Admission releases by plan stats | Admission caps by the declared job class, with no plan stats; diagram 12 still says plan stats. |

## Where the code is the answer

- The domains and which package sits in each: [domains and access](21-domains-and-access.md).
- The pinned boundaries: [contracts](../contracts.md).
- What the platform guarantees under failure: [guarantees](../guarantees.md).
- How to run it: [dev setup](../dev-setup.md) and the [runbooks](../runbooks/README.md).
