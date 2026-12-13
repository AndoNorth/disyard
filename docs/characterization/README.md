# Characterization

The measured numbers of the platform on its fixed cluster, in one dated report each, and the results of the soak run.
Nothing here is a claim until a run wrote it: this folder holds the format and, as the runs finish, their reports.

## What a report is

A report holds one characterization point or one node-size row on one preset and one host class.
Its format is the [baseline contract](../../contracts/baseline/README.md): a header with the host, the settings and the seeds, the measurements with their percentiles and the query that produced each, the repeats and the noise flag, the environment flags, a comparison with the previous baseline, and the correctness invariants.
A report that breaks an invariant (a job lost or doubled, a cap exceeded) is a failure report and never a baseline.
A run compares only with a run of the same preset, node shape, load and host class, so a number never crosses machines, cluster sizes or loads.

## Where files live

| File | Holds | Written by |
| --- | --- | --- |
| `<date>-<preset>-<point>-<git sha>.json` and `.md` | one report, and its Markdown render | the run that measured it, committed in its pull request and not edited afterwards |
| `<date>-<preset>-<point>-<git sha>.detail.md` | the run's own account beside its report, which the check does not read: for a node-size row the Temporal `memory.events` series, job counts and memory peaks; for the throughput point the saturation table beside `burst-2k` and the slot counts not run; for the latency point the percentiles of each load and the series that is not measured | the node-size run, `platform_report` for the whole-platform row, or the publish step of a throughput or latency point |
| `node-sizes.md` | the node-size table and the host statement | the node-size lane |
| `points.md` | what each characterization point measures | the points lane |
| `baselines.md` | the accepted baseline for each preset and host class | the first baseline run |
| `soak-<date>.md` and `.json` | the soak write-up and its result with the 15 criteria | the soak run |

Raw data of a run stays outside the repository, in one folder per run under `$DSY_CHARACTERIZE_DATA` (default `~/.local/share/disyard/characterize`); a path inside the working copy is refused. Only small files are committed here.

## Running

`just characterize --list` names the points and `just characterize <point>` runs one against the running cluster.
`just soak shakedown`, `just soak rehearsal` and `just soak run` run the soak.
Both recipes take the cluster lock. A `just characterize` point exits 3 while it is a stub, which only `nodesize-platform` still is. The soak is described in the [soak runbook](../runbooks/soak.md).
A full run is on demand and on the `soak` preset only, on a quiet host.
