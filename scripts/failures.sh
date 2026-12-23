#!/usr/bin/env bash
# `just failures [-k <id>|<prefix>_] ...`: runs the failure scenarios of contracts/scenario against the running cluster.
# -k picks one catalogue id, or every id with a prefix that ends in an underscore, and may repeat. Without it every id runs.
# Each run is recorded under the state directory, and the report is printed as a path at the end.
# After each scenario's test ends, however it ends, every batch it submitted is cancelled until none of its jobs is open.
# A stop (SIGINT, SIGTERM or SIGHUP) lets the running test end, closes its batches the same way and starts no other.
# Exit 0 every selected scenario passed (a not_reachable is listed and does not fail), 1 a scenario failed or left a job
# open, 2 usage, 4 refused: no cluster answering /readyz, the observability stack off for an obs scenario, or the
# cluster lock not taken in time, and 128 plus the signal's number for a stopped run.
# A caller that holds the cluster lock for several runs sets DSY_CLUSTER_LOCK_HELD, which this script then does not take.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

selection=()
while [ $# -gt 0 ]; do
    case $1 in
        -k) [ $# -ge 2 ] || { echo "usage: failures.sh [-k <id>|<prefix>_]..." >&2; exit 2; }
            selection+=(-k "$2"); shift 2 ;;
        *) echo "usage: failures.sh [-k <id>|<prefix>_]..., not '$1'" >&2; exit 2 ;;
    esac
done

# A selector that matches nothing is a usage error whatever the cluster is doing, so it is read before the lock.
chosen=$(uv run --frozen --quiet python -m dsy_faults.runner select ${selection[@]+"${selection[@]}"}) || exit $?

# shellcheck source=/dev/null
source scripts/cluster/lock.sh
cluster_lock 4

port=$(awk '/name: dispatch-api/ {found = 1} found && /host_port:/ {print $2; exit}' deploy/host/ports.yaml)
endpoint=127.0.0.1:$port
ready=$(
    exec 2>/dev/null
    exec 3<>"/dev/tcp/${endpoint%:*}/${endpoint##*:}" || exit 1
    printf 'GET /readyz HTTP/1.0\r\nHost: %s\r\n\r\n' "$endpoint" >&3
    timeout 5 head -n1 <&3
) || { echo "refused: $endpoint unreachable, is the cluster up" >&2; exit 4; }
case $ready in
    *" 200 "*) ;;
    *) echo "refused: $endpoint /readyz is not ready: ${ready%$'\r'}" >&2; exit 4 ;;
esac

if grep -q ' obs$' <<<"$chosen" && [ "$(scripts/cluster/obs.sh)" != on ]; then
    echo "refused: the cluster has the observability stack off, start it with DSY_OBS=on just up" >&2
    exit 4
fi

export DSY_PRESET=${DSY_PRESET:-ci}
export DSY_HOST=${DSY_HOST:-$(hostname)}
export DSY_SHA=${DSY_SHA:-$(git rev-parse HEAD)}
exec uv run --frozen python -m dsy_faults.runner run ${selection[@]+"${selection[@]}"}
