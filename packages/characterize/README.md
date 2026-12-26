# dsy-characterize

The system characterization harness: the typed model of the baseline reports, the registry of characterization points and the drivers that run them against a cluster.
The reports are pinned by the [baseline contract](../../contracts/baseline/README.md), and the method is in [characterization](../../docs/characterization/README.md).

## Entry points

- `registry.py`: `REGISTRY` and `register`, the point table that `python -m dsy_characterize` reads.
- `points/`: one module per characterization point, such as compile, aggregate and the control plane.
- `nodesize/`: the node-size table and its rows.
- `soak/`: the soak result and its 15 criteria.
- `harness/`: the drivers, the preflight, the cgroup and node readers.

## Commands

```sh
nix develop -c just characterize <args>
nix develop -c just soak <args>
nix develop -c uv run --frozen pytest packages/characterize -q -rs
```

`just characterize` and `just soak` need a running cluster and take the cluster lock, see [dev setup](../../docs/dev-setup.md).
