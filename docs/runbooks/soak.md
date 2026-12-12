# Soak runbook

How to run the soak and read what it wrote. The criteria are the 15 of the [baseline contract](../../contracts/baseline/README.md);
the load, timetable and abort rules are described in the [epic breakdown](../delivery/epics/24-characterization-soak.md).

## Commands

| Command | What it does |
| --- | --- |
| `nix develop -c just soak shakedown` | 30 minutes, one disruption, `rehearsal: true` |
| `nix develop -c just soak rehearsal` | 6 hours, three disruptions, `rehearsal: true` |
| `nix develop -c just soak run` | 72 hours, the weekend run |
| `nix develop -c just soak export <run folder>` | recomputes a run's result from its `evidence.json`, with no cluster |
| `nix develop -c just soak abort` | asks the run in progress to stop; it is recorded as an infrastructure abort |

Add `--seed N` to a run to change the timetable. The same seed and length give the same timetable.

## What a run does

1. Takes the cluster lock for its whole length. A second run, and every other command that takes the lock, refuses while it is held; `just soak` names the holder and exits 4.
2. Runs the preflight of the harness. A failed finding refuses the run (exit 4). A warning stays in the result's notes and explains a failed criterion.
3. `run` also needs a row for the preset and host class in `docs/characterization/baselines.md`, whose first two cells are the preset and the host class. Without one it exits 4 and names the missing baseline.
   Copy the host class cell from the `host_class` of the baseline report's header, such as `wsl-8c-23g`; the preflight prints the same value on its `host class:` line.
   It also exits 4 when the patch template of step 7 cannot be used: a file named by `DSY_SOAK_PATCH_TEMPLATE` that is not a JSON job template, or a committed template that names a bundle the workload library no longer builds.
4. Reads the replica count of each worker deployment, starts the `dsy-load` presets of the soak, and executes the timetable. Every minute it checks the slot counts, reads the limit signals and looks for an abort request. Each disruption is marked on Grafana.
5. A slot count that differs from the one read at the start aborts the run. An abort stops the load, keeps the cluster up and still writes a result.
6. Reads the scratch bucket `dsy-soakcheck` at hours 27 and 50 of a full run, when `DSY_SOAKCHECK_ENDPOINT` and `DSY_SOAKCHECK_CREDENTIALS` name the object store and a credentials file with an `admin` role.
7. Pauses the 60 h job of a full run once, at the time `pause.plan` picks from the seed, clear of every disruption and of the max-load window. A seeded fault pauses it, the slot is released, and after the hold the run resumes it with the patch template through the control API, as described in [the patch template](#the-patch-template). The pause is marked on Grafana. Its record is `pause.json` in the run folder and is C14's `pause` evidence; a job that does not pause or run again in time aborts the run with the cause. The slot is read from the class gauges `dsy_admission_live_jobs` and `dsy_admission_paused_jobs`, which count the long class as a whole, and the jobs that went ahead from `dsy_admission_admitted_total` and the ledgers of the long presets.
8. Computes the 15 criteria from the evidence and writes the result.

## The patch template

A full run resumes the 60 h job with [`patch-template.json`](../../packages/characterize/src/dsy_characterize/soak/patch-template.json), unless `DSY_SOAK_PATCH_TEMPLATE` names another JSON job template.
The committed template is the job's own template from the `soak-long-60h` preset, with its compile task on the patched bundle: the workload library under its own variant, with the checkpoint formats that `paced_sim` reads declared, as every `dsy-load` bundle declares them, so the recompiled module reads the checkpoint the pause kept.
Before the resume, the run uploads the patched bundle to the long tenant through the dispatch API; a template that names any other bundle needs that bundle uploaded already.
The bundle is addressed by the hash of the library's sources, so a change to `dsy_workloads` or `dsy_kernel` changes the template, and a unit test fails until it is written again with `nix develop -c uv run --frozen python -m dsy_characterize.soak.patch`.

## Where the output is

A folder under `$DSY_CHARACTERIZE_DATA` (default `~/.local/share/disyard/characterize`) named by the run id holds `timetable.json`, `disruptions.json`, `pause-plan.json` and `pause.json` (full runs), `soak-result.json` and `soak-result.md` (from [the template](../characterization/templates/soak-results.md)).
Check a result with `contracts/baseline/check.sh <file> --as soak`.

Exit codes: 0 every criterion passed, 1 a criterion failed, 2 usage, 4 refused, 5 aborted.

## Evidence

The criteria read the `evidence.json` of the run folder, one slice per criterion id. Until a scheduled export writes that file, a criterion with no slice is recorded as an abort with an infrastructure cause naming it, so a run without evidence exits 5 and says which criteria were not read.

## A failed criterion

A failure is a defect unless an abort cause or a preflight warning is in the run, then it is explained. File each defect as a revisit of the epic that owns the behaviour and link it in the write-up.
