# Load contract

Owner epic: #14 (load dispatch CLI).
Version: 1, in [VERSION](VERSION).
The [Consumers](#consumers) section names who reads each part.

The load tool `dsy-load` drives the dispatch API from a host with a scenario file, and keeps an independent record of what it sent, the ledger.
This directory pins the scenario file, the ledger line format and the output of the three reports `summary`, `reconcile` and `calibrate`.
The schemas are generated from the models of `dsy_loadgen.models` by `python -m dsy_loadgen.gen` and never edited by hand.
`python -m dsy_loadgen.gen --check` fails with `drift: <file>` when a model changed and the schema did not.
The API that the tool calls is the [API contract](../api/README.md), and the tenants and priority classes of a scenario come from the [tenancy contract](../tenancy/README.md).

## Scenario

[scenario.schema.json](scenario.schema.json), checked by `check.sh <file>` for a file that is YAML or JSON.

The top-level keys are `schema` (`urn:dsy:schema:load:1.0`), `name`, `seed`, `platform` (the tenancy and limits profile, default `ci`), `tenants`, `shapes`, `arrival`, `jobs`, `duplicates`, `controls`, `points`, `expect`, `verify` and `observers`.
Every object refuses a key it does not name.
A YAML file reads `off` and `on` as strings, and only `true` and `false` as booleans.

- A tenant names its weight, priority class, job class and one of the scenario's shapes.
- A shape holds the parameters that build a template: `chains`, `level` (0 `echo`, 1 `cpu_burn`, `mem_hold`, `io_churn` or `paced_sim` named in `workload`), `aggregate`, `failing_chains`, `nominal_duration_s`, `checkpoint`, `bundle` (name, `variants` and the `fault` fraction) and per-job `parameters`.
- `arrival.kind` is one of `burst`, `steady`, `ramp` and `hold-depth`, each with its own keys, and every kind takes `calls_in_flight`, from 1 to the API's limit of 2.
  `steady` takes `rate_per_s` (calls), `entries_per_call` and `process`; `ramp` takes `from_rate_per_s`, `to_rate_per_s`, `duration_s` and `entries_per_call`; `hold-depth` takes `k`, `headroom`, `poll_s` and `max_call`.
- A control is a scheduled `cancel`, `terminate`, `pause` or `resume` at an offset `at_s`, with a selector of job numbers (`start`, `stop`, `every`) on every action but `resume`.
- A point is a named override of the rate, the entries per call, the jobs, the nominal duration, the variants or `verify`.
- `verify` is the fraction of jobs whose result is read back, and `observers` sets `prometheus` and `grafana` to `off` or `auto`.

The checks that need the platform's own libraries (the template, the tenancy profile, the class hint, the scale of `verify`) belong to `dsy-load validate`, and the loader here checks the shape of the file, `unknown-shape` and `duplicate-name`.

## Ledger

[ledger.schema.json](ledger.schema.json).

A ledger is a JSON Lines file, one object per line, in `<state>/<run id>/ledger.jsonl` with `<state>` the value of `DSY_LOAD_STATE`, else `$XDG_STATE_HOME/dsy-load`.
Each line has `kind`, `ts` (RFC 3339 with a zone) and `run_id`.
`kind` is `run`, `request`, `call`, `entry`, `control`, `observation` or `note`, and the fields of each are in the schema.
Offsets (`planned_at`, `sent_at`) are integer microseconds from the start of the run.

The run directory also holds `scenario.json`, the copy of the scenario written before the first `request` line, and `controls/<n>.ids` for a control that sampled more than 1,000 jobs, with the sha256 in its `control` line.

The writer flushes a `run` or `request` line before it returns, so a request is on disk before the first byte of its call is sent.
Every other line is flushed within 1 s.
A crash leaves at most one cut line, the last, and a reader reports it and reads the lines before it.
A line that is not the last and does not parse is an error.

## Outputs

[summary.schema.json](summary.schema.json), [reconcile.schema.json](reconcile.schema.json) and [calibrate.schema.json](calibrate.schema.json).

- `summary` is computed from the ledger alone: the run header, the counts of calls and entries, the rejected entries by reason, and the distributions of the submit durations, entries per second, the lag between `planned_at` and `sent_at`, and the job latency over the jobs that a `job` observation shows terminal.
- `reconcile` counts each ledger entry in one class of `completed`, `failed_expected`, `stopped_expected`, `paused_expected`, `rejected_expected`, `in_progress`, `stuck`, `unexpected`, `lost`, `duplicated` and `unknown`, with the age of the oldest `in_progress` and `stuck` job and the keys that are not clean.
- `calibrate` reports the ceiling of the client against the null server and, optionally, the API: entries and calls per second, the number of samples, the series, and the host.

## Vectors

[vectors/](vectors/) holds a directory for each schema with `valid/` files and `invalid/<reason>/` files.
`check.sh` exits 0 for a valid file, and 1 with `reason: <code>: <path>: <detail>` on stderr for an invalid one, where `<code>` is the name of the directory the file is in.
It exits 2 for a usage error.
The reasons are `schema-violation` for every schema, and `unknown-shape` and `duplicate-name` for a scenario.

## Consumers

| Part | Read by |
| --- | --- |
| scenario | the scenario loader and `validate` (lane S), the presets (lane P), #16 for its `characterize-*` and `soak-*` scenarios |
| ledger | the submit client (lane C), the controls and observers (lane K), the reports (lane R), #15 for its `note` lines |
| outputs | #16 for its baseline report, and #17 |

A change after the pin is a `contract-change` PR with a consumer list and a version bump, as [docs/contracts.md](../../docs/contracts.md) says.
