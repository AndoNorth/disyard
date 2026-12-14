#!/usr/bin/env bash
# Starts Tilt for a preset: `tilt ci` for the unattended presets (ci, soak), `tilt up` for dev.
# The observability switch is the value recorded for the cluster, exported as DSY_OBS over the caller's own.
# ci and soak take the cluster lock and hold it for the run; dev is interactive and stays unlocked.
# ci and soak apply only to a cluster up.sh recorded for the same preset, because the profile picks the services'
# tenancy profile, and the ci one refuses the soak tenants and priority classes.
# Usage: run.sh <ci|dev|soak> [tilt args...]. Exit codes: tilt's own, 2 usage, 4 refused: the cluster was started for
# another preset or has no record, or the lock was not taken.
set -euo pipefail
cd "$(dirname "$0")/../.."
DSY_OBS=$(scripts/cluster/obs.sh)
export DSY_OBS

# The record is read before the lock, so a refusal does not wait, and again once the lock is held, because a cluster
# can be nuked and started for the other preset while this run waits.
refuse_another_owner() {
    local started
    started=$(cat "$(state_dir)/cluster.owner" 2>/dev/null || true)
    [ "$started" = "$1" ] || {
        echo "refused: cluster dsy was started for preset ${started:-unknown}, not $1" >&2
        exit 4
    }
}

preset=${1:-}
[ $# -gt 0 ] && shift
case $preset in
    ci | soak)
        # shellcheck source=/dev/null
        source scripts/lib/state.sh
        # shellcheck source=/dev/null
        source scripts/cluster/lock.sh
        refuse_another_owner "$preset"
        cluster_lock 4
        refuse_another_owner "$preset"
        exec tilt ci "$@" -- --profile "$preset"
        ;;
    dev) exec tilt up "$@" -- --profile dev ;;
    *) echo "usage: run.sh <ci|dev|soak> [tilt args...]" >&2; exit 2 ;;
esac
