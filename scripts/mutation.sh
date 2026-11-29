#!/usr/bin/env bash
# Mutate pure modules of one package with mutmut and record which tests kill each mutant.
#   scripts/mutation.sh <package> <module>...      e.g. scripts/mutation.sh plan binding evolution
# Output goes to $MUTATION_OUT (default a temp dir): <package>-<module>.json per module, and the score rows on stdout.
# mutmut comes in through uv --with, so it is in no lockfile and in no dependency of check.
# The mutated copy must shadow the installed package, which an editable install would not allow, so the run uses
# its own non-editable environment, and each module runs from a staging directory with a plain src layout.
# The staging directory sits in a tree of links to the repository root, so tests that read repository files find them.
set -euo pipefail

repo=$(git rev-parse --show-toplevel)
work=${MUTATION_WORK:-$(mktemp -d)}
out=${MUTATION_OUT:-$work/out}
pkg=$1
shift
mkdir -p "$out"
export UV_PROJECT_ENVIRONMENT=$work/venv
uv sync --frozen --no-editable >&2
# a pytest plugin of the workspace and code that finds repository files from the installed package read them relative to the environment
ln -sfn "$repo/scripts" "$work/venv/scripts"
for entry in $(git -C "$repo" ls-files | cut -d/ -f1 | sort -u); do
  ln -sfn "$repo/$entry" "$work/$entry"
  [ "$entry" = scripts ] || ln -sfn "$repo/$entry" "$work/venv/$entry"
done
uv_run=(uv run --frozen --no-editable --project "$repo" --with mutmut==3.9.0)

echo "| Module | Killed | Survived | Timeout | Total | Score |"
echo "| --- | ---: | ---: | ---: | ---: | ---: |"
for mod in "$@"; do
  dir=$work/$pkg-$mod
  rm -rf "$dir"
  mkdir -p "$dir/src"
  cp -rL "$repo/packages/$pkg/src/dsy_$pkg" "$dir/src/"
  cp -rL "$repo/packages/$pkg/tests" "$dir/tests"
  cp "$repo/pyproject.toml" "$dir/pyproject.toml"
  cp "$repo/scripts/mutation_hypothesis.py" "$dir/src/"
  # A test that fails before any mutation, such as one that shells out to the repository's own tooling, kills every mutant.
  deselect=""
  while read -r id; do
    deselect="$deselect
    --deselect=$id"
  done < <(mkdir "$dir/baseline" && cp -r "$dir/src" "$dir/tests" "$dir/pyproject.toml" "$dir/baseline/" && cd "$dir/baseline" && env PYTHONPATH=src "${uv_run[@]}" python -m pytest tests -p mutation_hypothesis -m "not integration and not slow and not e2e" \
    -q --tb=no -rfE -p no:cacheprovider | sed -n 's/^\(FAILED\|ERROR\) \(tests[^ ]*\)\( - .*\)\{0,1\}$/\2/p')
  printf '%s\n' "$deselect" | sed -n 's/^ *--deselect=/baseline failure, deselected: /p' >&2
  cat >"$dir/setup.cfg" <<CFG
[mutmut]
source_paths=src/dsy_$pkg/$mod.py
also_copy=
    src/dsy_$pkg/
    src/mutation_hypothesis.py
    tests/
    pyproject.toml
pytest_add_cli_args_test_selection=tests/
pytest_add_cli_args=-p
    mutation_hypothesis
    -m
    not integration and not slow and not e2e$deselect
CFG
  (
    cd "$dir"
    env PYTHONPATH=src "${uv_run[@]}" mutmut run >&2 || true
    if ! env PYTHONPATH=src "${uv_run[@]}" mutmut export-cicd-stats >&2 || [ ! -f mutants/mutmut-stats.json ]; then
      echo "| \`dsy_$pkg/$mod\` | no result | | | | |"
      exit 0
    fi
    python3 -I - "dsy_$pkg/$mod" <<'PY'
import json, sys
s = json.load(open("mutants/mutmut-cicd-stats.json"))
score = 100 * s["killed"] / s["total"] if s["total"] else 0
print(f"| `{sys.argv[1]}` | {s['killed']} | {s['survived']} | {s['timeout']} | {s['total']} | {score:.1f}% |")
PY
    python3 -I - <<'PY' >"survivors.txt"
import json, glob
for meta in glob.glob("mutants/src/**/*.meta", recursive=True):
    for name, code in json.load(open(meta))["exit_code_by_key"].items():
        if code in (0, 36):
            print(name)
PY
    env PYTHONPATH=src "${uv_run[@]}" python3 -I "$repo/scripts/mutation_kills.py" mutants "dsy_$pkg/$mod" "$out/$pkg-$mod.json" -- \
      "${uv_run[@]}" python -m pytest >&2
    cp survivors.txt "$out/$pkg-$mod.survivors.txt"
    {
      while read -r m; do
        echo "#### $m"
        echo '```diff'
        env PYTHONPATH=src "${uv_run[@]}" mutmut show "$m"
        echo '```'
      done <survivors.txt
    } >"$out/$pkg-$mod.survivors.md"
  )
done
