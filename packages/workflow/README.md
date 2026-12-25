# dsy-workflow

The job workflow on Temporal, its control activities and worker service, and the models and the loader of the activity and Temporal contracts.
The contracts it loads are pinned in `contracts/activity/README.md` and `contracts/temporal/README.md`.

## State

The models (`dsy_workflow.models`), the loader `python -m dsy_workflow.contract --check FILE [--as NAME]` and the schema generator `python -m dsy_workflow.gen [--check]` are delivered.
The placer and the stubs are delivered too:

- `dsy_workflow.placement`: the `Placer` interface, `StaticPlacer` over the ci slots of `pools.yaml`, `ServicePlacer` over the placement service at `DSY_PLACEMENT_URL`, and the `place` local activity.
- `dsy_workflow.testing`: `placer_contract`, `FakePool` with `activity_contract`, and `FakeControl` with `control_activity_contract`, where `dsy_workflow.testing.control` pins the argument and result of each control activity.

The rest of the package is delivered as well:

- The pure rules: `ready`, `result`, `failures` and `budgets`.
- `dsy_workflow.activities`: the control activities.
- `dsy_workflow.job`: `JobWorkflow`, with `dsy_workflow.versioning` for its builds and the replay corpus in `corpus/`, whose rules are in `corpus/README.md`.
- `dsy_workflow.service`: the worker service, which `deploy/workflow/README.md` deploys.
- `dsy_workflow.harness`: the harness that runs smoke, restart and rollout jobs against a dev server or the cluster.
- `dsy_workflow.builds`: the promotion that ends a deploy of the workflow worker and the retirement of drained builds, run on the host with the `cluster` extra, as `deploy/workflow/README.md` says.

## Package data

`dsy_workflow/contract/` holds links to the contract files the package reads: the pinned failure class table, naming and pool table, and the exit classes, artifact failures, staging, registry and status files of the other contracts.
A built wheel carries the files themselves, so the package never reads a repository path.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/workflow -q
nix develop -c uv run --frozen pytest packages/workflow -v -k "placer_contract or activity_contract or control_contract"
nix develop -c uv run --frozen python -m dsy_workflow.contract --check FILE
nix develop -c uv run --frozen python -m dsy_workflow.gen --check
nix develop -c uv run --frozen python -m dsy_workflow.service
nix develop -c uv run --frozen python -m dsy_workflow.harness (--address HOST:PORT | --kube-context NAME) describe|smoke|restart|rollout
nix develop -c uv run --frozen python -m dsy_workflow.builds --kube-context NAME (promote BUILD_ID | retire)
```

`dsy_workflow.service` reads its configuration from the environment only and exits 2 when a variable is missing.
The harness exits 0 when every job finished, 1 when one did not, and 2 for a usage error or a command the tier refuses.
