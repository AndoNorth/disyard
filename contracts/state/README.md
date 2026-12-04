# State contract

Owner epic: #3 (durable state and artifact storage).
Version: 7
Consumers: dispatch (#24), admission (#8), workflow (#6), broker (#7), artifacts (#12), observability (#13) and the characterization and soak epics (#16, #17).

This directory pins the shape of the three table families of the platform, the retention windows of the safety net and the loader of those windows.
The row models live in `packages/jobstate/` (`JobRow`), `packages/eventstore/` (`EventRow`) and `packages/artifactindex/` (`ArtifactRow`), and their exported schemas under [schemas/](schemas/) are generated from them.
`python -m dsy_jobstate.gen --check`, `python -m dsy_eventstore.gen --check` and `python -m dsy_artifactindex.gen --check` fail when a committed schema or [retention.schema.json](retention.schema.json) differs from its model.
The DDL belongs to the lanes that own each table, and a conformance test in each package holds it to the tables below.
Temporal owns workflow lifecycle, and nothing here decides it.

## Attempt rule

The attempt number is the workflow's own per-task attempt counter, monotonic across retries, resumes and patches.
The store never infers an attempt: it never defaults, counts or increments one.
Every attempt column holds what the event or the artifact reference carries, has no `DEFAULT`, and a test asserts it.

## Table `accepted_job`

One row per job, the dedup point and the control record.
`unique (tenant, submission_key)` is the one dedup point, and no retention rule ever touches this table.
A column marked generated or set by the database is never written by a caller.

| Column | Type | Rule |
| --- | --- | --- |
| `job_id` | `uuid` | Primary key, the value of `dsy_keys.job_id(tenant, submission_key)` |
| `tenant` | `text` | Not null |
| `submission_key` | `text` | Not null, at most 256 characters |
| `batch_id` | `uuid` | Not null |
| `priority_class` | `text` | Not null |
| `job_class` | `text` | Default `short`, checked against `classes` of `contracts/job/limits.yaml` |
| `status` | `text` | Default `accepted`, checked against the statuses of `contracts/status/status.yaml` |
| `manifest_ref` | `jsonb` | The artifact reference of kind `manifest` |
| `manifest_sha256` | `text` | Generated from `manifest_ref` |
| `schema_version` | `text` | The `dataschema` of the accepted event |
| `traceparent` | `text` | Not null |
| `tracestate` | `text` | Null when the event carries none |
| `published_at` | `timestamptz` | Null until the broker confirmed the publish |
| `seed` | `bigint` | From 0 up to below 2^53 |
| `parameters` | `jsonb` | Checked to be an object |
| `fingerprint` | `text` | 64 lower-case hex characters |
| `requested_action` | `text` | Null, or one of `pause`, `resume`, `cancel` and `terminate` |
| `control_seq` | `integer` | Default 0 |
| `control_delivered_at` | `timestamptz` | Null until the request was delivered |
| `pending_patch_ref` | `jsonb` | Null, or the artifact reference of a pending patch |
| `created_at` | `timestamptz` | Set by the database |
| `updated_at` | `timestamptz` | Set by the database on every change |
| `terminal_at` | `timestamptz` | Null, set by the guarded move into a terminal status |

The class of a job is declared by the submitter and defaults to `short`.
The submit path writes it once to `job_class` and sets the `jobclass` attribute of the accepted event to the same value.
`pausing` and `cancelling` are views over an outstanding requested action and are never stored.

## Table `event`

The append-only event history, a hypertable on `event_time`.
`unique (event_id, event_time)` is the idempotency key, and the chunk interval is one day.

| Column | Type | Rule |
| --- | --- | --- |
| `event_id` | `text` | `<source>#<id>` |
| `event_time` | `timestamptz` | The `time` of the event, with microseconds |
| `type` | `text` | Not null |
| `source` | `text` | Not null |
| `tenant` | `text` | Not null |
| `job_id` | `uuid` | Not null |
| `task_id` | `text` | Null for an event of the job |
| `attempt` | `integer` | Null for an event with no attempt, and no default |
| `body` | `text` | The canonical bytes of `dsy_events.to_event_row`, never `jsonb`, which reorders keys |

## Table `artifact`

One table holds the index of references and the compile cache entries, so a cache entry is a row and not a second store.
A reference has `uri` and `sha256` set and the cache columns null.
A cache entry has `kind = 'compile-cache'`, the cache columns set, `uri` null and the three producer columns null.
The producer columns are null exactly for the content-addressed kinds, and set for the attempt-scoped kinds of `contracts/artifact/layout.yaml`.

| Column | Type | Rule |
| --- | --- | --- |
| `row_id` | `bigint` | Generated always as identity, the primary key |
| `kind` | `text` | A kind of `contracts/artifact/layout.yaml`, or `compile-cache` |
| `uri` | `text` | Unique, null for a cache entry |
| `bucket` | `text` | The bucket of the kind |
| `key` | `text` | The key within the bucket |
| `sha256` | `text` | 64 lower-case hex characters |
| `size` | `bigint` | At least 0 |
| `name` | `text` | The reference name, no slash |
| `producer_job` | `uuid` | The attempt identity as the reference carries it |
| `producer_task` | `text` | The attempt identity as the reference carries it |
| `producer_attempt` | `text` | Matches `^r[0-9]+a[0-9]+$`, stored as given, and no default |
| `created_at` | `timestamptz` | Set by the database |
| `deleted_at` | `timestamptz` | Null while the reference is live |
| `cache_key` | `text` | 64 hex characters, a partial unique index where `kind = 'compile-cache'` |
| `wasm_uri` | `text` | References `artifact (uri)` with no cascade |
| `componentize_py_version` | `text` | Null unless a cache entry |
| `wit_version` | `text` | Null unless a cache entry |
| `last_used_at` | `timestamptz` | Null unless a cache entry |
| `build_info_uri` | `text` | References `artifact (uri)` with no cascade, null unless a cache entry |
| `purged_at` | `timestamptz` | Null until the object was removed from the store, and only on a soft deleted row |

A cache entry counts as a reference to its wasm and to its build-info.
The foreign keys refuse a raw delete of those rows, and the library refuses to soft delete an object that a live entry names.
`build_info_uri` and `purged_at` were added in version 2 and are nullable, so the previous release keeps working against them.

An invalidated or expired cache entry is soft deleted and its `cache_key` becomes a retired key.
The retired key is the lower-case hex SHA-256 over the string `old_key:row_id`, so it is 64 hex characters and passes the shape check and the pattern of the row model.
The unique index on the cache key is unchanged, the original key is free to be recorded again, and the old row keeps its wasm and build-info.
A retired key never matches a lookup or a touch.

## Table `artifact_use`

One row per job and content-addressed blob that the job holds, written by the caller that gives the job the blob.
The job row need not exist yet, so the table has no foreign key to `accepted_job`.
A row of a job that has no job row yet holds the blob for the unreferenced grace counted from `last_linked_at`.
A row of a job whose row is not terminal holds the blob, and a row of a terminal job holds nothing.
A retried submission reuses its job id and so links again, which moves `last_linked_at` forward.

| Column | Type | Rule |
| --- | --- | --- |
| `job_id` | `uuid` | Part of the primary key, the value of `dsy_keys.job_id(tenant, submission_key)` |
| `artifact_row_id` | `bigint` | Part of the primary key, references `artifact (row_id)` with no cascade |
| `created_at` | `timestamptz` | When the job first linked the blob |
| `last_linked_at` | `timestamptz` | When the job last linked the blob, never moved back |

## Table `compile_claim`

One row per cache key that a compile has claimed, so one build runs for a bundle whichever jobs submit it.
It was added in version 7 and is a new table, so the previous release keeps working against the others.
The row has no foreign key to `artifact` or `accepted_job`, because a claim is made before its entry exists and a job's row can outlive it.

| Column | Type | Rule |
| --- | --- | --- |
| `cache_key` | `text` | The primary key, 64 lower-case hex characters, the key of the compile cache entry the claim is for |
| `holder_job` | `uuid` | Null once the claim was released, otherwise the job whose compile holds it |
| `holder_task` | `text` | Null exactly when `holder_job` is null, the compile task that holds the claim |
| `held_until` | `timestamptz` | The lease end, null exactly when `holder_job` is null |
| `failed_until` | `timestamptz` | Null, or the end of the window in which the key answers failed after a deterministic failure |

A claim is held while `holder_job` is set, `held_until` is ahead and the row of the holder's job in `accepted_job` is not terminal.
A claim whose lease ended, or whose holder is terminal, is free without any write, so a lost workflow frees it at the lease end and a cancelled or terminated job frees it through its terminal row.
A job with no row in `accepted_job` holds nothing.
A claim answers in this order, and the first rule that applies wins:

1. A live entry of the key in `artifact`, where `kind = 'compile-cache'` and `deleted_at` is null, answers a hit, whatever the claim says.
2. `failed_until` ahead answers failed, and the caller builds without a claim.
3. A held claim of another holder answers held.
4. Otherwise the caller takes the claim, sets the holder columns and the lease, and clears `failed_until`.

The same holder claiming again renews its lease and keeps the claim.
`failed_until` is set only by a release that reports a deterministic failure, and it is never moved back.
A retryable failure, an exhausted retry budget, a pause and a withdrawal release the claim with `failed_until` unchanged, so the next compile of the key takes it.
Recording the cache entry ends the claim in the transaction that inserts the entry, which locks the claim row before the artifact rows, so a claim racing a record resolves to a hit and never to a second build.
Nothing deletes a claim row.

## Tables `reaper_job` and `reaper_cursor`

The progress of the artifact reaper, written only by its role, so a pass is bounded and can be repeated.
`reaper_job` holds one row per job that a pass has finished with, and has a foreign key to `accepted_job`.
A done marker is set when a pass finds the listing of the prefix of the job empty after deleting.
`reaper_cursor` holds the continuation of a sweep that is bounded to a page of the listing per run.

| Column | Type | Rule |
| --- | --- | --- |
| `reaper_job.job_id` | `uuid` | The primary key, references `accepted_job (job_id)` |
| `reaper_job.results_done_at` | `timestamptz` | Null until the results of the job were removed |
| `reaper_job.checkpoints_done_at` | `timestamptz` | Null until the checkpoints of the job were removed |
| `reaper_cursor.name` | `text` | The primary key, the name of the sweep |
| `reaper_cursor.position` | `text` | The continuation token of the listing, not null |
| `reaper_cursor.updated_at` | `timestamptz` | Set by the database, moved by the reaper |

## Reference rule

A content-addressed row is unreferenced when no live cache entry names it as its wasm or build-info, no use row holds it, no job row that is not terminal names it as its `manifest_ref` or `pending_patch_ref`, and it is older than the unreferenced grace.
`unreferenced_content` is that rule as one statement, and `tombstone` and `purge` evaluate it again under the row lock of the row they change.
`link_use` and `index_reference` take the same lock and make a tombstoned row live again, so a reference that arrives after the tombstone is never lost, and a purged row is revived only by putting its object again through `index_reference`.

## Writers

One writer per kind of change.
The libraries below are the only code that issues these statements, and the grants of the group roles enforce it at table and column level.
A status value cannot be restricted by a grant, so the trigger and the library keep that rule.

| Change | Writer | Statement |
| --- | --- | --- |
| Insert the row and its accepted event, then set the receipt and record the published event when it set it | the submit sequence of the dispatch API, role `dsy_dispatch` | `insert_accepted`, `insert_events`, `mark_published` |
| Lock the row for a control decision, request cancel, pause, resume or terminate, set or clear the pending patch of a resume, and a row-only move of a job that never started | the control API, role `dsy_control` | `lock_job`, `request_action`, `mark_delivered`, `set_pending_patch`, `transition(..., row_only=True)` and their events |
| Claim a job, and set its receipt when it is still missing as the job's message arrives | admission, role `dsy_admission` | `transition(accepted, admitted)`, `mark_published`, and `insert_events` for the admitted event and, when the claim set the receipt, the published event |
| Project running, paused and the terminal statuses | the workflow, role `dsy_workflow` | `transition` and `insert_events` for every event except submit, control and admission events |
| Index a committed reference and a cache entry, link a job to a blob, retire a cache entry | the artifact client, role `dsy_artifacts` | `index_reference`, `record_cache_entry`, `touch_cache_entry`, `link_use`, `invalidate_cache_entry` |
| Claim a cache key, release the claim, and end it with the cache entry | the artifact client, role `dsy_artifacts` | `claim_cache_key`, `release_cache_key`, and `record_cache_entry`, which ends the claim in its own transaction |
| Soft delete an expired reference, expire cache entries, purge a tombstoned row, record progress | the reaper, role `dsy_reaper` | `mark_deleted`, `tombstone`, `expired_cache_entries`, `purge`, and the writes of `reaper_job` and `reaper_cursor` |

`mark_published(conn, job_id)` sets the receipt only while it is null, and returns the receipt time when this call set it and `None` when a receipt was already there.
Only the writer whose call returned a time records `job.published`, with that time, so a job gets one `job.published` whichever writer set its receipt.
`lock_job(conn, job_id)` reads the row `FOR UPDATE` inside the caller's transaction and returns it, or `None` when no row has the id.
A control decision is taken on the locked row and written in the same transaction, so it cannot interleave with a claim or with another control request, and a guarded move by another writer waits for the commit and then sees the committed status.
`set_pending_patch(conn, job_id, control_seq, ref)` writes `pending_patch_ref`, or clears it when `ref` is `None`, only while `requested_action` is `resume` and `control_seq` equals the given sequence.
It returns nothing when it wrote, and `Lost` with the row's status when the resume of that sequence is no longer outstanding, so a patch never lands under a newer request or after the resume was applied.
`mark_published` and `set_pending_patch` raise `JobNotFound` when no row has the id, as the other calls of the library do.
The grants refuse `set_pending_patch` to every role but `dsy_control`, the one role that updates `pending_patch_ref`.

The artifact role holds `select` on `artifact` and `artifact_use`, `insert` on the columns of a reference and of a cache entry including `build_info_uri`, and `insert` on `artifact_use`.
It updates `last_used_at`, `deleted_at`, `purged_at` and `cache_key` of `artifact`, which are a touch, a revive, a revive of a purged row and the retired key of an invalidation, and `last_linked_at` of `artifact_use`, which a retried link renews.
For `compile_claim` the artifact role holds `select`, `insert` and `update` of the holder columns `holder_job`, `holder_task`, `held_until` and `failed_until`, and `insert` of `cache_key`.
It also selects `job_id` and `status` of `accepted_job` and selects `job_status`, which `claim_cache_key` reads under the claim row's lock to see a terminal holder.
`claim_cache_key` locks the row `FOR UPDATE` inside the caller's transaction after inserting it when absent, and then reads the live entry under that lock.
`dsy_reader` selects `compile_claim`, and no role deletes from it.
No other role has any grant on the table, and a test holds each of them to that.
The dispatch API writes the index and use rows of its inputs through a second connection that logs in as a member of `dsy_artifacts`, because its own role `dsy_dispatch` has no grant on `artifact`.

The reaper role reads `artifact`, `artifact_use`, `job_status` and the columns `job_id`, `tenant`, `batch_id`, `status`, `terminal_at`, `manifest_ref` and `pending_patch_ref` of `accepted_job`.
It updates `deleted_at`, `purged_at` and `cache_key` of `artifact`, because it expires cache entries and retires their keys, and it selects, inserts and updates the two progress tables.
No other role writes the progress tables, and no role deletes from any table of the three families.

## Retention

[retention.yaml](retention.yaml) holds two blocks, keyed by the table `event` or by a bucket name.
`windows` holds the rules that drop or expire data, and `housekeeping` holds the rules that remove nothing a job can still need.
The event history can only be cut by time, because a hypertable policy drops whole chunks, and a bucket rule can only expire by age, so neither keeps a failed job longer than a succeeded one.
That choice stays with the reaper of the artifact epic.

- Every entry of `windows` is at least twice `MAX_JOB_DURATION_DAYS` of `dsy_compat.window`, which covers a full length run followed by a pause of the same length.
- The events are dropped after 14 days, results expire after 28 days and checkpoints after 14 days.
- Events are compressed after 2 days and incomplete multipart uploads are aborted after 1 day, and neither has a floor.
- Sources and components have no age rule, because their keys are content-addressed and shared across jobs.
- The table `accepted_job` has no retention of any kind.
- A pause longer than the checkpoint window is outside the proof of concept.

[check.sh](check.sh) validates one file and exits 0 when valid, 1 with `reason: <code>: <detail>` on stderr and 2 on a usage error.
The reasons are `schema-violation`, `window-below-twice-max-job-duration`, `retention-on-job-rows` and `age-rule-on-content-addressed`.
Vectors are under [vectors/retention/](vectors/retention/), and the file of each invalid vector sits in the directory named by its reason.

## Invariants

Each file under [invariants/](invariants/) is a query that returns the offending rows as a `key` column, so an empty result passes.
`python -m dsy_stateops.invariants --dsn DSN [--open-workflows FILE]` runs them and prints one `invariant: <name>: <key>` line per offending row, where the name is the file name without `.sql`.
It exits 0 when nothing is reported, 1 when a row is, 2 on a usage error and 3 when the database is unreachable.
Nothing in it reads Temporal: the file lists the open workflow ids, one per line.
Without it the two queries that compare against workflows print `skipped: <name>` and the others still run.

| Name | Offending row |
| --- | --- |
| `running-without-workflow` | A job in `running` whose workflow id is not among the open workflows |
| `open-workflow-without-live-row` | An open workflow id whose row is terminal or missing |
| `published-without-receipt` | A job with a `job.published` event, or past `accepted`, and no receipt |
| `accepted-class-differs-from-row` | An accepted event whose `jobclass` differs from the `job_class` of its row |
| `result-ready-without-artifact` | A `task.result.ready` event whose result has no artifact row |
| `deleted-artifact-of-live-job` | A soft deleted row that a use row names while its job is not terminal, or while the job has no row and the last link is younger than the unreferenced grace, and a soft deleted attempt-scoped row of a job that is not terminal, unless it is a checkpoint |

A job at `accepted` and a dead lettered job have no workflow, so the workflow queries never report them.
A query may use the named parameters of `dsy_stateops.windows`, which reads the unreferenced grace, the windows per status and the failure codes from the artifact contract and the hard expiries from [retention.yaml](retention.yaml).

## Inputs

[inputs.yaml](inputs.yaml) lists the inputs that the observability epic turns into metrics and alerts, each with a unit, a source and, where it alerts, a threshold.
Its schema [inputs.schema.json](inputs.schema.json) is generated from the models by `python -m dsy_stateops.gen`, which fails with `--check` on drift.
`python -m dsy_stateops.inputs --dsn DSN [--store-endpoint URL --credentials FILE]` prints `<name> <value>` per input, and `<name>{bucket=<bucket>} <value>` for the bytes of each bucket.
Without the store flags the store inputs print `skipped: <name>` and the others still run.
It exits 0 when every input was read, 1 when the store cannot be read, 2 on a usage error and 3 when the database is unreachable.

| Input | Unit | Source |
| --- | --- | --- |
| `connections` | connections | `pg_stat_activity` rows of the current database |
| `database_size` | bytes | `pg_database_size` of the current database |
| `event_chunks` | chunks | `show_chunks('event')` |
| `event_ingest_lag` | seconds | `now()` minus the newest `event_time`, 0 with no events |
| `drift_rows` | rows | offending rows of the invariant queries that run without open workflows |
| `store_bytes` | bytes | one value per bucket from `python -m dsy_storecheck run --mode capacity` |
| `store_capacity_share` | percent | used share of the data volume from `df` in the store pod, alerting above 70 |
| `artifact_failures` | failures | one value per code of `contracts/artifact/failures.yaml` (zero when none), counted over the `task.attempt.failed` events whose reason starts with the code and a colon, printed as `artifact_failures{code=<code>}` |
| `checkpoint_age_seconds` | seconds | the largest age of the newest live checkpoint row of a job that is not terminal, 0 with none |
| `reaper_deleted` | rows | rows soft deleted in the last hour |
| `reaper_overdue` | rows | live attempt-scoped rows of terminal jobs in the results or checkpoint bucket that are past the window of the status of their job, within the hard expiry of the bucket and not marked done in `reaper_job`, which is the lag of the reaper |
| `cache_hits` | tasks | `task.skipped` events with the reason `compile-cache-hit` |
| `cache_misses` | tasks | compile tasks that have a `task.started` event, counted once per task whatever its attempts |

A source of kind `sql_labelled` names a `label` and returns one row per label, the label first and the number second, and the first column must carry the name of the label.
`<name>{<label>=<value>} <number>` is printed for each row, and a query whose columns differ stops the command with `reason: label-column-missing: <detail>` and exit 1.
A source of kind `sql` holds no `label`, a source of kind `sql_labelled` needs one, and either breach is `schema-violation`.
Counts of events cover the retained history, which the event retention drops after 14 days.

`--store-exec` is the prefix that runs inside the store, which defaults to `kubectl --context kind-dsy -n dsy-infra exec objectstore-0 -c store --`, and the data volume is `/data`.
`python -m dsy_stateops.inputs --check FILE` validates a file and exits 0 valid, 1 with `reason: <code>: <detail>` on stderr, and the reasons are `schema-violation` and `unknown-source`.
Vectors are under [vectors/inputs/](vectors/inputs/), and the file of each invalid vector sits in the directory named by its reason.

## Changing the contract

A change to a model, a window or a column table after the first merge is a contract-change PR with a consumer list and a bump of `VERSION`.
That PR carries the contract file, the model under `packages/` and the regenerated output together, because the drift check fails otherwise.
A lane that adds a file to this directory adds its own table row here in the PR that adds the file.
