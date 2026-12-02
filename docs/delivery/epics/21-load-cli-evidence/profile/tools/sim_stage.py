"""Simulate worker with wall and CPU timers on each stage of a task, children included."""

import json
import resource
import sys
import time

from dsy_worker.pools import simulate as S

OUT = "/var/dsy/sim_stages.jsonl"
CUR = {}


def timed(name, fn, is_async=False):
    if is_async:

        async def w(*a, **k):
            t0, c0 = time.perf_counter(), _cpu()
            try:
                return await fn(*a, **k)
            finally:
                _add(name, t0, c0)
    else:

        def w(*a, **k):
            t0, c0 = time.perf_counter(), _cpu()
            try:
                return fn(*a, **k)
            finally:
                _add(name, t0, c0)

    return w


def _cpu():
    s, c = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return (s.ru_utime + s.ru_stime, c.ru_utime + c.ru_stime)


def _add(name, t0, c0):
    c1 = _cpu()
    d = CUR.setdefault(name, [0.0, 0.0, 0.0, 0])
    d[0] += time.perf_counter() - t0
    d[1] += c1[0] - c0[0]
    d[2] += c1[1] - c0[1]
    d[3] += 1


S.stage_inputs = timed("stage_inputs", S.stage_inputs)
S.collect_outputs = timed("collect_outputs", S.collect_outputs)
S.upload_tail = timed("upload_tail", S.upload_tail)
S._run = timed("child_run", S._run, True)
S._warm = timed("warm_up", S._warm, True)
S._guest = timed("guest_total", S._guest, True)
orig = S.run


async def run(task, context):
    CUR.clear()
    t0, c0 = time.perf_counter(), _cpu()
    try:
        return await orig(task, context)
    finally:
        _add("task_total", t0, c0)
        rec = {
            k: {
                "wall_s": round(v[0], 3),
                "self_cpu_s": round(v[1], 3),
                "child_cpu_s": round(v[2], 3),
                "calls": v[3],
            }
            for k, v in CUR.items()
        }
        with open(OUT, "a") as f:
            f.write(json.dumps(rec) + "\n")


S.run = run
from dsy_worker.__main__ import main  # noqa: E402

sys.exit(main(["--pool", "simulate"]))
