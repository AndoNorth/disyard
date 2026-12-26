# dsy-eventstore

The event history in Postgres: the `event` row model, the batched insert, the read of the events of one job and the retention loader.
The owning contracts are [events](../../contracts/events/README.md) and [state](../../contracts/state/README.md).

## Entry points

- `insert_events` and `chunk_count`: write events in chunks, idempotent on the event id.
- `events_for_job`: the history of one job in order.
- `contract/retention.yaml`: how long events are kept.
- `migrations/0200_event.sql`: the table, applied by [dsy-migrate](../migrate/README.md).

Every function takes a `psycopg` connection it is handed.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/eventstore -q -rs
```
