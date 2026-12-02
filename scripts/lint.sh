#!/usr/bin/env bash
# Usage: lint.sh | lint.sh --only <step> | lint.sh --expect-fail <file> | lint.sh --self-test | lint.sh --verify-skills
set -euo pipefail
cd "$(dirname "$0")/.."

FIXTURES=scripts/fixtures/lint-bad

run_ruff()        { ruff check "$@" && ruff format --check "$@"; }
run_yamllint()    { yamllint --strict "$@"; }
run_shellcheck()  { shellcheck "$@"; }
run_actionlint()  { actionlint "$@"; }
run_kubeconform() { kubeconform -strict -summary "$@"; }
run_nixfmt()      { nixfmt --check "$@"; }
run_prefix()      { python3 scripts/rename-prefix.py check "$@"; }

# Every candidate file: tracked and untracked-but-not-ignored in a git checkout, found on disk otherwise (an export).
all_files() {
    if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        git ls-files -z --cached --others --exclude-standard
    else
        find . \( -name .git -o -name .venv -o -name node_modules -o -name .verify-evidence -o -name result \) -prune \
            -o -type f -print0 | sed -z 's|^\./||'
    fi
}

# Candidate files matching the glob patterns, minus the bad fixtures.
files() {
    local p g
    while IFS= read -r -d '' p; do
        for g in "$@"; do
            # shellcheck disable=SC2254
            case $p in $g) printf '%s\n' "$p"; break ;; esac
        done
    done < <(all_files) | grep -v "^$FIXTURES/" || true
}

# Linter named by the fixture's basename stem (ruff.py -> ruff).
expect_fail() {
    local file=$1 stem
    stem=$(basename "$file")
    stem=${stem%.*}
    declare -F "run_$stem" >/dev/null || { echo "no linter for fixture: $file" >&2; return 2; }
    if "run_$stem" "$file" >/dev/null 2>&1; then
        echo "FAIL: $stem accepted $file" >&2
        return 1
    fi
    echo "ok: $stem rejects $file"
}

lint_all() {
    local -a f
    local rc=0 linted=0
    step() {
        local name=$1 fn=$2
        shift 2
        [ -z "${LINT_ONLY:-}" ] || [ "$LINT_ONLY" = "$name" ] || return 0
        mapfile -t f < <(files "$@")
        if [ ${#f[@]} -eq 0 ]; then echo "skip $name: no files"; return; fi
        echo "== $name (${#f[@]} files)"
        linted=$((linted + ${#f[@]}))
        "$fn" "${f[@]}" || rc=1
    }
    step ruff        run_ruff        '*.py'
    step yamllint    run_yamllint    '*.yaml' '*.yml'
    step shellcheck  run_shellcheck  '*.sh'
    step actionlint  run_actionlint  '.github/workflows/*.yml' '.github/workflows/*.yaml'
    # deploy/versions.yaml, deploy/presets/, deploy/tilt/, deploy/host/ports.yaml and the module manifests hold pins, presets, host ports, appdb connection slots and module shapes, not Kubernetes manifests.
    mapfile -t f < <(files 'deploy/*.yaml' 'deploy/*.yml' | grep -Ev '^deploy/(versions\.yaml|host/ports\.yaml|presets/|tilt/|obs/prometheus/rules/|appdb/connections\.yaml$|.*/module\.yaml$)' || true)
    if [ -n "${LINT_ONLY:-}" ] && [ "$LINT_ONLY" != kubeconform ]; then :
    elif [ ${#f[@]} -gt 0 ]; then echo "== kubeconform (${#f[@]} files)"; linted=$((linted + ${#f[@]})); run_kubeconform "${f[@]}" || rc=1; else echo "skip kubeconform: no files"; fi
    step nixfmt      run_nixfmt      '*.nix'
    step prefix      run_prefix      '*'
    if [ -z "${LINT_ONLY:-}" ] && [ "$linted" -eq 0 ] && [ -n "$(all_files | tr -d '\0')" ]; then
        echo "error: no files linted in a tree that has files, refusing to report success" >&2
        rc=1
    fi
    return $rc
}

# Each verify-<domain> skill needs a SKILL.md whose frontmatter name matches its directory.
verify_skills() {
    local d name rc=0 n=0
    for d in .claude/skills/verify-*/; do
        [ -d "$d" ] || continue
        n=$((n + 1))
        name=$(basename "$d")
        if ! grep -qx "name: $name" "$d/SKILL.md" 2>/dev/null; then
            echo "error: $d/SKILL.md missing or its name is not $name" >&2
            rc=1
        fi
    done
    echo "verify-lint: $n skills checked"
    return $rc
}

case "${1:-}" in
    --verify-skills) verify_skills ;;
    --expect-fail) [ $# -eq 2 ] || { echo "usage: lint.sh --expect-fail <file>" >&2; exit 2; }; expect_fail "$2" ;;
    --self-test)
        rc=0
        fixtures=("$FIXTURES"/*)
        for f in "${fixtures[@]}"; do expect_fail "$f" || rc=1; done
        [ ${#fixtures[@]} -eq 7 ] || { echo "expected 7 fixtures" >&2; rc=1; }
        exit $rc ;;
    --only) [ $# -eq 2 ] || { echo "usage: lint.sh --only <step>" >&2; exit 2; }; LINT_ONLY=$2 lint_all ;;
    "") lint_all ;;
    *) echo "usage: lint.sh [--only <step> | --expect-fail <file> | --self-test | --verify-skills]" >&2; exit 2 ;;
esac
