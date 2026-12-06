"""paced_sim: a deterministic state machine over sim_seconds of simulated time, run at `pace`
simulated seconds per real second.

Each real second it computes one slice of its simulated time and sleeps the rest, so its duty cycle
is low and many instances share one slot. It checkpoints every checkpoint.interval_s real seconds,
starts from /resume when a checkpoint is mounted there, and polls the stop marker between slices.
Its result depends only on (seed, sim_seconds, duty_pct), never on pace, interval or stops.
"""

import json
import time
from collections.abc import Callable
from pathlib import Path

from dsy_kernel import checkpoint, paced, writer

from .level0 import RESULTS
from .level1 import heartbeat

STUBBED = ()

CKPT = "/ckpt"
RESUME = "/resume"
STOP_MARKER = ".stop"
OBJECT = "checkpoint.bin"
# The one checkpoint format this workload reads and writes: {"second": int, "state": 16 hex digits}.
FORMAT_VERSION = 1
SLICE_S = 1.0
# Slices between two heartbeats when the arguments leave it out.
HEARTBEAT_EVERY = 10


def positive(args: dict, name: str, most: int | None = None) -> int:
    value = args.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"argument {name} must be an integer of at least 1, not {value!r}")
    if most is not None and value > most:
        raise ValueError(f"argument {name} must be at most {most}, not {value}")
    return value


def encode(second: int, state: int) -> bytes:
    return json.dumps({"second": second, "state": f"{state:016x}"}, sort_keys=True).encode()


def decode(data: bytes) -> tuple[int, int]:
    saved = json.loads(data)
    return saved["second"], int(saved["state"], 16)


def paced_sim(
    seed: int,
    args: dict,
    out: Path,
    interval_s: int | None = None,
    ckpt: str = CKPT,
    resume: str = RESUME,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Runs to the end and writes out/results.xml, or stops after a last checkpoint when the stop
    marker appears, and returns whether it stopped. Without interval_s it never checkpoints."""
    total = positive(args, "sim_seconds")
    pace = positive(args, "pace")
    weight = positive(args, "duty_pct", paced.MAX_WEIGHT)
    every = positive(args, "heartbeat_every") if "heartbeat_every" in args else HEARTBEAT_EVERY
    slices = -(-total // pace)

    second, state = 0, paced.start(seed)
    saved = checkpoint.resume_file(resume, OBJECT) if interval_s is not None else None
    if saved is not None:
        second, state = decode(saved)
    sequence = 0

    def save() -> None:
        nonlocal sequence
        sequence += 1
        checkpoint.write_checkpoint(
            ckpt, OBJECT, encode(second, state), sequence, second / total, FORMAT_VERSION
        )

    last_saved = clock()
    while second < total:
        if interval_s is not None and checkpoint.stop_requested(f"{ckpt}/{STOP_MARKER}"):
            save()
            return True
        began = clock()
        until = min(second + pace, total)
        state = paced.advance(state, second, until, weight)
        second = until
        done = -(-second // pace)
        if done % every == 0 and second < total:
            heartbeat(done, slices)
        # The interval is counted over the slices' scheduled ends, so how long a write or a
        # compute took cannot make a slice fall short of it.
        due = began + SLICE_S
        if interval_s is not None and due - last_saved >= interval_s and second < total:
            save()
            last_saved = due
        if second < total:
            sleep(max(0.0, SLICE_S - (clock() - began)))
    if interval_s is not None:
        save()
    final = [
        {
            "id": "result",
            "kind": "digest",
            "rows": iter([{"name": "paced_sim", "value": state.to_bytes(8, "big")}]),
        }
    ]
    with open(out / RESULTS, "wb") as sink:
        writer.write(sink, seed, final)
    heartbeat(slices, slices)
    return False
