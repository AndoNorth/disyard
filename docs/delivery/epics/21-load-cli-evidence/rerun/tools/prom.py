import base64
import datetime
import json
import os
import urllib.parse
import urllib.request

S = os.environ["SESSION_DIR"] + "/"
cred = open(os.environ["DSY_STATE_DIR"] + "/grafana.credential").read().strip()
auth = "Basic " + base64.b64encode(f"admin:{cred}".encode()).decode()


def ep(h):
    return int(
        datetime.datetime.strptime("2026-12-02 " + h, "%Y-%m-%d %H:%M:%S")
        .replace(tzinfo=datetime.UTC)
        .timestamp()
    )


WIN = {
    "session": (1796212309, int(datetime.datetime.now().timestamp()), 30),
    "burst2k": (ep("11:58:15"), ep("13:48:30"), 30),
    "mixed": (ep("13:51:08"), ep("14:37:55"), 30),
    "call100k": (ep("14:46:00"), ep("14:51:00"), 5),
    "step12": (ep("14:46:00"), ep("15:07:30"), 15),
    "reads100k": (1796224030, 1796224260, 5),
}


def thr(p):
    throttled = f'rate(container_cpu_cfs_throttled_periods_total{{pod=~"{p}"}}[1m])'
    periods = f'rate(container_cpu_cfs_periods_total{{pod=~"{p}"}}[1m])'
    return f"sum({throttled}) / sum({periods})"


def cpu(p):
    return f'sum(rate(container_cpu_usage_seconds_total{{pod=~"{p}",container!=""}}[1m]))'


Q = {
    "dispatch_cpu_cores": cpu("dispatch-.*"),
    "dispatch_throttled_ratio": thr("dispatch-.*"),
    "simulate_cpu_cores": cpu("simulate-worker-.*"),
    "simulate_throttled_ratio": thr("simulate-worker-.*"),
    "appdb_cpu_cores": cpu("appdb-0"),
    "appdb_throttled_ratio": thr("appdb-0"),
    "pool_tasks_per_s": "sum by (pool) (rate(dsy_worker_task_seconds_count[2m]))",
}
for w, (a, b, st) in WIN.items():
    for n, q in Q.items():
        if w in ("call100k", "reads100k", "step12") and n in ("pool_tasks_per_s",):
            continue
        url = (
            "http://127.0.0.1:13000/api/datasources/proxy/uid/prometheus/api/v1/query_range?"
            + urllib.parse.urlencode({"query": q, "start": a, "end": b, "step": st})
        )
        r = json.load(
            urllib.request.urlopen(
                urllib.request.Request(url, headers={"Authorization": auth}), timeout=120
            )
        )
        json.dump(
            {"query": q, "start": a, "end": b, "step_s": st, "result": r["data"]["result"]},
            open(f"{S}prom/{w}_{n}.json", "w"),
        )
        vals = [
            float(x[1])
            for s in r["data"]["result"][:1]
            for x in s["values"]
            if x[1] not in ("NaN", "+Inf")
        ]
        if vals:
            print(w, n, "mean", round(sum(vals) / len(vals), 3), "max", round(max(vals), 3))
