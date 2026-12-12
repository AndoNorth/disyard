#!/usr/bin/env bash
# Checks the committed characterization reports of docs/characterization/: each dated .json passes
# contracts/baseline/check.sh, is named <date>-<preset>-<point>-<git sha> as its header says, and
# has the .md that its JSON renders (no hand edit); each row of baselines.md links committed baseline
# reports of its own preset and host class. Needs no cluster and is not part of just pre-pr.
#   check-characterization.sh [<folder>]
# Exit 0 every report and row holds, 1 one fails, 2 usage.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

exec uv run --frozen python -m dsy_characterize.report.cli check "$@"
