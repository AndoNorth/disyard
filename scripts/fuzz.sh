#!/usr/bin/env bash
# Fuzz the job document validator with Atheris, seeded with the contract vectors.
#   scripts/fuzz.sh [seconds]     default 60; a crash leaves its input in $FUZZ_OUT and exits non-zero
# atheris comes in through uv --with, so it is in no lockfile and in no dependency of check.
set -euo pipefail

repo=$(git rev-parse --show-toplevel)
seconds=${1:-60}
work=${FUZZ_WORK:-$(mktemp -d)}
out=${FUZZ_OUT:-$work/findings}
mkdir -p "$work/corpus" "$out"
n=0
while IFS= read -r -d '' f; do
  cp "$f" "$work/corpus/seed-$((n++)).json"
done < <(find "$repo/contracts/job/vectors" -name '*.json' -not -name resolver.json -print0)
echo "seeded with $n vectors" >&2
cd "$repo"
uv run --frozen --with atheris==3.1.0 python packages/jobcheck/fuzz/fuzz_validate.py \
  -max_total_time="$seconds" -artifact_prefix="$out/" "$work/corpus"
