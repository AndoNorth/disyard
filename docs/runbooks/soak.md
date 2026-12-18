# Soak runbook

How to run the soak and read what it wrote. The criteria are the 15 of the [baseline contract](../../contracts/baseline/README.md);
the load, timetable and abort rules are described in the [epic breakdown](../delivery/epics/24-characterization-soak.md).

## Commands

| Command | What it does |
| --- | --- |
| `nix develop -c just soak shakedown` | 30 minutes, one disruption, `rehearsal: true` |
| `nix develop -c just soak rehearsal` | 6 hours, three disruptions, `rehearsal: true` |
| `nix develop -c just soak run` | 72 hours, the weekend run |
| `nix develop -c just soak export --ledger <run id>` | exports the cluster's last hour into a new run folder and computes a result from it; repeat `--ledger` for each `dsy-load` run to reconcile |
| `nix develop -c just soak export <run folder>` | recomputes a run's result from its export alone, with no cluster |
| `nix develop -c just soak abort` | asks the run in progress to stop; it is recorded as an infrastructure abort, and the run cancels the jobs it submitted |

Add `--seed N` to a run to change the timetable. The same seed and length give the same timetable.

## What a run does

1. Takes the cluster lock for its whole length. A second run, and every other command that takes the lock, refuses while it is held; `just soak` names the holder and exits 4.
2. Runs the preflight of the harness. A failed finding refuses the run (exit 4). A warning stays in the result's notes and explains a failed criterion.
3. `run` also needs a row for the preset and host class in `docs/characterization/baselines.md`, whose first two cells are the preset and the host class. Without one it exits 4 and names the missing baseline.
   Copy the host class cell from the `host_class` of the baseline report's header, such as `wsl-8c-23g`; the preflight prints the same value on its `host class:` line.
   It also exits 4 when the patch template of step 7 cannot be used: a file named by `DSY_SOAK_PATCH_TEMPLATE` that is not a JSON job template, or a committed template that names a bundle the workload library no longer builds.
