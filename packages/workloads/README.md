# dsy-workloads

The workloads that a simulate task runs inside the guest, and the bundle that the compile task builds them from.
The guest contract they follow is pinned in `contracts/workload/README.md`.

## State

`dsy_workloads.main` is the entry module, and its `Run` export reads `/in/input.json` and dispatches on `workload`.
An unknown workload writes `/out/error.json` with the code `unknown-workload` and exits 1.
The level 0 workloads of `level0.py` write the blocks that `dsy_kernel` generates to `results.xml`.
`level1.py` holds the level 1 workloads, and `fault.py` the fault modes, one per class of the simulate pool, with `bad_block` the one that exits 0 after writing a results document the host refuses.
`paced_sim.py` holds `paced_sim`, which runs `sim_seconds` of simulated time at `pace` simulated seconds per real second and sleeps the rest of each real second, so its duty cycle is low. It checkpoints every `checkpoint.interval_s` real seconds in format 1 (`{"second", "state"}`), resumes from `/resume`, and ends with a last checkpoint when `/ckpt/.stop` appears. `duty_pct` (1 to 4) sets the mixing rounds per simulated second, so the work of a slice, and so the result, follows it, and `pace` never changes the result.
`bundle.write(out, variant)` adds a `VARIANT` marker file, so variants hold the same modules and differ in source hash.
No module has a stub, so every `STUBBED` is empty, and `tests/test_stubs.py` fails on a name that raises the stub error without being listed there.

## Commands

```sh
nix develop -c uv run --frozen python -m dsy_workloads.bundle --out DIR [--variant NAME]
nix develop -c uv run --frozen pytest packages/workloads -q -rs
```
