#!/usr/bin/env bash
# The smoke gate: after a deploy, says whether the platform is healthy within a 300 s budget, by checking that every
# layer answers and that one level 0 job goes through and produces the known answer.
# Attaches to the running cluster dsy and never starts, deploys or tears one down.
# The driver prints one "ok|FAIL|skip <row> <detail>" line per row, then a count line.
# Exit 0 every row ok, 1 a row failed or the budget ran out, 2 usage, 4 refused: no cluster dsy, one started for
# another preset, or the cluster lock was not taken in time.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

preset=${DSY_PRESET:-ci}
budget_s=300

for tool in kind kubectl flock timeout uv yq; do
    command -v "$tool" >/dev/null || { echo "usage: $tool not on PATH, run inside nix develop" >&2; exit 2; }
done

# The pool workers the job runs on are in the ci module selection, which the soak profile reuses.
modules=$(yq ".profiles.\"$preset\".modules // \"$preset\"" deploy/tilt/profiles.yaml)
[ "$modules" = ci ] || { echo "usage: smoke needs a preset that deploys the ci modules with the pool workers, not $preset" >&2; exit 2; }

# Unlike up.sh, a lock wait that runs out is a refusal, so a queued gate is not mistaken for a failed one.
# shellcheck source=/dev/null
source scripts/cluster/lock.sh
cluster_lock 4

# On the budget the driver gets SIGINT to print its last rows and cancel its job, and is killed 10 s later.
rc=0
timeout -s INT -k 10 "$budget_s" uv run --frozen python -m dsy_acceptance.smoke || rc=$?
case $rc in
    0 | 1 | 2 | 4) exit "$rc" ;;
    124) exit 1 ;;
    137)
        echo "FAIL budget"
        echo "smoke $preset: budget ran out after $budget_s s"
        exit 1
        ;;
    *)
        echo "FAIL driver exited $rc"
        exit 1
        ;;
esac
