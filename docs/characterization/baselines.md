# Accepted baselines

The accepted baseline of each preset and host class: the committed reports that a later run of the same preset, node shape, load and host class is read against.
A row is accepted when the pull request that adds it merges, and a later baseline of the same preset and host class replaces its row.

`just soak run` starts only when a row's first two cells are its preset and the host class the preflight prints, so both cells are copied from the reports' headers.
`just characterize check` fails a row that is not the only one of its preset and host class, or that links a report that is missing, is not a baseline, or names another preset or host class.

| Preset | Host class | Reports |
| --- | --- | --- |
| soak | wsl-8c-23g | [throughput](2026-12-13-soak-throughput-d5465aa7.md), [latency](2026-12-12-soak-latency-5cc5e409.md) |
