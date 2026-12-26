# dsy-events

The platform event: the CloudEvent models, the canonical serializer, the builder and the checks, the same bytes on every hop.
The owning contract is [events](../../contracts/events/README.md).

## Entry points

- `build_event`: builds one event from its type and attributes.
- `to_bytes`, `from_bytes` and `MAX_BYTES`: the canonical codec, which raises `EventTooLarge`, `SchemaInvalid` or `UnsupportedMajor`.
- `layout`: the artifact layout every event reference follows.
- `to_event_row`: the row that [dsy-eventstore](../eventstore/README.md) stores.
- `schemagen.py`: regenerates `contracts/events/schemas/` and `contracts/artifact/reference.schema.json`; the package's own `contract/` holds `layout.yaml` and `metrics.yaml`.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/events -q -rs
```
