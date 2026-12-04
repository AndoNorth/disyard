# Checkpoint contract

Owner epic: #18 (checkpoint and resume for long-running jobs).
Version: 1, in [VERSION](VERSION).
The [Consumers](#consumers) section names who reads each part.

A guest of a checkpointed simulate task writes its state to files, tells the worker about each file on stderr, and can start again from one.
This directory pins what crosses between that guest and the worker: the two mounts, the `CHECKPOINT` line, the atomic write rule, the stop marker and the format version.
Where a checkpoint is stored, its key and its retention belong to [contracts/artifact](../artifact/README.md), and the guest rules it extends belong to [contracts/workload](../workload/README.md).
The schemas are generated from the models of `dsy_runtime.checkpoint_models` and never edited by hand, with `python -m dsy_runtime.gen`.

## Mounts

| Mount | Access | Holds |
| --- | --- | --- |
| `/ckpt` | read-write | one attempt's scratch: the files the guest checkpoints and the stop marker |
| `/resume` | read-only | the one checkpoint file restored for this attempt, under the `path` its line named, and absent when the task starts from its beginning |

A guest that finds no `/resume` starts from the beginning.
[layout.yaml](layout.yaml) holds these values, the marker name, the temp suffix, the object cap and where the interval and the segment come from, with schema [meta.schema.json](meta.schema.json).
No lane types them again.

## The CHECKPOINT line

A guest prints one stderr line per checkpoint, `CHECKPOINT ` followed by compact JSON with the keys in sorted order and no whitespace, with schema [line.schema.json](line.schema.json).

| Field | Rule |
| --- | --- |
| `sequence` | the position among the checkpoints of one attempt, counting from 1 without a gap |
| `progress` | a number from 0 to 1, the share of the task done at this checkpoint |
| `path` | the file, relative to `/ckpt`, clean (no leading `/`, no `.` or `..` segment), never a `.tmp` name or the marker |
| `sha256` | the lower-case hex digest of the file's bytes |
| `format_version` | a positive integer, a format the module's build info lists in `checkpoint_formats.reads` |

Any stderr line that starts with `CHECKPOINT` must be a checkpoint line, and every other line is free output, as for `HEARTBEAT`.
A file may hold at most `object_cap_bytes` of [layout.yaml](layout.yaml), the checkpoint cap of `contracts/artifact/staging.yaml`.
The worker stores the file as the data object of a checkpoint in the key of `contracts/artifact`, and the reference it reports is named `object_name` of the layout, so `path` is a name inside the guest's mount and never a store name.

## The atomic write rule

A guest writes `<name>.tmp` inside `/ckpt`, flushes it, renames it to `<name>`, and only then prints the line.
So a line never names a file that can be half written, and a kill between the write and the rename leaves a `.tmp` file that no line names.
The worker uploads the file a line names, verifies its digest first, and ignores every file that no line names.

## The stop marker

The worker creates `/ckpt/.stop` to end a segment or to pause a task, and a guest polls it between units of work.
A guest that sees it writes a last checkpoint, prints its line and exits 0, and the exit class is `stopped` of [contracts/workload](../workload/exit-classes.yaml).
A guest that ignores the marker is killed by the worker after a bounded wait, and the previous checkpoint stands.

## Interval and segment

The guest learns its interval as `checkpoint.interval_s` of `/in/input.json`, and the segment length is `segment_s` of the task input of [contracts/activity](../activity/README.md), which the worker enforces with the marker.
Both are set per checkpointed simulate task in [contracts/job](../job/README.md).

## Loader

`check.sh <file> [--as line|meta]` validates one file and exits 0 when it is valid, 1 with `reason: <code>: <detail>` on stderr when it is not, and 2 on usage.
A `.json` file is the JSON after the word of one line, a `.stderr` file is guest output whose lines must run from sequence 1 without a gap, and a `.yaml` file is [layout.yaml](layout.yaml).

| Reason | Meaning |
| --- | --- |
| `schema-violation` | a field is missing, unknown, out of range or of the wrong shape |
| `bad-line` | a line does not match the pattern, or its JSON has whitespace, unsorted keys or is broken |
| `path-not-relative` | the path is absolute, leaves `/ckpt`, or names a temp file or the marker |
| `sequence-order` | the sequences of a guest's lines do not run from 1 by one |
| `cap-mismatch` | the layout's object cap is not the checkpoint cap of the artifact contract |
| `unknown-exit-class` | the layout names an exit class that the workload table lacks, which no layout file can show, so a test of the loader covers it and no vector does |

`vectors/line/`, `vectors/stderr/` and `vectors/meta/` hold valid files and invalid ones in a directory named after the reason.
`packages/runtime/tests/test_checkpoint_contract.py` runs every one, and fails when a vector stops giving its result.

## Consumers

| Consumer | Reads |
| --- | --- |
| #11 guests (`paced_sim`) | the mounts, the line, the atomic write rule, the marker and the interval |
| #10 Kubernetes workers | the mounts, the line parser, the marker and the layout values |
| #6 workflow engine | the format version, the sequence and the segment |
| #15 failure scenarios | the marker and the line, to kill a worker between a write and its upload |
| #16 soak and characterization | the line, for the cost of a checkpoint |

## Changing it

The rule for changing this contract once pinned is in [Changing a contract](../../docs/contracts.md#changing-a-contract).
A change to a field of the line or to a mount bumps the version in `VERSION`.
