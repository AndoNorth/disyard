# dsy-jobexamples

The example library of the job contract: the example jobs, the parameter vectors and the generator, plus the golden plans compiled from them.
The vectors live in [contracts/job/vectors](../../contracts/job/README.md).

## Entry points

- `examples`, `load`, `generate` and `seed_list`: read the examples and produce parameter lists.
- `golden.py`: rewrites the golden plan bytes and hashes.

## Commands

```sh
nix develop -c uv run --frozen python -m dsy_jobexamples.golden --check
nix develop -c uv run --frozen pytest packages/jobexamples -q -rs
```

Without `--check` the golden command rewrites `vectors/plans/1/`.
