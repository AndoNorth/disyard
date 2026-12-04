#!/usr/bin/env bash
# One cluster session; SOAK_ONLY=1 skips the burst, the reads and the 100,000 reads and runs the module alone.
# One cluster session. Run as: flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 bash driver.sh
set -uo pipefail
S=${SESSION_DIR:?the directory of the session data}
W=${REPO:?the repository checkout}
export DSY_LOAD_STATE=$S/state DSY_OBS=on DSY_CLUSTER_LOCK_HELD=1 DATA=$S
mkdir -p "$S/state" "$S/out" "$S/logs"
cd "$W" || exit 1
K="kubectl --context kind-dsy"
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
  printf 'epoch\tmemavail_kb\tload1\tdocker_mem_mib\tdocker_cpu_pct\tvolumes\tdf_used_kb\tevicted_pods\tsimulate_scratch_mib\n' >"$S/samples.tsv"
  while :; do
    local mem load dm dc vol="-" du="-" ev sc
    mem=$(awk '/MemAvailable/{print $2}' /proc/meminfo); load=$(cut -d' ' -f1 /proc/loadavg)
    read -r dm dc < <(docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}' 2>/dev/null | awk '$1 ~ /^dsy/ {split($2,a,"MiB"); m=a[1]; if ($2 ~ /GiB/) {split($2,b,"GiB"); m=b[1]*1024}; mm+=m; c=$NF; sub("%","",c); cc+=c} END{printf "%d %.1f\n", mm, cc}')
    if [ $((i % 6)) -eq 0 ]; then
      vol=$(docker system df --format '{{.Type}}={{.Size}}' 2>/dev/null | tr '\n' ' '); du=$(df --output=used / | tail -1 | tr -d ' ')
    fi
    ev=$($K get pods -A --no-headers 2>/dev/null | grep -c Evicted)
    sc=$(for p in $($K -n dsy-workers get pods --no-headers -o custom-columns=N:.metadata.name 2>/dev/null | grep '^simulate-worker'); do $K -n dsy-workers exec "$p" -- du -sm /var/dsy 2>/dev/null | cut -f1; done | sort -n | tail -1)
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date +%s)" "$mem" "$load" "${dm:-0}" "${dc:-0}" "$vol" "$du" "${ev:-0}" "${sc:--}" >>"$S/samples.tsv"
    i=$((i + 1)); sleep 20
  done
}
pgsampler() {
  printf 'epoch\tusename\tstate\tcount\n' >"$S/pg-connections.tsv"
  printf 'epoch\ttotal\tmax_connections\n' >"$S/pg-connections-total.tsv"
  while :; do
    local t; t=$(date +%s)
    $K -n dsy-infra exec appdb-0 -- psql -U postgres -At -F $'\t' -c "select coalesce(usename,'-'), coalesce(state,'-'), count(*) from pg_stat_activity where backend_type='client backend' group by 1,2" 2>/dev/null | awk -v t="$t" -F'\t' '{print t"\t"$1"\t"$2"\t"$3}' >>"$S/pg-connections.tsv"
    $K -n dsy-infra exec appdb-0 -- psql -U postgres -At -F $'\t' -c "select count(*), current_setting('max_connections') from pg_stat_activity where backend_type='client backend'" 2>/dev/null | awk -v t="$t" -F'\t' '{print t"\t"$1"\t"$2}' >>"$S/pg-connections-total.tsv"
    sleep 10
  done
}
restartsampler() {
  printf 'epoch\tnamespace\tpod\trestarts\n' >"$S/restarts.tsv"
  while :; do
    local t; t=$(date +%s)
    $K get pods -A --no-headers -o custom-columns='NS:.metadata.namespace,POD:.metadata.name,R:.status.containerStatuses[*].restartCount' 2>/dev/null | awk -v t="$t" '{print t"\t"$1"\t"$2"\t"$3}' >>"$S/restarts.tsv"
    sleep 30
  done
}
cs() { $K -n "$1" exec "$2" -- cat /sys/fs/cgroup/cpu.stat; }

ph lock_taken
sampler & SAMP=$!
pgsampler & PGS=$!
restartsampler & RSS=$!
trap 'kill $SAMP $PGS $RSS 2>/dev/null' EXIT
docker system df >"$S/docker-df-before.txt" 2>&1; df / >"$S/df-before.txt"

ph up_start; timed just_up nix develop -c just up; ph up_end
ph tilt_start; timed tilt nix develop -c scripts/tilt/run.sh ci; ph tilt_end
timed cluster_verify nix develop -c just cluster-verify
timed smoke nix develop -c just smoke
$K get deploy -A -o custom-columns='NS:.metadata.namespace,NAME:.metadata.name,REPL:.spec.replicas,CPU_REQ:.spec.template.spec.containers[0].resources.requests.cpu,CPU_LIM:.spec.template.spec.containers[0].resources.limits.cpu,MEM_LIM:.spec.template.spec.containers[0].resources.limits.memory' >"$S/limits-deploy.txt" 2>&1
$K get sts -A -o custom-columns='NS:.metadata.namespace,NAME:.metadata.name,CPU_LIM:.spec.template.spec.containers[0].resources.limits.cpu' >>"$S/limits-deploy.txt" 2>&1
$K -n dsy-infra exec appdb-0 -- psql -U postgres -At -c "show max_connections" >"$S/pg-max-connections.txt" 2>&1
git -C "$W" rev-parse HEAD >"$S/commit.txt"

