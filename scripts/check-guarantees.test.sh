#!/usr/bin/env bash
# shellcheck disable=SC2016  # the backticks are the literal markdown of an id row, not a command substitution
# Self-test for check-guarantees.sh: a matching tree passes and prints its pending ids, a document naming an id the
# catalogue lacks exits 1 naming it, a guarantee with no id exits 1, and --final fails on an id without a test.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
check="$here/check-guarantees.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# Tree with catalogue ids alpha (test exists) and beta (test missing), and a document that traces four guarantees.
build() {
  local r="$work/$1"
  mkdir -p "$r/docs" "$r/contracts/scenario" "$r/tests"
  cat > "$r/contracts/scenario/catalogue.yaml" <<'D'
entries:
  - id: alpha
    test: tests/test_a.py::test_alpha
  - id: beta
    test: tests/test_a.py::test_beta
D
  printf 'def test_alpha():\n    pass\n' > "$r/tests/test_a.py"
  {
    for n in 1 2 3 4; do printf '## Guarantee %s: x\n\n| Id | Scenario |\n| --- | --- |\n| `alpha` | a |\n\n' "$n"; done
    printf '## Revisit\n\n| `beta` | b |\n'
  } > "$r/docs/guarantees.md"
}

run() { rc=0; out=$(DSY_GUARANTEES_ROOT="$work/$1" "$check" "${@:2}" 2>&1) || rc=$?; }

pass=0
expect() {
  local name=$1 want=$2 grepfor=${3:-}
  if [ "$want" = 0 ] && [ "$rc" = 0 ] && { [ -z "$grepfor" ] || grep -q "$grepfor" <<<"$out"; }; then :
  elif [ "$want" != 0 ] && [ "$rc" = "$want" ] && grep -q "$grepfor" <<<"$out"; then :
  else echo "FAIL $name: rc=$rc out='$out'"; exit 1; fi
  echo "ok   $name"; pass=$((pass + 1))
}

build ok; run ok; expect matching 0 'pending: beta'
build unknown; echo '| `gamma` | c |' >> "$work/unknown/docs/guarantees.md"; run unknown; expect unknown-id 1 'names gamma'
build empty
awk '/^## /{s = ($3 == "3:")} !(s && /^\| `alpha`/)' "$work/empty/docs/guarantees.md" > "$work/g" && mv "$work/g" "$work/empty/docs/guarantees.md"
run empty; expect no-id 1 'guarantee 3 names no catalogue id'
build final; run final --final; expect final-no-test 1 'beta has no test'
build usage; run usage --bogus; expect usage 2 'usage:'
echo "$pass cases passed"
