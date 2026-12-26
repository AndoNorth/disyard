# dsy-jobtools

The command line of the job model: `validate`, `plan` and `patch-check` over files, plus a benchmark of checking and binding the jobs of one template.
Exit codes are 0 ok, 1 invalid or incompatible and 2 usage or unreadable input, and nothing is read from the network.
The rules are the [job contract](../../contracts/job/README.md).

## Entry points

- `python -m dsy_jobtools`: the command line (`cli.py`).
- `python -m dsy_jobtools.bench`: the cost of checking and binding the jobs of one template.

## Commands

```sh
nix develop -c uv run --frozen python -m dsy_jobtools --help
nix develop -c uv run --frozen pytest packages/jobtools -q -rs
```
