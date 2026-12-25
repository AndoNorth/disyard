# dsy-artifactindex

The artifact index: the row models of `artifact`, `artifact_use` and the compile claim, their migrations, the schema generator and the guarded library every writer calls.
It is part of the state and event store domain in [domains and access](../../docs/architecture/21-domains-and-access.md).
The owning contract is [artifact](../../contracts/artifact/README.md).

## Entry points

- `dsy_artifactindex`: the library surface, with the compile cache calls (`Claimed`, `Hit`, `Invalidated`) and the index records.
- `migrations/`: `0300_artifact_index.sql`, `0301_artifact_use.sql` and `0302_compile_claim.sql`, applied by [dsy-migrate](../migrate/README.md).
- `gen.py`: writes the row schemas under `contracts/state/schemas/` and the repeatable migration `R__artifact_kinds.sql`.

The library takes a `psycopg` connection it is handed and never opens its own.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/artifactindex -q -rs
```
