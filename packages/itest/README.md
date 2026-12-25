# dsy-itest

The one helper that starts the containers of the integration tier: a session takes the host-wide lock files it declares, so the host never runs more than two such containers whatever the number of pytest workers.
Every container carries the run label, and closing a session removes the containers that carry its label.
The tiers are in [the test ladder](../../docs/acceptance-ladder.md#tiers).

## Entry points

- `session.py`: the session, its lock files and the container lifecycle.
- `fixtures.py`: the pytest plugin that exposes the session, registered by the package entry point.
- `wheels.py`: the workspace wheels, built once per run and installed into clean virtual environments.

## Commands

```sh
nix develop -c just itest <domain>
nix develop -c uv run --frozen pytest packages/itest -q -rs
```
