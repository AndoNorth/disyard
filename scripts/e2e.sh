#!/usr/bin/env bash
# The end to end suite (level 4): runs the smoke gate first, then the scenarios, in a 600 s budget.
# Attaches to the running cluster dsy with the observability stack on and never starts, deploys or tears one down.
# The suite prints one "ok|FAIL|skip <scenario> <detail>" line per scenario, then a count line.
# Exit 0 every scenario ok, 1 a scenario or the smoke gate failed or the budget ran out, 2 usage, 4 refused: no cluster
# dsy, the observability stack off, or the cluster lock was not taken in time.
# A caller that holds the cluster lock for several runs sets DSY_CLUSTER_LOCK_HELD, which this script then does not take.
#
# e2e.sh -k <expr> runs only the scenarios whose tests match the pytest expression, after the whole smoke gate.
#
# e2e.sh --loop <n> runs n full passes (smoke gate, then scenarios, each with its own budget) on one hold of the cluster lock,
# so the passes are consecutive on one deploy. It prints one "pass i/n ok|FAIL" line per pass and a count line,
# and stops at the first failure with that pass's exit code. The loop is for the exit-test window only:
# it holds the cluster for hours, so announce it to the other lanes before starting.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

preset=${DSY_PRESET:-ci}
budget_s=600

loop=
select=
usage() { echo "usage: e2e.sh [--loop <n>] [-k <expr>]${1:+, $1}" >&2; exit 2; }
while [ $# -gt 0 ]; do
    case $1 in
        --loop)
            loop=${2:-}
            case $loop in
                '' | *[!0-9]* | 0*) usage "n a positive integer, not '$loop'" ;;
            esac
            shift 2
            ;;
        -k)
            select=${2:-}
            [ -n "$select" ] || usage "-k takes a pytest expression"
            shift 2
            ;;
        *) usage ;;
    esac
done

# Only ci deploys the pool workers the jobs run on, and with the stack on, the query step.
[ "$preset" = ci ] || { echo "usage: e2e needs preset ci, the only preset that deploys the pool workers, not $preset" >&2; exit 2; }
for tool in kind kubectl flock timeout uv; do
    command -v "$tool" >/dev/null || { echo "usage: $tool not on PATH, run inside nix develop" >&2; exit 2; }
done

# A lock wait that runs out is a refusal, so a queued run is not mistaken for a failed one.
# shellcheck source=/dev/null
source scripts/cluster/lock.sh
cluster_lock 4

# One pass in a subshell, so its exits end the pass and not the loop.
run_pass() {
    [ "$(scripts/cluster/obs.sh)" = on ] || { echo "refused: the cluster has the observability stack off, start it with DSY_OBS=on just up" >&2; exit 4; }
    case $'\n'$(kind get clusters 2>/dev/null)$'\n' in
        *$'\n'dsy$'\n'*) ;;
        *) echo "refused: no kind cluster dsy, start one with just up" >&2; exit 4 ;;
    esac

    # Every level runs only when the level below it is green, and smoke reports its own rows and exit.
    rc=0
    scripts/smoke.sh || rc=$?
    [ "$rc" -eq 0 ] || exit "$rc"

    # On the budget the suite gets SIGINT to restore shared state and print its last lines, and is killed 10 s later.
    rc=0
    timeout -s INT -k 10 "$budget_s" uv run --frozen pytest packages/acceptance/tests/e2e -q -p no:cacheprovider ${select:+-k "$select"} || rc=$?
    case $rc in
        0 | 1) exit "$rc" ;;
        124) exit 1 ;;
        137)
            echo "FAIL budget"
            echo "e2e $preset: budget ran out after $budget_s s"
            exit 1
            ;;
        5)
            echo "FAIL scenarios none collected"
            exit 1
            ;;
        *)
            echo "FAIL suite exited $rc"
            exit 1
            ;;
    esac
}

if [ -z "$loop" ]; then
    (run_pass)
    exit $?
fi

ok=0
for ((i = 1; i <= loop; i++)); do
    rc=0
    (run_pass) || rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "pass $i/$loop FAIL (exit $rc)"
        echo "e2e loop: $ok ok, 1 failed"
        exit "$rc"
    fi
    ok=$i
    echo "pass $i/$loop ok"
done
echo "e2e loop: $ok ok, 0 failed"
