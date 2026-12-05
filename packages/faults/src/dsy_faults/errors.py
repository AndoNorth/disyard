"""The typed failures of the injector library. A scenario reads them to record why it stopped."""


class FaultsError(Exception):
    """The base of every typed failure of this package."""


class NotFound(FaultsError):
    """The pod, deployment or node an injection names does not exist."""

    def __init__(self, kind: str, name: str):
        super().__init__(f"no {kind} matches {name!r}")
        self.kind = kind
        self.name = name


class DeadlineExceeded(FaultsError):
    """An observed state did not appear before its deadline; `last` is the last state that was
    read."""

    def __init__(self, state: str, deadline_s: float, last: str):
        super().__init__(f"{state!r} not observed within {deadline_s:g} s, last observed: {last}")
        self.state = state
        self.deadline_s = deadline_s
        self.last = last


class ObservedStateNeverReached(DeadlineExceeded):
    """A kill waited for an effect that never appeared and so did not kill."""


class LockNotHeld(FaultsError):
    """An injection was attempted without the cluster lock, so no command was run."""
