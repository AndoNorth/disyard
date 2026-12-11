#!/usr/bin/env bash
# Applies the node-reader DaemonSet, the read-only cgroup window of the characterization harness, and checks it.
#   apply  create or update the namespace and the DaemonSet, then wait until every node has a ready reader (default)
#   check  read a counter through each node's reader and print it, so a node whose cgroup tree is unreadable fails
# Usage: node-reader.sh [apply|check]. Exit 0 ok, 1 a node has no working reader, 2 usage.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"

mode=${1:-apply}
[[ $mode =~ ^(apply|check)$ ]] && [ $# -le 1 ] || { echo "usage: node-reader.sh [apply|check]" >&2; exit 2; }
context=${DSY_CONTEXT:-kind-dsy}
ns=dsy-node-reader
k() { kubectl --context "$context" "$@"; }

if [ "$mode" = apply ]; then
    k apply -f deploy/node-reader/node-reader.yaml >/dev/null
    k -n "$ns" rollout status daemonset/node-reader --timeout=180s >/dev/null ||
        { echo "node-reader: the DaemonSet is not ready on every node" >&2; exit 1; }
fi

failed=0
for node in $(k get nodes -o jsonpath='{.items[*].metadata.name}'); do
    pod=$(k -n "$ns" get pods -l app=node-reader --field-selector "spec.nodeName=$node,status.phase=Running" \
        -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)
    if [ -z "$pod" ]; then
        echo "node-reader: $node has no running reader" >&2
        failed=1
        continue
    fi
    if line=$(k -n "$ns" exec "$pod" -- grep -H '^nr_throttled' /sys/fs/cgroup/cpu.stat 2>&1); then
        echo "node-reader: $node ok: $line"
    else
        echo "node-reader: $node cannot read its cgroup root: $line" >&2
        failed=1
    fi
done
exit $failed
