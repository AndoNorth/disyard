"""Polls a probe until it is satisfied, the one wait every `Cluster` shares."""

import time
from collections.abc import Callable

from .cluster import Observation, State
from .errors import DeadlineExceeded


def wait_for(
    state: State,
    deadline_s: float,
    poll_s: float = 1.0,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Observation:
    """The first satisfied observation of `state`, read at once and then every `poll_s`.

    The last read is taken at the deadline, so a state that holds only then is still seen.
    """
    end = clock() + deadline_s
    while True:
        observation = state.probe()
        if observation.satisfied:
            return observation
        remaining = end - clock()
        if remaining <= 0:
            raise DeadlineExceeded(state.name, deadline_s, observation.detail)
        sleep(min(poll_s, remaining))
