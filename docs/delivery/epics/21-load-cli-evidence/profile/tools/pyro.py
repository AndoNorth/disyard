import collections
import json
import sys
import urllib.request

svc, start, end, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
body = {
    "profileTypeID": "process_cpu:cpu:nanoseconds:cpu:nanoseconds",
    "labelSelector": f'{{service_name="{svc}"}}',
    "start": start * 1000,
    "end": end * 1000,
    "maxNodes": 2048,
}
req = urllib.request.Request(
    "http://127.0.0.1:14040/querier.v1.QuerierService/SelectMergeStacktraces",
    json.dumps(body).encode(),
    {"Content-Type": "application/json"},
)
d = json.load(urllib.request.urlopen(req, timeout=120))["flamegraph"]
names = d["names"]
levels = d["levels"]
d2 = {"names": names, "levels": levels, "total": d.get("total")}
json.dump(d2, open(out, "w"))
# levels: flat arrays of [offset,total,self,nameIdx]*; compute self and cumulative by name
selfc = collections.Counter()
cum = collections.Counter()
for lv in levels:
    for i in range(0, len(lv["values"]) if isinstance(lv, dict) else len(lv), 4):
        v = lv["values"] if isinstance(lv, dict) else lv
        off, tot, slf, ni = v[i : i + 4]
        selfc[names[ni]] += slf
        cum[names[ni]] += tot
T = d.get("total") or sum(selfc.values())
print("total cpu-s", T / 1e9)
print("TOP SELF")
[print(f"{v / 1e9:8.1f}s {names_} ") for names_, v in selfc.most_common(14)]
print("TOP CUM")
[print(f"{v / 1e9:8.1f}s {n}") for n, v in cum.most_common(30)]
