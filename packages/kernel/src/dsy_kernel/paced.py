"""The state machine of paced_sim: a 64-bit state advanced by `weight` mixing rounds for each
simulated second, so the state after any second is a pure function of (seed, weight, second) and a
run that resumes from a saved state ends where an uninterrupted one does."""

from .rng import GAMMA, MASK, SplitMix64

MAX_WEIGHT = 4


def start(seed: int) -> int:
    return SplitMix64(seed).next()


def advance(state: int, first: int, last: int, weight: int) -> int:
    """The state after seconds first to last (exclusive), from the state before second first."""
    for second in range(first, last):
        for round_ in range(weight):
            z = ((state ^ (second << 3 | round_)) + GAMMA) & MASK
            z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
            z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
            state = z ^ (z >> 31)
    return state
