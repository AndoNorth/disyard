# Sourced by the scripts that run pytest. Sets basetemp to a new folder for the run's --basetemp and removes the folder
# when the sourcing script exits.
# Under nix develop pytest's default basetemp lies in a TMPDIR of the shell's own, so its rotation of old runs, which
# works within one TMPDIR, never removes a run, and /tmp can be a tmpfs held in memory.
# A folder per run keeps runs from several checkouts apart, and a --basetemp passed after this one wins.
basetemp_root=${XDG_CACHE_HOME:-$HOME/.cache}/disyard/pytest
mkdir -p "$basetemp_root"
basetemp=$(mktemp -d "$basetemp_root/run.XXXXXX")
# The exit status stays the run's own: under set -e a failed command in an EXIT trap would replace it.
trap 'rm -rf "$basetemp" || true' EXIT
