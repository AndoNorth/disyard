"""A dispatch service with wall and thread CPU timers on the stages of one submit call."""

import json
import os
import threading
import time

from dsy_broker.tenancy import load
from dsy_dispatchapi import submit as S
from dsy_dispatchapi.publish import Publisher
from dsy_dispatchapi.service import Config, build, run

OUT = os.environ.get("STAGE_OUT", "/tmp/stages.jsonl")
STAGES = [
    "template",
    "check",
    "link",
    "insert",
    "write",
    "publish",
    "chunk",
    "ins_accepted",
    "ins_events",
    "broker_confirm",
    "receipt",
    "receipt_events",
    "build_serialize",
]


def timed(name, fn):
    def w(self, *a, **k):
        t0, c0 = time.perf_counter(), time.thread_time()
        try:
            return fn(self, *a, **k)
        finally:
            d = self.__dict__.setdefault("_st", {s: [0.0, 0.0, 0] for s in STAGES})[name]
            d[0] += time.perf_counter() - t0
            d[1] += time.thread_time() - c0
            d[2] += 1

    return w


for n in ["_template", "_check", "_link", "_insert", "_write", "_chunk"]:
    setattr(S._Call, n, timed(n.lstrip("_"), getattr(S._Call, n)))

orig_chunk = S._Call._chunk


def chunk(self, items):
    orig_chunk(self, items)
    prog = self.__dict__.setdefault("_prog", [])
    st = self._st
    prog.append(
        {
            "n": sum(self.counts.values()),
            "t": time.perf_counter(),
            **{k: round(v[0], 3) for k, v in st.items()},
        }
    )


S._Call._chunk = chunk

orig_pub = Publisher.publish


def pub(self, dispatch, events, *rest):
    t0, c0 = time.perf_counter(), time.thread_time()
    if os.environ.get("STAGE_SKIP_FULL") and not rest:
        cur = threading.current_thread().ident
        for o in LIVE:
            if getattr(o, "_tid", None) == cur:
                rest = (o.__dict__.setdefault("_full", set()),)
    try:
        return orig_pub(self, dispatch, events, *rest)
    finally:
        cur = threading.current_thread()
        calls = [o for o in LIVE if getattr(o, "_tid", None) == cur.ident]
        for o in calls:
            d = o.__dict__.setdefault("_st", {s: [0.0, 0.0, 0] for s in STAGES})["publish"]
            d[0] += time.perf_counter() - t0
            d[1] += time.thread_time() - c0
            d[2] += 1


Publisher.publish = pub

LIVE = []


def sub(name, owner, attr):
    fn = getattr(owner, attr)

    def w(*a, **k):
        t0, c0 = time.perf_counter(), time.thread_time()
        try:
            return fn(*a, **k)
        finally:
            cur = threading.current_thread().ident
            for o in LIVE:
                if getattr(o, "_tid", None) == cur:
                    d = o.__dict__.setdefault("_st", {s: [0.0, 0.0, 0] for s in STAGES})[name]
                    d[0] += time.perf_counter() - t0
                    d[1] += time.thread_time() - c0
                    d[2] += 1

    setattr(owner, attr, w)


import dsy_dispatchapi.publish as P  # noqa: E402
from dsy_broker.client import Connection as BC  # noqa: E402

sub("ins_accepted", S, "insert_accepted")
sub("ins_events", S, "insert_events")
sub("receipt_events", P, "insert_events")
sub("broker_confirm", BC, "publish")
sub("receipt", Publisher, "_receipt")
sub("build_serialize", P, "to_bytes")
orig_run = S._Call.run


def run_call(self, reader):
    self._tid = threading.current_thread().ident
    LIVE.append(self)
    t0, c0 = time.perf_counter(), time.thread_time()
    try:
        return orig_run(self, reader)
    finally:
        LIVE.remove(self)
        wall, cpu = time.perf_counter() - t0, time.thread_time() - c0
        st = getattr(self, "_st", {})
        rec = {
            "batch_id": getattr(self, "batch_id", None),
            "entries": sum(self.counts.values()),
            "counts": self.counts,
            "wall_s": round(wall, 3),
            "thread_cpu_s": round(cpu, 3),
            "stages": {
                k: {"wall_s": round(v[0], 3), "cpu_s": round(v[1], 3), "calls": v[2]}
                for k, v in st.items()
            },
            "progress": [{**p, "t": round(p["t"] - t0, 2)} for p in getattr(self, "_prog", [])][
                :: max(1, len(getattr(self, "_prog", [])) // 40)
            ],
        }
        with open(OUT, "a") as f:
            f.write(json.dumps(rec) + "\n")


S._Call.run = run_call


def thread_sampler():
    import glob

    tck = os.sysconf("SC_CLK_TCK")
    prev = {}
    while True:
        time.sleep(5)
        names = {t.native_id: t.name for t in threading.enumerate()}
        row = {"t": round(time.time(), 1), "threads": {}}
        for f in glob.glob("/proc/self/task/*/stat"):
            try:
                txt = open(f).read()
                tid = f.split("/")[4]
                txt[txt.index("(") + 1 : txt.rindex(")")]
                rest = txt[txt.rindex(")") + 2 :].split()
                cpu = (int(rest[11]) + int(rest[12])) / tck
            except Exception:
                continue
            key = names.get(int(tid), f"native:{tid}")
            key = "handler" if key.startswith("Thread-") else key
            d = cpu - prev.get(key, cpu)
            prev[key] = cpu
            if d > 0.05:
                row["threads"][key] = round(d, 2)
        if row["threads"]:
            with open("/tmp/threads.jsonl", "a") as fh:
                fh.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    threading.Thread(target=thread_sampler, daemon=True, name="sampler").start()
    from dsy_obs.setup import setup

    setup("dispatch-stage")
    config = Config.from_env(os.environ)
    run(build(config, load(config.tenancy_profile)))
