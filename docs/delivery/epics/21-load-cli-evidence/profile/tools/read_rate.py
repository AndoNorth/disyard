"""usage: read_rate.py RUN[,RUN...] IN_FLIGHT [MAX]

Reads GET /v1/tenants/acme/jobs/<id> on the control API and prints the rate and the codes."""

import collections
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

D = os.environ["DATA"] + "/state"
ids = []
for run in sys.argv[1].split(","):
    for line in open(f"{D}/{run}/ledger.jsonl"):
        j = json.loads(line)
        if j.get("kind") == "entry" and j.get("outcome") == "accepted" and j.get("job_id"):
            ids.append(j["job_id"])
n = int(sys.argv[3]) if len(sys.argv) > 3 else len(ids)
ids = ids[:n]
codes = collections.Counter()


def one(i):
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:18080/v1/tenants/acme/jobs/{i}", timeout=60
        ) as r:
            r.read()
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


t0 = time.time()
with ThreadPoolExecutor(int(sys.argv[2])) as p:
    for c in p.map(one, ids):
        codes[c] += 1
s = time.time() - t0
print(
    f"{len(ids)} reads, {sys.argv[2]} in flight: {s:.1f} s = {len(ids) / s:.1f} reads/s, "
    f"codes {dict(codes)}, 100000 reads in {100000 / (len(ids) / s) / 60:.1f} min"
)
