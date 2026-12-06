"""One scenario run as a record: what was observed, which invariants held and how long recovery
took, written under the run folder when the run ends, and as a `fail` when it ends on an error."""

import os
import time
from collections.abc import Mapping
from pathlib import Path
from types import TracebackType

from dsy_faults import record
from dsy_faults.bounds import REPO_ROOT, bound_s
from dsy_faults.runner import catalogue, run_dir
from dsy_faults.scenario import Entry


def entry_of(scenario_id: str) -> Entry:
    return next(e for e in catalogue() if e.id == scenario_id)


class Run:
    """Collects the observations of one scenario and writes its record on exit.

    The body calls `conclude` when it has judged the run. An exception that leaves the body is
    recorded as a failure carrying its message, so a scenario that dies still leaves its record.
    """

    def __init__(
        self,
        scenario_id: str,
        directory: Path | None = None,
        environ: Mapping[str, str] = os.environ,
    ):
        self.entry = entry_of(scenario_id)
        self.directory = directory or run_dir()
        self.environ = environ
        self.observed: list[str] = []
        self.invariants: dict[str, bool] = {}
        self.outcome: record.Outcome | None = None
        self.recovery_s: float | None = None
        self.path: Path | None = None
        self._began = time.monotonic()

    def __enter__(self) -> "Run":
        self._began = time.monotonic()
        return self

    def observe(self, line: str) -> None:
        self.observed.append(line)

    @property
    def bound_s(self) -> float:
        """The recovery bound of the entry, derived from its contract and estimate inputs."""
        return bound_s(self.entry, REPO_ROOT)[0]

    @property
    def bound_inputs(self) -> dict[str, float]:
        """The value of each input the bound of the entry was derived from."""
        return {name: r.value for name, r in bound_s(self.entry, REPO_ROOT)[1].items()}

    def elapsed_s(self) -> float:
        return time.monotonic() - self._began

    def conclude(
        self,
        outcome: record.Outcome,
        invariants: Mapping[str, bool],
        recovery_s: float | None = None,
    ) -> None:
        self.outcome, self.recovery_s = outcome, recovery_s
        self.invariants = dict(invariants)

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, _: TracebackType | None
    ) -> None:
        if error is not None:
            self.observe(f"stopped by {kind.__name__}: {error}")
            self.outcome = "fail"
        if self.outcome is None:
            raise RuntimeError(f"{self.entry.id} ended without concluding")
        # An invariant the run never judged is broken, never assumed.
        invariants = {name: self.invariants.get(name, False) for name in self.entry.invariants}
        built = record.build(
            self.entry,
            observed=self.observed,
            outcome=self.outcome,
            invariants=invariants,
            recovery_s=self.recovery_s,
            total_s=self.elapsed_s(),
            environ=self.environ,
        )
        self.path = record.write(built, self.directory)
