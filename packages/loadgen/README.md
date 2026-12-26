# dsy-loadgen

The load generator behind `dsy-load`: scenarios submitted to the dispatch API, the ledger of what it sent, and the reports over it.
The owning contract is [load](../../contracts/load/README.md).

## Entry points

`dsy-load` has the commands `validate`, `plan`, `run`, `control`, `status`, `summary`, `reconcile`, `aggregate` and `calibrate`, each a module under `commands/`.
`dsy-load aggregate` builds the aggregate-only job of a finished batch.
Exit codes are 0 ok, 1 a check failed, 2 usage, 3 stub and 4 refused.

## Commands

```sh
nix develop -c uv run --frozen dsy-load --help
nix develop -c uv run --frozen pytest packages/loadgen -q -rs
```
