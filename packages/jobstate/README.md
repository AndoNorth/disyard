# dsy-jobstate

The accepted-jobs table: the `accepted_job` row model, the status vocabulary, the migrations and the guarded library that moves a job between statuses.
The owning contracts are [status](../../contracts/status/README.md) and [state](../../contracts/state/README.md).

## Entry points

- `jobs.py`: insert with the duplicate rule on (tenant, key), the guarded status moves (`IllegalTransition`) and the control requests.
- `contract/status.yaml` and `contract/limits.yaml`: the statuses and the row limits.
- `migrations/0100_accepted_job.sql`: the table.

Every function takes a `psycopg` connection it is handed.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/jobstate -q -rs
```
