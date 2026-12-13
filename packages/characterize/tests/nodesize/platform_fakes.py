"""A fake soak cluster for the whole-platform row: it drains `RATE` jobs per second, whatever the
load offers, and keeps the clock the loop sleeps on."""

from dsy_characterize.harness import limit as limit_detector
from dsy_characterize.harness import preflight
from dsy_characterize.model import Host
from dsy_characterize.nodesize.platform_row import Finish, Ports
from dsy_characterize.soak import export

HOST = Host(cpu_model="test cpu", cores=8, ram_mib=24034, kernel="6.6", wsl=True)
# The two-slot level 0 saturation of docs/characterization/2026-12-13-soak-throughput-d5465aa7.json.
RATE = 0.2742513
SLOTS = {"compile-worker": 1, "simulate-worker": 2, "aggregate-worker": 1}


class Source:
    def __init__(self):
        self.records = []

    def collect(self, record=None):
        self.records.append(record)
        return export.Collection({}, {})


class Cluster:
    def __init__(self, rate: float = RATE, findings=()):
        self.rate = rate
        self.t = 0.0
        self.findings = list(findings)
        self.slots = dict(SLOTS)
        self.limit_at: float | None = None
        self.abort_at: tuple[float, list[str]] | None = None
        self.load_exits_at: float | None = None
        self.events: list[str] = []
        self.source = Source()
        self.finished: list[bool] = []

    def sleep(self, seconds):
        self.t += seconds

    def preflight(self):
        return preflight.Result(host=HOST, cache_state=None, findings=self.findings)

    def monitor(self):
        from dsy_characterize.soak.abort import SoakAbort

        if self.abort_at and self.t >= self.abort_at[0]:
            raise SoakAbort(self.abort_at[1])
        oom = self.limit_at is not None and self.t >= self.limit_at
        return {"temporal-history": limit_detector.Sample(self.t, 0, 0, 0, oom)}

    def start_load(self):
        cluster = self

        class Load:
            def stop(self):
                cluster.events.append("load stopped")

            def failed(self):
                exits = cluster.load_exits_at
                return "load nodesize-platform exited 1" if exits and cluster.t >= exits else None

        self.events.append("load started")
        return Load()

    def finish(self, clean: bool) -> Finish:
        self.finished.append(clean)
        done = int(self.t * self.rate)
        flight = 100
        return Finish(
            cancelled=flight,
            reconcile={
                "counts": {
                    "completed": done,
                    "failed_expected": 0,
                    "stopped_expected": flight,
                    "paused_expected": 0,
                    "rejected_expected": 0,
                    "in_progress": 0,
                    "stuck": 0,
                    "unexpected": 0,
                    "lost": 0,
                    "duplicated": 0,
                    "unknown": 0,
                }
            },
            terminal_at=[1_000.0 + (i + 1) / self.rate for i in range(done)],
        )

    def ports(self) -> Ports:
        return Ports(
            preflight=self.preflight,
            read_slots=lambda: dict(self.slots),
            start_load=self.start_load,
            monitor=self.monitor,
            host_load=lambda: (4.0 + self.t / 57_600, 8),
            memory_by_pod=lambda: {
                "temporal-history-6b59f688f7-9ps7h": 500.0 + self.t / 100,
                "appdb-0": 300.0,
            },
            ended=lambda since: int(self.t * self.rate),
            store_sizes=lambda: {"appdb": 900.0 + self.t * 0.01, "objectstore": 40.0},
            source=self.source,
            finish=self.finish,
            annotate=self.events.append,
            now=lambda: self.t,
            sleep=self.sleep,
            wall=lambda: 1_000.0 + self.t,
        )