4. Scales each worker deployment to the pod count its preset gives the pool (the characterization sweeps leave the simulate pool at one pod, and a soak on one simulate slot starves everything behind its long job), waits for the pods to be Ready, then reads the replica count of each worker deployment, starts the `dsy-load` presets of the soak, and executes the timetable. Every minute it checks the slot counts, reads the host and the limit signals of each long-lived component, and looks for an abort request. Each disruption is marked on Grafana. C8 is judged over the last 15 minutes of the run only; the max-load window's backlog is long by design, and its readings stay in the C8 slice of `evidence.json` as information. At the end of the max-load window it stops the max-load load and cancels that load's open jobs, so the steady and flood loads, which leave little headroom over the platform's capacity, are not left behind a backlog for the rest of the run. A cancellation that fails is a note of the result, and its jobs are cancelled as [after an abort](#after-an-abort).
5. A slot count that differs from the one read at the start aborts the run, and so does a host that can no longer carry it ([infrastructure aborts](#infrastructure-aborts)). An abort stops the load, keeps the cluster up, still writes a result and cancels the jobs the run submitted, as described [after an abort](#after-an-abort).
6. Reads the scratch bucket `dsy-soakcheck` at hours 27 and 50 of a full run, when `DSY_SOAKCHECK_ENDPOINT` and `DSY_SOAKCHECK_CREDENTIALS` name the object store and a credentials file with an `admin` role.
7. Pauses the 60 h job of a full run once, at the time `pause.plan` picks from the seed, clear of every disruption and of the max-load window. A seeded fault pauses it, the slot is released, and after the hold the run resumes it with the patch template through the control API, as described in [the seeded fault](#the-seeded-fault) and [the patch template](#the-patch-template). The pause is marked on Grafana. Its record is `pause.json` in the run folder and is C14's `pause` evidence; a job that does not pause or run again in time aborts the run with the cause. The slot is read from the class gauges `dsy_admission_live_jobs` and `dsy_admission_paused_jobs`, which count the long class as a whole, and the jobs that went ahead from `dsy_admission_admitted_total` and the ledgers of the long presets.
8. Exports the evidence every 6 hours and once more at the end, as described under [Evidence](#evidence). A cluster whose Temporal retention is not longer than 6 hours refuses the run (exit 4), since a closed workflow could expire between two exports. Before the last export it stops each load that is still sending with SIGTERM and gives it 30 s before it kills it. The load sends no new call and exits once every call it sent is answered in its ledger, so the final reconcile finds no call that the stop cut.
9. Computes the 15 criteria from the final export and writes the result.

## The seeded fault

A full run starts the `soak-long-60h` preset through `python -m dsy_characterize.soak.fault` instead of `dsy-load run`.
It submits the same job on the load's own bundle, with one edit to `paced_sim`: it raises at the first slice that ends at or after the planned pause.
The first line of `soak-long-60h.log` in the run folder names that instant.
The task's retry starts from its last checkpoint and raises before it writes another, so the job pauses with that checkpoint kept.
The instant is on the wall clock, not a simulated second, because the job's simulated time trails the run by its start delay and by every retry.
A rehearsal, and a run that plans no pause, start the preset unchanged.

## The patch template

A full run resumes the 60 h job with [`patch-template.json`](../../packages/characterize/src/dsy_characterize/soak/patch-template.json), unless `DSY_SOAK_PATCH_TEMPLATE` names another JSON job template.
The committed template is the job's own template from the `soak-long-60h` preset, with its compile task on the patched bundle: the workload library under its own variant, with the checkpoint formats that `paced_sim` reads declared, as every `dsy-load` bundle declares them, so the recompiled module reads the checkpoint the pause kept.
Before the resume, the run uploads the patched bundle to the long tenant through the dispatch API; a template that names any other bundle needs that bundle uploaded already.
The bundle is addressed by the hash of the library's sources, so a change to `dsy_workloads` or `dsy_kernel` changes the template, and a unit test fails until it is written again with `nix develop -c uv run --frozen python -m dsy_characterize.soak.patch`.

## Infrastructure aborts

The monitor reads the host every minute and aborts the run as `infrastructure`, with the reading as its evidence, when:

| Reading | Aborts when |
| --- | --- |
| Available memory of the host, from `/proc/meminfo` | under 512 MiB |
| The kind nodes' disk (the Docker root directory), the stores' volumes (the preset's `data_dir`) and the run folder | over 90 percent used, as `df` counts it |
| The time of day against the run's own clock, between two readings | moved by 60 s or more, the shortest heartbeat timeout of `contracts/temporal/pools.yaml`: the host slept or its clock was set |
| The Docker daemon of the current Docker context | its process differs from the one at the start, or it does not answer `/_ping` on its socket within 20 s |

The thresholds are the constants of `packages/characterize/src/dsy_characterize/soak/abort.py`, starting values that the rehearsal tunes.
`monitor/setup.json` names what is watched and anything that could not be found to watch, such as a Docker context with no local socket.

The same minute reads each long-lived component in the `dsy-` namespaces: whether a container was OOM killed since the run started, and the `memory.events` `max` counter of its pods through the node readers.
An OOM kill is marked on Grafana as `limit: <component> oom_killed` and noted in the result.
A component is named by its `app.kubernetes.io/name` label, with its `app.kubernetes.io/component` label when it has one, such as `temporal-history`.

### After an abort

A run that exits 5 stops the load tools, so no job is submitted afterwards, and once its final export is read it cancels the open jobs of each `dsy-load` preset it started, one preset after another. The export comes first so it holds the jobs as the abort left them. A later run's preflight refuses an open job, and the cancellation leaves none.
Each cancellation is a note of `soak-result.md` with the counts of the control command: `applied` jobs were cancelled at once, `requested` jobs are running workflows asked to cancel, and `noop` jobs had already ended.

A cancellation that failed is a note too. Cancel that preset's jobs before anything else runs on the cluster:

```sh
nix develop -c just load-test control <run folder name>-<preset> cancel --sample 1.0 --seed 1
```

Each preset's ledger is named after the run folder, with the preset's name after it.
A run also needs a green smoke no older than 24 h, which `scripts/characterize-preflight.sh --record-smoke` records.

## Where the output is

A folder under `$DSY_CHARACTERIZE_DATA` (default `~/.local/share/disyard/characterize`) named by the run id (a later run of the same mode, commit and day gets `-2`, `-3` after it) holds `timetable.json`, `disruptions.json`, `pause-plan.json` and `pause.json` (full runs), `exports/`, `evidence.json` and `manifest.json` of the final export, `soak-result.json` and `soak-result.md` (from [the template](../characterization/templates/soak-results.md)).
The folder is refused inside the working copy, so an export never lands in the repository.
Check a result with `contracts/baseline/check.sh <file> --as soak`.
The monitor's readings are in `monitor/`: `host.jsonl` holds every host reading, written before it is judged, and `components.jsonl` the components' counters and OOM kills with the errors of each read, which `abort.component_evidence` turns into C5's `memory_events_max` and `oom_killed`.

Exit codes: 0 every criterion passed, 1 a criterion failed, 2 usage, 4 refused, 5 aborted.

## Evidence

Each export is a folder `exports/<seconds>s/` of the run folder, named by the seconds since the start. It holds:

- `evidence.json`, one slice per criterion id, which the criteria read.
- `series/` and `instant/`, every Prometheus answer a slice was computed from, with its query.
- `sql/`, every answer of the application database, with its query.
- `ledgers/<run id>/`, a copy of each `dsy-load` ledger with the `reconcile.json` of `dsy-load reconcile`, which runs on the copy so the ledger of a running load is only read.
- `verify.json`, a seeded sample of up to 20 jobs of each load that writes a digest list, their summary against the digests their seeds give on this host.
- `temporal/workflows.json`, the workflows closed since an hour before the previous export and those still open, and `temporal/history/<job id>.json` for the long jobs and the jobs C1 and C2 name.
- `monitor/components.jsonl` and `monitor/host.jsonl`, the monitor's readings up to the export, with the `memory.events` samples; C5 reads its components from them, and C11 reads the stores' volume from them when the kubelet has no volume gauge.
- `kube/pods.json`, the pods and their labels, which name the component of each pod in the cAdvisor and kube-state-metrics series as the monitor names it. A component with no working set series, such as a completed job, is listed in C5's `unmeasured`.
- `snapshot.json`, the git sha, the hash of `deploy/versions.yaml`, the slot counts, the caps and quotas of the soak profile and the objects of the scratch bucket.
- `manifest.json`, each item with its size and the time range it covers in seconds since the start, `gaps` with the reason for each criterion it could not read, and `missing` for each other item it could not write.

The final export also writes its `evidence.json` and `manifest.json` to the run folder, and `just soak export <run folder>` recomputes the result from those alone.
A criterion with no slice is recorded as an abort with an infrastructure cause naming it and the reason, so a run with a gap exits 5 and says which criteria were not read and why.
An export that fails mid-run is a note in the result; the next export reads the run again from its start.

## A failed criterion

A failure is a defect unless an abort cause or a preflight warning is in the run, then it is explained. File each defect as a revisit of the epic that owns the behaviour and link it in the write-up.
