# Workflow worker

The workflow worker service, `python -m dsy_workflow.service`, deployed in `dsy-control` on the infra pool.
One process runs the workflow worker of one build, its control activity worker on `dsy-control-<build id>` and the reaper's Schedule worker.
Module: `workflow-worker`.
Diagram: [workflow-worker.drawio.svg](workflow-worker.drawio.svg), the module for one build id, its Secrets, the logins and a second build during a rollout.
Sizing: [worker-bounds.drawio.svg](worker-bounds.drawio.svg), how the service's bounds on workflow tasks and cached workflows held 2,000 open jobs in 256 MiB and 500m, and [Memory](#memory), why the pod now has 320 MiB.

## Files

| File | Holds |
| --- | --- |
| `module.yaml` | the module manifest: the pod at 320 MiB of memory, requests equal to limits, and the nominal entry of the login resource |
| `Tiltfile.module` | the image build, the two Secrets, the login resource, the Deployment of the build id and the promotion of the build |
| `image.sh`, `Dockerfile` | the image: wheels of the workspace packages built on the host, over the third-party packages that `uv.lock` pins by hash, on the pinned `python` image of `deploy/versions.yaml` |
| `logins.sh`, `logins.py` | the service logins in the app database, whose passwords reach the server as SCRAM verifiers, and the render of the Secrets |
| `test_render.py`, `test_logins.py` | the render tests, offline through `tilt alpha tiltfile-result`, and the integration tests of the logins against a migrated database |

## Memory

The pod has 320 MiB, requests equal to limits.
What the worker holds grows with the open jobs until its cache of 150 workflows, `CACHED_WORKFLOWS` of `dsy_workflow.service`, is full, and a job out of the cache holds nothing in the worker until its next task replays its history.

The [72 h soak](../../docs/characterization/soak-2026-12-20.md) measured, from the cAdvisor working set of the pod:

| Reading | Working set |
| --- | --- |
| No job open | about 214 MiB |
| About 250 jobs going live within one minute, at each flood burst | a rise of 21 to 25 MiB within that minute |
| 1,000 jobs live in the max-load window | 224 to 253 MiB, median 238 MiB |
| Hours 0 to 72 | no drift |

At 256 MiB the max-load window left less room than one such rise, and the worker was OOM-killed once, 43.5 h in, after its working set rose from 238 to 252 MiB within one minute at 1,000 live jobs.
320 MiB leaves about 70 MiB over the highest reading, nearly three times the largest rise, and the `ci` infra node still holds two builds with 82 MiB to spare.

## Build id

The build id is `DSY_BUILD_ID` when it is set, and the short commit otherwise.
An export with no commit needs `DSY_BUILD_ID`, and Tilt refuses to load without one.
The image carries it as `DSY_BUILD_ID`, and it names the Deployment `workflow-worker-<build id>`, the control queue and the worker deployment version.
It is a lower-case name of at most 40 letters, digits and inner dashes.

Each build runs as its own Deployment, so a second build runs beside the first during a rollout and the first is deleted only once it is drained.
Within one build the Deployment uses the `Recreate` strategy, because a surge pod does not fit the infra node.

## Promotion

The Tilt resource of the Deployment is `workflow-worker-<build id>`, and the resource `workflow-worker`, the one a profile enables, is the last step of the deploy.
Once the Deployment is ready it runs `python -m dsy_workflow.builds --kube-context kind-dsy promote <build id>` on the host, which:

1. waits until the build polls, and makes it current in the worker deployment, so Temporal gives it every new job
2. waits 30 s when another build was current, so a job that build was starting is counted
3. deletes the Deployment of each other build that no open job is pinned to, and keeps the others

It prints `current: <build id> (was <build id>|none)`, then `retired: <build id>` or `kept: <build id> pinned <n>` for each other build.
Without this step a deploy only added a Deployment: Temporal kept new jobs on the build made current before, and every older build stayed on the infra node, whose budget holds two builds.

A kept build runs until its pinned jobs end, and then this deletes it:

```sh
nix develop -c uv run --frozen python -m dsy_workflow.builds --kube-context kind-dsy retire
```

Run either by hand under the cluster lock, as a deploy does.

To build the image by hand:

```sh
DSY_BUILD_ID=<build id> deploy/workflow/image.sh <ref>
```

## Logins and Secrets

The group roles `dsy_workflow`, `dsy_artifacts` and `dsy_reaper` cannot log in, so the service has one login in each.

| Login | Group role | Used by | DSN variable |
| --- | --- | --- | --- |
| `workflow_worker_workflow` | `dsy_workflow` | `emit` | `DSY_WORKFLOW_DSN` |
| `workflow_worker_artifacts` | `dsy_artifacts` | `commit`, `index_checkpoint`, the cache activities and `build_index` | `DSY_ARTIFACTS_DSN` |
| `workflow_worker_reaper` | `dsy_reaper` | the reaper pass | `DSY_REAPER_DSN` |

Their passwords are generated on first use into `workflow-worker.logins.json` in the state directory of the cluster scripts, readable by its owner only, and never committed.
The Secret `workflow-worker-logins` holds the three DSNs, and the Secret `workflow-worker-store` holds `credentials.json` with the `workflow`, `indexer` and `reaper` store identities only, taken from `objectstore.credentials.json`.

Tilt runs `logins.sh apply` as the resource `workflow-worker-logins` once the migrations are applied, and the service starts after it.
It creates a missing login, and converges one whose password, attributes or membership differs: a login that inherits, has no superuser, role, database, replication or row-security bypass right and no expiry, and is a member of its group role only, with no admin option.
A second run prints every login `unchanged` and `changed: 0`.
`logins.sh check` exits 1 when a login differs or cannot log in with its password.

## Readiness

The service creates `/tmp/dsy-ready` once Temporal answers for namespace `dsy` and its workers have started, and removes it when it starts to drain.
A new process first removes a file that a killed one left on the `/tmp` volume, which outlives a container restart.
The readiness probe tests for the file, and the module is ready when the Deployment of the build is `Available`.
The log shows the three queues and the build id:

```sh
kubectl --context kind-dsy -n dsy-control logs deploy/workflow-worker-<build id>
```

## Changing the base image

Set `version` and `digest` of `images.python` in `deploy/versions.yaml`, keeping the Python minor of `requires-python`, then run `pytest deploy/workflow -v` and `scripts/tilt/run.sh ci` on a cluster.
