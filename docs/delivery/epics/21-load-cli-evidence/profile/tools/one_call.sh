#!/usr/bin/env bash
# usage: DATA=<dir> REPO=<worktree> one_call.sh <scenario> <run-id>
# Runs one load call and prints its wall time and the CPU and throttle counters of the dispatch pod.
set -euo pipefail
D=${DATA:?}
W=${REPO:?}
st() { kubectl --context kind-dsy -n dsy-control exec deploy/dispatch-stage -- cat /sys/fs/cgroup/cpu.stat; }
st >"$D/.cs0"
s=$(date +%s.%N)
(cd "$W" && DSY_LOAD_STATE="$D/state" DSY_CLUSTER_LOCK_HELD=1 DSY_OBS=on \
    nix develop -c just load-test run "$1" --run-id "$2" 2>&1 | tail -2)
e=$(date +%s.%N)
st >"$D/.cs1"
python3 - "$2" "$s" "$e" "$D" <<'PY'
import sys


def read(path):
    return dict(line.split() for line in open(path).read().splitlines())


name, start, end, d = sys.argv[1:5]
a, b = read(f"{d}/.cs0"), read(f"{d}/.cs1")
delta = {k: int(b[k]) - int(a[k]) for k in b}
print(
    name,
    f"client_wall_s={float(end) - float(start):.1f}",
    f"cpu_s={delta['usage_usec'] / 1e6:.1f}",
    "periods",
    delta["nr_periods"],
    "throttled",
    delta["nr_throttled"],
    f"throttled_s={delta['throttled_usec'] / 1e6:.1f}",
)
PY
