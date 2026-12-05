"""The interface a scenario calls to disturb and read a cluster.

Every injection waits on an observed state through `wait_for`, never on a duration: the deadline is
the
bound a catalogue entry derives from the contracts, and a wait that passes it raises
`DeadlineExceeded`
carrying the last state read.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class Pod:
    name: str
    namespace: str
    uid: str
    node: str | None
    phase: str
    labels: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Observation:
    satisfied: bool
    detail: str


@dataclass(frozen=True)
class State:
    """A named condition and the probe that reads it. `probe` returns what it saw each time it is
    called."""

    name: str
    probe: Callable[[], Observation]


@dataclass(frozen=True)
class Alert:
    name: str
    state: str
    active_since: str | None


@runtime_checkable
class Cluster(Protocol):
    def delete_pod(self, selector: str, grace: int | None) -> list[Pod]:
        """Deletes the pods a `key=value[,key=value]` label selector matches and returns them as
        they were.

        `grace` is the grace period in seconds, and 0 is a forced delete. Raises `NotFound` when no
        pod matches.
        """

    def rollout_restart(self, deployment: str) -> int:
        """Restarts a deployment and returns its new generation. Raises `NotFound`."""

    def scale(self, deployment: str, replicas: int) -> None:
        """Sets a deployment's replica count. Raises `NotFound`."""

    def node_stop(self, node: str) -> None:
        """Stops one node of the cluster. Raises `NotFound`."""

    def node_start(self, node: str) -> None:
        """Starts a stopped node again. Raises `NotFound`."""

    def wait_for(self, state: State, deadline_s: float) -> Observation:
        """Returns the first observation of `state` that is satisfied, or raises
        `DeadlineExceeded`."""

    def alerts(self) -> list[Alert]:
        """The alerts that are firing, each with the time it began."""

    def annotate(self, text: str) -> None:
        """Marks the run on the dashboards."""
