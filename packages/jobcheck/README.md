# dsy-jobcheck

The job validator: every pass over a document, in a fixed order, as one report of findings.
The rules are the [job contract](../../contracts/job/README.md).

## Entry points

- `validate`: runs the graph, limits, references, resources and resolver passes and returns the report.
- `StaticResolver`: resolves bundle and index references from files, so a check needs no cluster.
- The passes live in `graph.py`, `limits.py`, `references.py`, `resources.py` and `resolver.py`.

The command line over it is [dsy-jobtools](../jobtools/README.md).

## Commands

```sh
nix develop -c uv run --frozen pytest packages/jobcheck -q -rs
```
