#!/usr/bin/env bash
# One cluster session. Run as: flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 bash driver.sh
set -uo pipefail
S=${SESSION_DIR:?the directory of the session data}
W=${REPO:?the repository checkout}
export DSY_LOAD_STATE=$S/state DSY_OBS=on DSY_CLUSTER_LOCK_HELD=1 DATA=$S
mkdir -p "$S/state" "$S/out"
cd "$W" || exit 1
ph() { echo "$1 $(date +%s)" >>"$S/phases.txt"; }
timed() { # name cmd...
  local n=$1; shift; local s e; s=$(date +%s.%N)
  "$@" >"$S/out/$n.txt" 2>&1; local rc=$?
  e=$(date +%s.%N)
  printf '%s exit=%s wall_s=%.1f start=%.0f end=%.0f\n' "$n" "$rc" "$(echo "$e - $s" | bc)" "$s" "$e" >>"$S/timings.txt"
  return $rc
}
sampler() {
  local i=0
  printf 'epoch\tmemavail_kb\tload1\tdocker_mem_mib\tdocker_cpu_pct\tvolumes\tdf_used_kb\n' >"$S/samples.tsv"
  while :; do
    local mem load dm dc vol="-" du="-"
    mem=$(awk '/MemAvailable/{print $2}' /proc/meminfo); load=$(cut -d' ' -f1 /proc/loadavg)
    read -r dm dc < <(docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}' 2>/dev/null | awk '$1 ~ /^dsy/ {split($2,a,"MiB"); m=a[1]; if ($2 ~ /GiB/) {split($2,b,"GiB"); m=b[1]*1024}; mm+=m; c=$NF; sub("%","",c); cc+=c} END{printf "%d %.1f\n", mm, cc}')
    if [ $((i % 6)) -eq 0 ]; then
      vol=$(docker system df --format '{{.Type}}={{.Size}}' 2>/dev/null | tr '\n' ' '); du=$(df --output=used / | tail -1 | tr -d ' ')
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date +%s)" "$mem" "$load" "${dm:-0}" "${dc:-0}" "$vol" "$du" >>"$S/samples.tsv"
    i=$((i + 1)); sleep 20
  done
}
cs() { kubectl --context kind-dsy -n "$1" exec "$2" -- cat /sys/fs/cgroup/cpu.stat; }

ph lock_taken
sampler & SAMP=$!
trap 'kill $SAMP 2>/dev/null' EXIT
docker system df >"$S/docker-df-before.txt" 2>&1; df / >"$S/df-before.txt"

ph up_start; timed just_up nix develop -c just up; ph up_end
ph tilt_start; timed tilt nix develop -c scripts/tilt/run.sh ci; ph tilt_end
timed cluster_verify nix develop -c just cluster-verify
timed smoke nix develop -c just smoke
kubectl --context kind-dsy get deploy -A -o custom-columns='NS:.metadata.namespace,NAME:.metadata.name,REPL:.spec.replicas,CPU_REQ:.spec.template.spec.containers[0].resources.requests.cpu,CPU_LIM:.spec.template.spec.containers[0].resources.limits.cpu,MEM_LIM:.spec.template.spec.containers[0].resources.limits.memory' >"$S/limits-deploy.txt" 2>&1
kubectl --context kind-dsy get sts -A -o custom-columns='NS:.metadata.namespace,NAME:.metadata.name,CPU_LIM:.spec.template.spec.containers[0].resources.limits.cpu' >>"$S/limits-deploy.txt" 2>&1
git -C "$W" rev-parse HEAD >"$S/commit.txt"

# A: burst-2k alone
ph burst_run_start
timed burst_run nix develop -c just load-test run packages/loadgen/src/dsy_loadgen/presets/burst-2k.yaml --run-id r2k
ph burst_run_end
ph burst_reconcile_start
timed burst_reconcile nix develop -c just load-test reconcile r2k --wait
ph burst_reconcile_end
ph aggregate_start
timed aggregate_r2k_1 nix develop -c just load-test aggregate r2k
timed aggregate_r2k_2 nix develop -c just load-test aggregate r2k
ph aggregate_end
# direct reads on the control API, r2k, at several in flight
ph reads_start
for n in 1 2 4 8 12 16; do
  max=2000; [ $n -le 2 ] && max=600
  cs dsy-infra appdb-0 >"$S/cs-appdb-before-$n.txt" 2>&1
  python3 "$W/docs/delivery/epics/21-load-cli-evidence/profile/tools/read_rate.py" r2k $n $max >>"$S/read-rate-2000.txt" 2>&1
  cs dsy-infra appdb-0 >"$S/cs-appdb-after-$n.txt" 2>&1
done
ph reads_end

# B: the whole cluster module of the exit test
ph pytest_start
nix develop -c env DSY_LOAD_API=127.0.0.1:18081,127.0.0.1:18080 uv run --frozen python -m pytest packages/loadgen/tests/e2e -m cluster -v -s -p no:cacheprovider --durations=0 --junitxml="$S/junit.xml" >"$S/out/pytest.txt" 2>&1
echo "pytest exit=$?" >>"$S/timings.txt"
ph pytest_end

# C: 100,000 job reads over the cancelled jobs of the step 12 call
# shellcheck disable=SC2010
run100k=$(ls -t "$S/state" | grep call100k | head -1)
echo "$run100k" >"$S/run100k.txt"
ph reads100k_start
python3 "$W/docs/delivery/epics/21-load-cli-evidence/profile/tools/read_rate.py" "$run100k" 12 >"$S/read-rate-100k.txt" 2>&1
ph reads100k_end
docker system df >"$S/docker-df-peak.txt" 2>&1; df / >"$S/df-peak.txt"
ph driver_done_cluster_up
# the cluster stays up for the screenshots; teardown is a separate step
touch "$S/DRIVER_DONE"
while [ ! -e "$S/RELEASE" ]; do sleep 5; done
ph nuke_start; timed nuke nix develop -c just nuke; ph nuke_end
docker system df >"$S/docker-df-after-nuke.txt" 2>&1; df / >"$S/df-after-nuke.txt"
ph lock_released
touch "$S/ALL_DONE"
