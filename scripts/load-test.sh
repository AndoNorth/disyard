#!/usr/bin/env bash
# `just load-test <command> ...`: the dsy-load commands against the deployed dispatch API.
# The commands that start work (run, aggregate, calibrate --api) take the cluster lock, and every command that talks
# to the API refuses when its /readyz is not 200. validate, plan and summary never touch the network.
# Exit codes as dsy-load: 0 ok, 1 a check failed, 2 usage, 3 stub, 4 refused (endpoint unreachable, not ready, lock).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

command=${1:-}
api=false
case $command in
    run | aggregate) lock=true api=true ;;
    calibrate) lock=false api=false
        for arg in "$@"; do [ "$arg" != --api ] || lock=true api=true; done ;;
    control | status | reconcile) lock=false api=true ;;
    *) lock=false ;;
esac

if $lock; then
    # shellcheck source=/dev/null
    source scripts/cluster/lock.sh
    cluster_lock 4
fi

if $api; then
    # DSY_LOAD_API is "<dispatch>,<control>", as the conformance test reads it; the default is the dispatch row of the host map.
    endpoint=${DSY_LOAD_API:-}
    if [ -z "$endpoint" ]; then
        port=$(awk '/name: dispatch-api/ {found = 1} found && /host_port:/ {print $2; exit}' deploy/host/ports.yaml)
        endpoint=127.0.0.1:$port
    fi
    endpoint=${endpoint%%,*}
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
fi

exec uv run --frozen dsy-load "$@"
