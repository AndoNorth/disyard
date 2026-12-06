"""What every scenario of the intake lane shares: the catalogue entry, the clock of a run, the
Grafana link of its window and the record it writes."""

import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dsy_faults import record
from dsy_faults.annotate import Annotator
from dsy_faults.errors import FaultsError
from dsy_faults.runner import RUN_DIR_ENV, SCENARIO_ENV, catalogue, run_dir
from dsy_faults.scenario import Entry

GRAFANA = "http://127.0.0.1:13000"
DASHBOARD = "intake-admission"


def entry_for(scenario_id: str) -> Entry:
    return next(e for e in catalogue() if e.id == scenario_id)


def dashboard_url(start_s: float, end_s: float, base: str = GRAFANA) -> str:
    """The intake and admission dashboard, which holds the dead-letter and queue panels, over the
    window of the run with a minute of margin on each side."""
    return (
        f"{base}/d/{DASHBOARD}?orgId=1&from={int((start_s - 60) * 1000)}"
        f"&to={int((end_s + 60) * 1000)}"
    )


@dataclass
class Run:
    """One run of a scenario. `observe` collects what the run saw, one sentence each, and `finish`
    writes the record."""

    entry: Entry
    directory: Path
    annotator: Annotator = field(default_factory=Annotator)
    observed: list[str] = field(default_factory=list)
    started_s: float = field(default_factory=time.time)
    disrupted_s: float | None = None

    @classmethod
    def begin(cls, scenario_id: str) -> "Run":
        if os.environ.get(SCENARIO_ENV, scenario_id) != scenario_id:
            raise FaultsError(f"{SCENARIO_ENV} names {os.environ[SCENARIO_ENV]}, not {scenario_id}")
        directory = Path(os.environ[RUN_DIR_ENV]) if os.environ.get(RUN_DIR_ENV) else run_dir()
        return cls(entry_for(scenario_id), directory)

    def observe(self, sentence: str) -> None:
        self.observed.append(sentence)

    def disrupt(self) -> None:
        """Marks the instant of the injection."""
        self.disrupted_s = time.time()

    def finish(
        self,
        outcome: record.Outcome,
        invariants: Mapping[str, bool],
        recovered_s: float | None,
    ) -> Path:
        """Writes the record. `recovered_s` is the time of the recovery, which the run measures from
        its injection."""
        now = time.time()
        recovery = None
        if recovered_s is not None and self.disrupted_s is not None:
            recovery = max(recovered_s - self.disrupted_s, 0.0)
        if self.disrupted_s is not None:
            try:
                self.annotator.disruption(
                    self.entry.id, self.entry.injection.action, self.disrupted_s, now
                )
            except FaultsError as error:
                self.observe(f"the Grafana region was not drawn: {error}")
        built = record.build(
            self.entry,
            observed=self.observed,
            outcome=outcome,
            invariants=invariants,
            recovery_s=recovery,
            total_s=now - self.started_s,
            dashboard_url=dashboard_url(self.started_s, now),
        )
        return record.write(built, self.directory)
