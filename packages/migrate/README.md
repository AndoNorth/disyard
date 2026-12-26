# dsy-migrate

The migration runner of the application database: it discovers the `NNNN_*.sql` and repeatable `R__*.sql` files that the state packages carry, lints them, and applies them under an advisory lock.
The rules are in [the state contract](../../contracts/state/README.md).

## Entry points

- `python -m dsy_migrate apply|status|check --dsn DSN`: exit 0 ok, 1 refused, 3 database unreachable.
- `--allow-contract`: lets a change to an applied migration through.
- `--source DIR`: repeatable, replaces the installed packages' directories.
- `apply`, `check`, `discover`, `lint` and `status`: the same as a library.
- `fixtures.py`: a pytest plugin that gives a test a migrated database.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/migrate -q -rs
```
