#!/usr/bin/env bash
# `just checkpoint-e2e [-k <id>]...`: runs the checkpoint scenarios of packages/acceptance/tests/checkpoint against the
# running cluster. -k picks one scenario id and may repeat; without it every scenario runs.
# Exit 0 every selected scenario passed, 1 a scenario failed, 2 usage, 4 refused: no cluster answering /readyz or the
# cluster lock not taken in time.
# DSY_DISPATCH_ENDPOINT, host:port, overrides the dispatch listener read from deploy/host/ports.yaml.
# A caller that holds the cluster lock for several runs sets DSY_CLUSTER_LOCK_HELD, which this script then does not take.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# An unknown id is a usage error whatever the cluster is doing, so it is read before the lock.
chosen=$(uv run --frozen --quiet python -m dsy_acceptance.checkpoint select "$@") || exit $?

# shellcheck source=/dev/null
source scripts/cluster/lock.sh
cluster_lock 4

port=$(awk '/name: dispatch-api/ {found = 1} found && /host_port:/ {print $2; exit}' deploy/host/ports.yaml)
endpoint=${DSY_DISPATCH_ENDPOINT:-127.0.0.1:$port}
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

export DSY_PRESET=${DSY_PRESET:-ci}
mapfile -t tests <<<"$chosen"
rc=0
uv run --frozen pytest "${tests[@]}" -m e2e -s -q -p no:cacheprovider || rc=$?
[ "$rc" -eq 0 ] || exit 1
