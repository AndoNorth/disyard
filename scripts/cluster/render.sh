#!/usr/bin/env bash
# Renders the ctlptl cluster and registry files and one kubelet patch per node from a preset, without starting anything.
# Usage: render.sh <preset>. Writes <dir>/<preset>/{cluster.yaml,registry.yaml,limits.yaml,patches/<node>/*.yaml} and
# prints the directory. DSY_OBS=on sizes the obs node at the preset's obs_stack. DSY_HOST_MEM_KIB and DSY_HOST_CPUS override the host size read from the docker daemon. The kind cluster is always named dsy, so every preset renders the same context and container names.
# The directory is DSY_RENDER_DIR, or a cache directory outside the tree, because the output holds ctlptl, kubeadm and
# kubelet documents that the repo's manifest lint has no schema for.
# Exit 0 rendered, 1 the preset or a table is invalid, 2 usage, including DSY_OBS=on on a preset without obs_stack.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"
# shellcheck source=/dev/null
source scripts/verify/cluster/lib/tools.sh

[ $# -eq 1 ] || { echo "usage: render.sh <preset>" >&2; exit 2; }
name=$1
preset=deploy/presets/$name.yaml
[ -f "$preset" ] || { echo "usage: render.sh <preset>: no $preset" >&2; exit 2; }

contracts/preset/check.sh "$preset" >&2 || exit 1
sized=$(scripts/cluster/obs.sh preset "$name") || exit $?
contracts/topology/check.sh contracts/topology/topology.yaml >&2 || exit 1

scripts/cluster/slots.sh "$name" >&2 || exit 1

ports=$(yq '.host.ports' "$preset")
if [ -f "$ports" ]; then
    contracts/preset/check.sh "$ports" >&2 || exit 1
fi

# The infra node keeps its persistent volumes in the preset's host data directory, which outlives the cluster.
# The directory is created here so it belongs to the user and not to the root that the node container runs as.
data_dir=$(yq '.host.data_dir' "$preset")
data_dir=${data_dir/#\~/$HOME}
VOLUME_DIR=/var/local-path-provisioner

pool_label=$(yq '.pool_label' contracts/topology/topology.yaml)
taint_effect=$(yq '.taint_effect' contracts/topology/topology.yaml)
image="kindest/node:$(yq '.kind_node_image.version' deploy/versions.yaml)@$(yq '.kind_node_image.digest' deploy/versions.yaml)"
registry_image="registry:$(yq '.images.registry.version' deploy/versions.yaml)@$(yq '.images.registry.digest' deploy/versions.yaml)"
registry_name=dsy-registry
registry_port=$(awk '$1 == "registry" { print $2 }' scripts/dev-ports.map)
# The control plane keeps kubeadm's own taint, so it is registered without a pool label or taint of its own.
# A cpu reservation for system daemons is not part of the preset contract, so every node reserves the same amount.
SYSTEM_RESERVED_CPU=100m
# kind patches a kubeadm document only when the patch carries the apiVersion kind generated for the node image, and it
# ignores a mismatch silently. v1beta3 is what kind generates for the pinned node image, and up.sh checks the labels.
KUBEADM_API=kubeadm.k8s.io/v1beta3
PATCH_DIR=/etc/dsy-patches

# The kubelet sizes a node from the host that runs the node containers, so the same host figures decide the reservation.
host_mem_kib=${DSY_HOST_MEM_KIB:-$(docker info --format '{{.MemTotal}}' | awk '{ print int($1 / 1024) }')}
host_cpus=${DSY_HOST_CPUS:-$(docker info --format '{{.NCPU}}')}

out=${DSY_RENDER_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/disyard/cluster}/$name
rm -rf "$out"
mkdir -p "$out"

# Hard limits of every node container, one entry per kind node in kind's own naming order (control-plane, worker,
# worker2, ...). Memory swap equals memory, so no node can grow past its declared size. kind has no limit setting,
# so limits.sh applies this file with docker update once the nodes exist.
limits_head() { printf 'cluster: dsy\nnodes:\n'; }
limit_entry() { # <kind node name> <role> <cpus> <memory_mib>
    printf '  - container: dsy-%s\n    role: %s\n    cpus: %s\n    memory_mib: %s\n    memory_swap_mib: %s\n' \
        "$1" "$2" "$3" "$4" "$4"
}
limits_head >"$out/limits.yaml"
kind_index=0

indent() { sed 's/^/          /'; }

# kubelet_patch <memory_mib> <cpus> <role>: the per-node kubelet configuration, applied by kubeadm as a merge patch because a
# joining node otherwise takes the control plane's kubelet configuration.
# The eviction threshold follows the rule in contracts/preset/README.md. The kubelet reads capacity from the host, not
# from the container limit, so the rest of the host is reserved and allocatable equals the node size minus the threshold.
# A node larger than the host reserves nothing, because up.sh refuses a preset the host cannot hold.
# On the nodes that run task pods a container past its limit loses one process, normally the task's child, instead of
# the whole container, so the worker survives and the attempt ends at once with its pool's OOM class instead of timing
# out its heartbeat; infra and obs pods keep the group kill.
kubelet_patch() {
    local reserved=$((256 + ($1 + 15) / 16))
    local mem_gap=$((host_mem_kib - $1 * 1024)) cpu_gap
    cpu_gap=$(awk -v host="$host_cpus" -v node="$2" -v base="${SYSTEM_RESERVED_CPU%m}" \
        'BEGIN { gap = (host - node) * 1000; if (gap < 0) gap = 0; print gap + base }')
    local single_kill=""
    case "$3" in compile | simulate | aggregate) single_kill=$'singleProcessOOMKill: true\n' ;; esac
    cat <<PATCH
${single_kill}systemReserved:
  cpu: ${cpu_gap}m
  memory: $((mem_gap > 0 ? mem_gap : 0))Ki
evictionHard:
  memory.available: ${reserved}Mi
PATCH
}

# kubeadm_patch <role>: the kubeadm registration of one node, with the directory holding its kubelet patch.
kubeadm_patch() {
    if [ "$1" = control-plane ]; then
        printf 'apiVersion: %s\nkind: InitConfiguration\npatches:\n  directory: %s\n' "$KUBEADM_API" "$PATCH_DIR"
        return
    fi
    local pool
    pool=$(yq ".pools.$1" contracts/topology/topology.yaml)
    cat <<PATCH
apiVersion: $KUBEADM_API
kind: JoinConfiguration
patches:
  directory: $PATCH_DIR
nodeRegistration:
  kubeletExtraArgs:
    node-labels: $pool_label=$pool
  taints:
    - key: $pool_label
      value: $pool
      effect: $taint_effect
PATCH
}

# etcd_patch: the nodes share one host disk, and while a fresh cluster pulls images and starts its databases an etcd
# write stalls for seconds. The API server's etcd health checks then time out, and Tilt takes a failed /livez or
# /readyz as a dead cluster and stops. etcd skips fsync, which removes the longest stalls; the cluster is disposable,
# so a host crash, the only event that loses unsynced writes, costs a just nuke and just up. The etcd checks wait
# 8 s for the write stalls left, which stays under the 10 s Tilt allows one health request.
etcd_patch() {
    cat <<PATCH
apiVersion: $KUBEADM_API
kind: ClusterConfiguration
etcd:
  local:
    extraArgs:
      unsafe-no-fsync: "true"
apiServer:
  extraArgs:
    etcd-healthcheck-timeout: 8s
    etcd-readycheck-timeout: 8s
PATCH
}

{
    cat <<HEAD
apiVersion: ctlptl.dev/v1alpha1
kind: Cluster
product: kind
name: kind-dsy
registry: $registry_name
kindV1Alpha4Cluster:
  name: dsy
  nodes:
HEAD
    # kind lists the control plane first, then the workers in preset order.
    while read -r role count mem cpus; do
        for ((n = 1; n <= count; n++)); do
            if [ "$role" = control-plane ]; then
                kind_name=control-plane
            else
                kind_name=worker$([ "$kind_index" -eq 0 ] || echo $((kind_index + 1)))
                kind_index=$((kind_index + 1))
            fi
            limit_entry "$kind_name" "$role" "$cpus" "$mem" >>"$out/limits.yaml"
            mkdir -p "$out/patches/$kind_name"
            kubelet_patch "$mem" "$cpus" "$role" >"$out/patches/$kind_name/kubeletconfiguration+merge.yaml"
            cat <<NODE
    - role: $([ "$role" = control-plane ] && echo control-plane || echo worker)
      image: $image
NODE
            if [ "$role" = control-plane ] && [ -f "$ports" ]; then
                yq '.ports | length' "$ports" | grep -qx 0 || {
                    echo "      extraPortMappings:"
                    yq '.ports[] | "        - containerPort: " + (.node_port | tostring) + "\n          hostPort: " + (.host_port | tostring) + "\n          listenAddress: 127.0.0.1\n          protocol: TCP"' "$ports"
                }
            fi
            printf '      extraMounts:\n        - hostPath: %s\n          containerPath: %s\n          readOnly: true\n' \
                "$out/patches/$kind_name" "$PATCH_DIR"
            if [ "$role" = infra ]; then
                mkdir -p "$data_dir"
                printf '        - hostPath: %s\n          containerPath: %s\n' "$data_dir" "$VOLUME_DIR"
            fi
            echo "      kubeadmConfigPatches:"
            echo "        - |"
            kubeadm_patch "$role" | indent
            if [ "$role" = control-plane ]; then
                echo "        - |"
                etcd_patch | indent
            fi
        done
    done < <(yq '.nodes | sort_by(.role == "control-plane" | not) | .[] | .role + " " + .count + " " + .memory_mib + " " + .cpus' - <<<"$sized")
} >"$out/cluster.yaml"

# The registry listens on loopback only. ctlptl wires it into the kind nodes as localhost:<port>.
cat >"$out/registry.yaml" <<REGISTRY
apiVersion: ctlptl.dev/v1alpha1
kind: Registry
name: $registry_name
port: $registry_port
listenAddress: 127.0.0.1
image: $registry_image
REGISTRY

echo "$out"
