# dsy-stateops

Operations over the application database: the invariant queries, the batch bench and the metric inputs exporter.
The invariant queries and state retention are under `contract/`, owned by the [state contract](../../contracts/state/README.md); `artifact-retention.yaml` and `failures.yaml` there, which link into the [artifact contract](../../contracts/artifact/README.md), are owned there.

## Entry points

- `python -m dsy_stateops.invariants --dsn DSN [--open-workflows FILE]`: runs each query of `contract/invariants/`, exit 0 when every one returns no rows, 1 when one is violated and 3 when the database is unreachable. It reads no Temporal: the caller lists the open workflow ids.
- `python -m dsy_stateops.bench --jobs N [--dsn DSN] [--twice]`: inserts N accepted rows with their events and asserts counts and idempotence.
- `inputs.py`: the metric inputs of the `state-inputs` exporter.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/stateops -q -rs
```
