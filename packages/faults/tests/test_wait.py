"""wait_for polls an observed state and raises with the last thing it read at the deadline."""

import ast
from pathlib import Path

import dsy_faults
import pytest
from dsy_faults import DeadlineExceeded, Observation, State
from dsy_faults.wait import wait_for


class Clock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_a_state_that_turns_true_on_the_fourth_read_is_returned_after_three_polls():
    clock = Clock()
    reads = iter([False, False, False, True])
    state = State("ready", lambda: Observation(next(reads), "read"))
    assert wait_for(state, 60, 2.0, clock.time, clock.sleep).satisfied
    assert clock.slept == [2.0, 2.0, 2.0]


def test_the_last_poll_is_shortened_to_land_on_the_deadline():
    clock = Clock()
    state = State("never", lambda: Observation(False, "2 of 3"))
    with pytest.raises(DeadlineExceeded) as raised:
        wait_for(state, 5, 2.0, clock.time, clock.sleep)
    assert clock.slept == [2.0, 2.0, 1.0]
    assert (raised.value.state, raised.value.deadline_s, raised.value.last) == (
        "never",
        5,
        "2 of 3",
    )


def test_no_module_of_the_package_waits_with_a_sleep():
    """A wait is an observed state with a deadline, so no module may reach for `time.sleep`."""
    found = []
    for path in sorted(Path(dsy_faults.__file__).parent.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            sleeps = (
                isinstance(node, ast.Attribute)
                and node.attr == "sleep"
                or isinstance(node, ast.ImportFrom)
                and any(a.name == "sleep" for a in node.names)
            )
            if sleeps:
                found.append(f"{path.name}:{node.lineno}")
    assert found == []
