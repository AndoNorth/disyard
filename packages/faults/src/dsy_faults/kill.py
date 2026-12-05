"""The T1 kill: runs a real service as a child, kills it with SIGKILL once an observed effect is
present, and restarts it.

The wrappers at the end let the container handle of `dsy_itest` and the helpers of
`dsy_clusterkit` be called through the `Cluster` interface. They take those objects as arguments
and import neither package, so neither is edited or depended on.
"""

import os
import signal
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from .cluster import Observation, State
from .errors import DeadlineExceeded, FaultsError, NotFound, ObservedStateNeverReached
from .wait import wait_for


@dataclass(frozen=True)
class Process:
    """A service to run as a child. `serving` reads whether it answers."""

    argv: Sequence[str]
    serving: State
    env: Mapping[str, str] = field(default_factory=dict)
    cwd: str | None = None


@dataclass(frozen=True)
class Killed:
    effect: Observation
    exit_status: int
    served_again: Observation


def _start(process: Process) -> subprocess.Popen:
    return subprocess.Popen(
        list(process.argv),
        env={**os.environ, **process.env},
        cwd=process.cwd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _stop(child: subprocess.Popen) -> None:
    if child.poll() is None:
        child.kill()
    child.wait()


def kill_at(
    process: Process,
    observed: State,
    deadline_s: float,
    serve_deadline_s: float | None = None,
    poll_s: float = 0.05,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Killed:
    """Starts `process`, waits for it to serve and for `observed`, sends SIGKILL, starts it again
    and waits for it to serve.

    Raises `ObservedStateNeverReached` without killing when `observed` does not appear within
    `deadline_s`, and `FaultsError` when the child did not die of the signal. The restarted child
    is stopped before this returns.
    """
    serve_for = deadline_s if serve_deadline_s is None else serve_deadline_s
    child = _start(process)
    try:
        wait_for(process.serving, serve_for, poll_s, clock, sleep)
        try:
            effect = wait_for(observed, deadline_s, poll_s, clock, sleep)
        except DeadlineExceeded as late:
            raise ObservedStateNeverReached(late.state, late.deadline_s, late.last) from None
        child.send_signal(signal.SIGKILL)
        status = child.wait()
    except BaseException:
        _stop(child)
        raise
    if status != -signal.SIGKILL:
        raise FaultsError(f"the child exited with status {status}, not by SIGKILL")
    again = _start(process)
    try:
        served = wait_for(process.serving, serve_for, poll_s, clock, sleep)
    finally:
        _stop(again)
    return Killed(effect, status, served)


class ContainerCluster:
    """Node stop and start of the `Cluster` interface over the container handles of `dsy_itest`,
    each with `stop()` and `start()`, and `pause()` and `resume()` where the container has them."""

    def __init__(self, containers: Mapping[str, object]):
        self._containers = dict(containers)

    def _get(self, node: str):
        try:
            return self._containers[node]
        except KeyError:
            raise NotFound("node", node) from None

    def node_stop(self, node: str) -> None:
        self._get(node).stop()

    def node_start(self, node: str) -> None:
        self._get(node).start()

    def node_pause(self, node: str) -> None:
        self._get(node).pause()

    def node_resume(self, node: str) -> None:
        self._get(node).resume()


class ClusterkitCluster:
    """Rollout restart of the `Cluster` interface over `dsy_clusterkit.kubectl`, a function of a
    kube context and its arguments that returns the output. Deployments are `namespace/name`."""

    def __init__(self, context: str, kubectl: Callable[..., str]):
        self.context = context
        self._kubectl = kubectl

    def rollout_restart(self, deployment: str) -> int:
        namespace, _, name = deployment.partition("/")
        try:
            self._kubectl(
                self.context, f"--namespace={namespace}", "rollout", "restart", f"deployment/{name}"
            )
            generation = self._kubectl(
                self.context,
                f"--namespace={namespace}",
                "get",
                f"deployment/{name}",
                "-o",
                "jsonpath={.metadata.generation}",
            )
        except subprocess.CalledProcessError as error:
            if "NotFound" in (error.stderr or ""):
                raise NotFound("deployment", deployment) from None
            raise FaultsError(f"rollout restart {deployment} failed: {error.stderr}") from None
        return int(generation)
