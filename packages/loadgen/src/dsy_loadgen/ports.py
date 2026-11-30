"""The protocols the lanes meet at."""

from collections.abc import Mapping
from typing import Any, Protocol


class Clock(Protocol):
    def now(self) -> float:
        """Seconds since the epoch."""

    def sleep(self, seconds: float) -> None: ...


class Observer(Protocol):
    """Called by the runner around a run and on each control action."""

    def before_run(self, run: Mapping[str, Any]) -> None: ...

    def after_run(self, run: Mapping[str, Any]) -> None: ...

    def on_control(self, control: Mapping[str, Any]) -> None: ...
