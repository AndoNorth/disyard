"""A fake cluster for the point tests: its simulate pool serves CAPACITY[slots] jobs/s."""

from dsy_characterize.points.live import SIMULATE, Live, PodState, StepRun

CAPACITY = {1: 0.9, 2: 1.8}


class Cluster:
    """A cluster whose simulate pool serves CAPACITY[slots] jobs/s and that fits `fit` pods."""

    def __init__(self, fit: int = 2):
        self.slots = 1
        self.fit = fit
        self.events: list[str] = []
        self.clock = 1_000.0

    def scale(self, deployment, replicas):
        assert deployment == SIMULATE
        self.slots = replicas
        self.events.append(f"scale {replicas}")

    def pods(self, deployment):
        nodes = ["dsy-worker3", "dsy-worker4"]
        return [
            PodState(
                f"sim-{i}",
                nodes[i] if i < self.fit else None,
                "Running" if i < self.fit else "Pending",
                i < self.fit,
                None if i < self.fit else "0/9 nodes: 1 Insufficient memory",
            )
            for i in range(self.slots)
        ]

    def run_step(self, scenario, run_id):
        self.events.append(f"step {run_id}")
        rate = scenario.arrival.rate_per_s
        done = min(rate, CAPACITY[self.slots])
        start = self.clock
        ends = [start + (i + 1) / done for i in range(scenario.jobs)]
        self.clock = ends[-1]
        return StepRun(
            run_id, start, ends, [e - start for e in ends], scenario.jobs, scenario.jobs, 0
        )

    def now(self):
        self.clock += 1
        return self.clock

    def live(self) -> Live:
        return Live(
            scale=self.scale,
            pods=self.pods,
            deployment_facts=lambda d: {
                "requests": {"memory": "384Mi"},
                "affinity": None,
                "node_selector": {"pool": "simulate"},
            },
            node_facts=lambda: [],
            run_step=self.run_step,
            instant=lambda expr: [],
            sleep=lambda s: None,
            now=self.now,
            ready_deadline_s=10,
        )


def fetch(expr, start, end, step):
    return [{"metric": {}, "values": [[start + 1, "1"], [end - 1, "2"]]}]
