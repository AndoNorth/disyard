# Scenario contract

Owner epic: #15 (failure scenarios and recovery).
Version: 5, in [VERSION](VERSION).
The [Consumers](#consumers) section names who reads each part.

A scenario here is a failure case: one injected fault, the state it fires on, and what the platform is expected to do.
It is not a load scenario, which is the plan of the load tool in the [load contract](../load/README.md) (`contracts/load/scenario.schema.json`).
The two share a word and no file, and the glossary separates them.
A catalogue entry is a failure case, and a record is the result of one run of it.

The schemas are generated from the models of `dsy_faults.scenario` by `python -m dsy_faults.gen` and never edited by hand.
`python -m dsy_faults.gen --check` fails with `drift: <file>` when a model changed and the schema did not.
Every object refuses a key it does not name.

## Catalogue

[catalogue.schema.json](catalogue.schema.json) and the entries themselves in [catalogue.yaml](catalogue.yaml), checked by `check.sh <file> --as catalogue`.
Each entry has:

- `id`, `lowercase_with_underscores`, and `scenario`, one of the 27 scenarios of the epic by the names of section 1.1 of [the breakdown spec](../../docs/delivery/epics/23-failure-scenarios.md).
  A checkpoint id (`ckpt_`) carries the nearest of the 27.
- `issue`, the lane issue that implements the entry (`X.1`, `N.3`), and `test`, the pytest node id of its test, or the existing end to end test it wraps.
- `injection`: `tool` (`kubectl`, `docker`, `kill_at`, `dsy_load`, `http` or `fixture`), `target` and `action`.
- `trigger`: the observed state that the injection waits for, as `observe` (the source: `status_api`, `events`, `temporal`, `prometheus`, `kubernetes`, `object_store`, `broker` or `process`) and `state`.
  A trigger is never a duration.
- `expected`: the outcomes, in words, that the record answers one by one.
- `invariants`: a subset of the six below.
- `bound`: `formula` and `inputs`, described in [Bounds](#bounds).
- `promise`: true for the cancel and replacement promises, which changes only the wording of the report and never fails a run.
- `preset` (`ci` or `soak`), `tier` (`T1` or `T2`) and `obs`, true when the observability stack must be on.

### Invariants

An invariant is a property that a run either keeps or breaks, and a broken one fails the run.

| Invariant | Meaning |
| --- | --- |
| `no_job_lost` | every accepted job reaches a terminal state or is still running, and the accepted count is unchanged |
| `no_job_doubled` | no job is started or completed twice |
| `caps_hold` | the live-job caps are never above their limit |
| `outputs_per_attempt` | outputs and summaries are scoped to the attempt that wrote them, and a stale attempt is fenced |
| `every_admitted_task_ran` | the flood and every outage end with each admitted task run |
| `ckpt_loss_within_interval` | a checkpointed task loses at most one checkpoint interval plus one heartbeat period (lane C only) |

## Record

[record.schema.json](record.schema.json), checked by `check.sh <file> --as record`.
A record holds `id`, `expected` and `observed` (lists of sentences), `verdict`, `invariants` (a map from invariant to boolean), `durations` (`recovery_s`, null when no recovery happened, and `total_s`), `bound`, `trace_url`, `dashboard_url`, `preset`, `host`, `sha` (the commit under test) and `rehearsal`.
The record has no cleanup field: a test that restores what its injection changed says so in `observed`, in a sentence that starts `cleanup:`.

`verdict` is `pass`, `fail` or `not_reachable`.
`not_reachable` means the injection could not be made on this preset or with this fixture (the measured peak stayed under the limit, or a node loss ran on a preset with one node per pool): it is neither a pass nor a failure, and the guarantees document names the scenario as not proven there.
A `pass` has no false invariant, and any false invariant forces `fail`.
A record with `rehearsal: true` was made with shortened timeouts while a lane was being built, and the report refuses it.

## Bounds

No bound is a typed number.
A catalogue `bound` is a `formula`, an arithmetic expression over named inputs (`+`, `-`, `*`, `/` and parentheses), and `inputs`, which gives each name one of:

- `{kind: contract, path, key}`: a number read from a contract file at `path` (relative to the repository root) by the dotted `key`.
  A step `name[field=value]` picks the list item whose `field` equals `value`, so a slot count reads `nodes[role=simulate].count` of a preset.
  The key must exist, and a test reads every one so that a formula cannot name a key that moved.
- `{kind: estimate, value, source}`: a literal for a figure that is in no contract, with the place it came from.
  A record flags it `estimate: true` beside its value, and a measured run replaces it or a `contract-change` moves it into a contract key.

A record's `bound` carries `value_s`, the inputs that derived it (each with its value, `estimate` flag and source) and `over`.
`over` is true exactly when `recovery_s` is greater than `value_s`: the loader refuses a record whose flag disagrees.
A recovery over its bound is flagged and does not fail the run, and only a broken invariant does.
The worker crash bound is the heartbeat timeout of `contracts/temporal/pools.yaml` plus an estimated first backoff and pod restart.

## Vectors

[vectors/](vectors/) holds a directory for each schema (`catalogue`, `record`) with `valid/` files and `invalid/<reason>/` files.
`check.sh` exits 0 for a valid file, and 1 with `reason: <code>: <path>: <detail>` on stderr for an invalid one, where `<code>` is the name of the directory the file is in.
It exits 2 for a usage error.

| Schema | Reasons |
| --- | --- |
| catalogue | `missing-trigger`, `duration-trigger`, `unknown-scenario`, `unknown-invariant`, `unknown-contract-key`, `bound-is-typed-number`, `formula-unknown-input`, `bad-formula`, `duplicate-id`, `schema-violation` |
| record | `invariant-false-on-pass`, `bound-without-inputs`, `over-mismatch`, `schema-violation` |

## Consumers

| Part | Read by |
| --- | --- |
| catalogue | the scenario lanes of #15 (X, E, N, A and C) and its guarantees check, #16 for its disruption timetable |
| record | the record writer and the report of #15 (lane R), #16 for its soak criteria |
| bounds | the record writer, which derives `value_s` from a catalogue entry's inputs |

A change after the pin is a `contract-change` PR with a consumer list and a version bump, as [docs/contracts.md](../../docs/contracts.md) says.
