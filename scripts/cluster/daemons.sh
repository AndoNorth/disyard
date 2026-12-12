#!/usr/bin/env bash
# Prints what the daemon set pods of one node request before any module or slot pod, as "<cpu millicores> <memory MiB>".
# Every node runs kind's own daemon sets and the node-reader DaemonSet that up.sh applies, so budget.sh and slots.sh
# take this once per node. The node-reader figures are read from its manifest, so a change there reaches both.
# Usage: daemons.sh. Exit 0 printed, 1 a request in the manifest is not a quantity this script reads, 2 usage.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"
# shellcheck source=/dev/null
source scripts/verify/cluster/lib/tools.sh

[ $# -eq 0 ] || { echo "usage: daemons.sh" >&2; exit 2; }

# kindnet's requests, measured on the kind node image of deploy/versions.yaml; kube-proxy requests nothing.
KIND_CPU_MILLI=100
KIND_MEM_MIB=50
reader=deploy/node-reader/node-reader.yaml

milli() { case $1 in *m) echo "${1%m}" ;; *) awk -v c="$1" 'BEGIN { print c * 1000 }' ;; esac; }
mib() { case $1 in *Gi) echo $((${1%Gi} * 1024)) ;; *Mi) echo "${1%Mi}" ;; *) echo "bad quantity in $reader: $1" >&2; return 1 ;; esac; }

requests=$(yq 'select(.kind == "DaemonSet") | .spec.template.spec.containers[] |
    (.resources.requests.cpu // "0m") + " " + (.resources.requests.memory // "0Mi")' "$reader")
cpu=$KIND_CPU_MILLI mem=$KIND_MEM_MIB
while read -r rc rm; do
    c=$(milli "$rc")
    m=$(mib "$rm")
    cpu=$((cpu + c)) mem=$((mem + m))
done <<<"$requests"
echo "$cpu $mem"
