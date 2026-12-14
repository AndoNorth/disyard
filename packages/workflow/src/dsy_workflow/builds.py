"""`python -m dsy_workflow.builds --kube-context NAME (promote BUILD_ID | retire)`.

The workflow worker builds deployed in the cluster of a kube context, driven from the host through a
port-forward to the Temporal frontend bound to 127.0.0.1. Needs the `cluster` extra.

`promote BUILD_ID` ends every deploy of the module: it makes the build current, then deletes the
Deployment of each other deployed build that no open job is pinned to. `retire` deletes the
Deployment of each deployed build, the current one aside, that no open job is pinned to, for a
build that still had pinned jobs when its successor was promoted.

`promote` prints `current: BUILD (was BUILD|none)` and `retire` prints `current: BUILD`, then each
prints one `retired: BUILD` line per deleted build and one `kept: BUILD pinned N` line per build
left with N open pinned jobs. Exit 0 when done, kept builds included, 1 when the build never
polled, no build is current for `retire`, Temporal did not answer or a delete failed, and 2 for a
usage error.
"""

import argparse
import asyncio

from dsy_clusterkit import CONTROL, INFRA, Forward, kubectl
from dsy_temporal.client import connect

from . import versioning
from .contract import naming

WORKER_LABEL = "app.kubernetes.io/name=workflow-worker"


def deployed(context: str) -> list[str]:
    """The build ids of the workflow worker Deployments in the cluster of the kube context."""
    listed = kubectl(
        context,
        f"--namespace={CONTROL}",
        "get",
        "deployments",
        "-l",
        WORKER_LABEL,
        "-o",
        "jsonpath={.items[*].metadata.labels.dsy\\.dev/build-id}",
    )
    return listed.split()


async def run(context: str, command: str, build_id: str | None) -> list[str]:
    forward = Forward(context, INFRA, "svc/temporal-frontend", 7233)
    await asyncio.to_thread(forward.open)
    try:
        client = await connect(
            f"127.0.0.1:{forward.port}", naming().namespace, check_namespace=True
        )
        builds = await asyncio.to_thread(deployed, context)
        delete = versioning.kubectl_delete(context)
        if command == "promote":
            done = await versioning.promote(client, build_id, builds, delete)
            head = f"current: {done.current} (was {done.previous or 'none'})"
            retired, kept = done.retired, done.kept
        else:
            now = await versioning.current(client)
            if now is None:
                raise RuntimeError("no build is current, so none is retired")
            head = f"current: {now}"
            retired, kept = await versioning.retire_drained(client, builds, delete)
    finally:
        await asyncio.to_thread(forward.close)
    return [
        head,
        *(f"retired: {d.build_id}" for d in retired),
        *(f"kept: {d.build_id} pinned {d.pinned}" for d in kept),
    ]


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="python -m dsy_workflow.builds")
    top.add_argument("--kube-context", required=True, metavar="NAME")
    commands = top.add_subparsers(dest="command", required=True)
    commands.add_parser("promote").add_argument("build_id", metavar="BUILD_ID")
    commands.add_parser("retire")
    return top


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    lines = asyncio.run(run(args.kube_context, args.command, getattr(args, "build_id", None)))
    for line in lines:
        print(line, flush=True)


if __name__ == "__main__":
    main()
