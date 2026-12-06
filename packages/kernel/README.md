# dsy-kernel

The deterministic kernel of the workloads: the generators, the expected blocks and digests, and the `dsy.sim.v1` format rules that the host checks and the guest share.
The format it follows is pinned in `contracts/workload/README.md`.

## State

`format` holds the value formats and the document rules of `dsy.sim.v1`, and the contract loader of `dsy_runtime` calls it for `results.xml`.
`expected` holds the blocks and digest a workload must write, and `python -m dsy_kernel.check results|summary` checks a result or an aggregate summary against them.
`paced` holds the state machine of `paced_sim`, a pure function of the seed, the weight and the simulated second.
`checkpoint` holds the guest side of `contracts/checkpoint`: the atomic write and its line, the `/resume` read and the stop marker poll.
No module has a stub, so every `STUBBED` is empty, and `tests/test_stubs.py` fails on a name that raises the stub error without being listed there.

## Standard library only

The same modules run on host Python 3.13 and inside a guest on CPython 3.14, where no package is installed.
The package declares no dependency, and `tests/test_stdlib_only.py` fails on any import outside the standard library.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/kernel -q -rs
```
