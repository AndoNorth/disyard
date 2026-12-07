"""The soak's scenario files: which `dsy-load` presets make up a soak run, and the scenario hash and
seed list each contributes to a report header."""

from dataclasses import dataclass
from importlib.resources import files

from dsy_loadgen.arrival import schedule
from dsy_loadgen.models import Scenario
from dsy_loadgen.scenario import parse, read
from dsy_loadgen.verify import seed_of

PRESETS_DIR = files("dsy_loadgen") / "presets"
PLATFORM = "soak"
# The seeds of the first jobs stand for the list: a seed is a pure function of the scenario seed
# and the job number.
SEED_LIST_LEN = 10


@dataclass(frozen=True)
class SoakScenario:
    name: str
    scenario_hash: str
    seed: int
    seeds: tuple[int, ...]


def preset_names() -> list[str]:
    return sorted(
        p.name[: -len(".yaml")] for p in PRESETS_DIR.iterdir() if p.name.startswith("soak-")
    )


def load(name: str) -> Scenario:
    scenario, findings = parse(read(PRESETS_DIR / f"{name}.yaml"))
    if scenario is None:
        raise ValueError(f"{name}: {[f.line() for f in findings]}")
    return scenario


def describe(name: str) -> SoakScenario:
    scenario = load(name)
    _, digest = schedule(scenario)
    seeds = tuple(seed_of(scenario.seed, n) for n in range(SEED_LIST_LEN))
    return SoakScenario(name, digest, scenario.seed, seeds)


def header() -> list[SoakScenario]:
    """The scenario hash and seed list of every soak preset, for the header of a soak report."""
    return [describe(name) for name in preset_names()]