if [ -z "${SOAK_ONLY:-}" ]; then
  # A: burst-2k alone, at its original size of 2,000 jobs (a scratch copy of the preset, the preset in the repository is not changed)
  sed -E 's/^jobs: [0-9]+/jobs: 2000/' "$W/packages/loadgen/src/dsy_loadgen/presets/burst-2k.yaml" >"$S/burst-2k-2000.yaml"
  grep -E '^jobs:' "$S/burst-2k-2000.yaml" >"$S/burst-2k-jobs.txt"
  ph burst_run_start
  timed burst_run nix develop -c just load-test run "$S/burst-2k-2000.yaml" --run-id r2k
  ph burst_run_end
  ph burst_reconcile_start
  timed burst_reconcile nix develop -c just load-test reconcile r2k --wait
  ph burst_reconcile_end
  $K get pods -A -o wide >"$S/pods-after-burst.txt" 2>&1
  $K get events -A --sort-by=.lastTimestamp >"$S/events-after-burst.txt" 2>&1
  for p in $($K -n dsy-workers get pods --no-headers -o custom-columns=N:.metadata.name | grep '^simulate-worker'); do $K -n dsy-workers logs "$p" --timestamps >"$S/simulate-after-burst.log" 2>&1; $K -n dsy-workers exec "$p" -- sh -c 'du -sm /var/dsy; find /var/dsy -maxdepth 3 | head -50' >"$S/simulate-scratch-after-burst.txt" 2>&1; done
  $K -n dsy-infra exec appdb-0 -- psql -U postgres -At -F $'\t' -c "select datname from pg_database" >"$S/pg-databases.txt" 2>&1
  ph aggregate_start
  timed aggregate_r2k_1 nix develop -c just load-test aggregate r2k
  timed aggregate_r2k_2 nix develop -c just load-test aggregate r2k
  ph aggregate_end
  ph reads_start
  for n in 1 2 4 8 12 16; do
    max=2000; [ $n -le 2 ] && max=600
    cs dsy-infra appdb-0 >"$S/cs-appdb-before-$n.txt" 2>&1
    python3 "$W/docs/delivery/epics/21-load-cli-evidence/profile/tools/read_rate.py" r2k $n $max >>"$S/read-rate-2000.txt" 2>&1
    cs dsy-infra appdb-0 >"$S/cs-appdb-after-$n.txt" 2>&1
  done
  ph reads_end

fi

# B: the whole cluster module of the exit test
ph pytest_start
nix develop -c env DSY_LOAD_API=127.0.0.1:18081,127.0.0.1:18080 uv run --frozen python -m pytest packages/loadgen/tests/e2e -m cluster -v -s -p no:cacheprovider --durations=0 --junitxml="$S/junit.xml" 2>&1 | awk '{print strftime("%s") "\t" $0; fflush()}' >"$S/out/pytest-stamped.txt"
echo "pytest exit=${PIPESTATUS[0]}" >>"$S/timings.txt"
cut -f2- "$S/out/pytest-stamped.txt" >"$S/out/pytest.txt"
ph pytest_end
$K get pods -A -o wide >"$S/pods-after-pytest.txt" 2>&1
$K get events -A --sort-by=.lastTimestamp >"$S/events-after-pytest.txt" 2>&1

if [ -z "${SOAK_ONLY:-}" ]; then
  # C: 100,000 job reads over the cancelled jobs of the step 12 call
  # shellcheck disable=SC2010
  run100k=$(ls -t "$S/state" | grep call100k | head -1)
  echo "$run100k" >"$S/run100k.txt"
  ph reads100k_start
  python3 "$W/docs/delivery/epics/21-load-cli-evidence/profile/tools/read_rate.py" "$run100k" 12 >"$S/read-rate-100k.txt" 2>&1
  ph reads100k_end
fi
docker system df >"$S/docker-df-peak.txt" 2>&1; df / >"$S/df-peak.txt"
$K get pods -A -o wide >"$S/pods-final.txt" 2>&1
$K get events -A --sort-by=.lastTimestamp >"$S/events-final.txt" 2>&1
for ns in dsy-control dsy-workers dsy-infra; do for p in $($K -n $ns get pods --no-headers -o custom-columns=N:.metadata.name); do
  $K -n $ns logs "$p" --all-containers --timestamps >"$S/logs/$ns-$p.log" 2>&1
  $K -n $ns logs "$p" --all-containers --previous --timestamps >"$S/logs/$ns-$p.previous.log" 2>/dev/null || rm -f "$S/logs/$ns-$p.previous.log"
done; done
ph driver_done_cluster_up
touch "$S/DRIVER_DONE"
while [ ! -e "$S/RELEASE" ]; do sleep 5; done
ph nuke_start; timed nuke nix develop -c just nuke; ph nuke_end
docker system df >"$S/docker-df-after-nuke.txt" 2>&1; df / >"$S/df-after-nuke.txt"
ph lock_released
touch "$S/ALL_DONE"
