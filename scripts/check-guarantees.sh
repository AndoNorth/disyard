#!/usr/bin/env bash
# shellcheck disable=SC2016  # the backticks are the literal markdown of an id row, not a command substitution
# Fails when docs/guarantees.md names an id that contracts/scenario/catalogue.yaml lacks, or when a guarantee names no id.
# A catalogue id is written in backticks in the document. Ids whose test does not exist yet are printed as "pending".
# --final also fails for each catalogue id whose test file or test function is missing, as the exit test of #15 runs it.
# DSY_GUARANTEES_ROOT points at another tree, which the self-test uses.
set -euo pipefail
root=${DSY_GUARANTEES_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}
doc=$root/docs/guarantees.md
cat=$root/contracts/scenario/catalogue.yaml
final=0
case "${1:-}" in
    "") ;;
    --final) final=1 ;;
    *) echo "usage: check-guarantees.sh [--final]" >&2; exit 2 ;;
esac
[ -f "$doc" ] || { echo "error: $doc not found" >&2; exit 1; }
[ -f "$cat" ] || { echo "error: $cat not found" >&2; exit 1; }

# "<id> <test>" per catalogue entry.
entries=$(awk '/^  - id: /{id=$3} /^    test: /{print id, $2}' "$cat")
ids=$(cut -d' ' -f1 <<<"$entries")
[ -n "$ids" ] || { echo "error: no entries read from $cat" >&2; exit 1; }

rc=0
# Backticked lowercase_with_underscores tokens that are not catalogue ids are not ids at all (commands, keys), so a
# document names an id only inside the id tables, whose rows start with "| `id`".
named=$(sed -n 's/^| `\([a-z][a-z0-9_]*\)`.*/\1/p' "$doc" | sort -u)
while IFS= read -r id; do
    [ -z "$id" ] || grep -qx "$id" <<<"$ids" || {
        echo "error: docs/guarantees.md names $id, which is not in contracts/scenario/catalogue.yaml" >&2
        rc=1
    }
done <<<"$named"

# Each "## Guarantee N" section must hold at least one table row naming an id.
for n in 1 2 3 4; do
    section=$(awk -v n="$n" '/^## /{in_s = ($0 ~ "^## Guarantee " n "[: ]")} in_s' "$doc")
    [ -n "$section" ] || { echo "error: docs/guarantees.md has no section 'Guarantee $n'" >&2; rc=1; continue; }
    grep -q '^| `[a-z]' <<<"$section" || { echo "error: guarantee $n names no catalogue id" >&2; rc=1; }
done

pending=0
while read -r id test; do
    file=${test%%::*}
    fn=${test##*::}
    if [ -f "$root/$file" ] && grep -q "def $fn\b" "$root/$file"; then continue; fi
    pending=$((pending + 1))
    if [ "$final" = 1 ]; then
        echo "error: $id has no test: $test" >&2
        rc=1
    else
        echo "pending: $id"
    fi
done <<<"$entries"
[ "$final" = 1 ] || echo "$pending of $(wc -l <<<"$ids") ids pending"
exit $rc
