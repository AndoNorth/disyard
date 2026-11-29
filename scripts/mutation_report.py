"""Merge the results of scripts/mutation.sh into tests that kill no mutant no other test kills.

usage: mutation_report.py <results dir>...
A test is a candidate when it reaches a mutated module and every mutant it kills is also killed
by another test. Parametrised cases count as one test, so a candidate is a whole test function.
"""

import collections
import glob
import json
import os
import sys


def base(test_id: str) -> str:
    return test_id.split("[", 1)[0]


def main() -> None:
    by_package: dict[str, list[dict]] = collections.defaultdict(list)
    for directory in sys.argv[1:]:
        for path in sorted(glob.glob(os.path.join(directory, "**", "*.json"), recursive=True)):
            by_package[os.path.basename(path).split("-", 1)[0]].append(json.load(open(path)))

    for package, results in sorted(by_package.items()):
        killers: dict[str, set[str]] = {}
        reached: set[str] = set()
        unattributed = 0
        for result in results:
            reached |= {base(t) for t in result["reached"]}
            for mutant, tests in result["kills"].items():
                if not tests:
                    unattributed += 1
                killers[f"{result['module']}:{mutant}"] = {base(t) for t in tests}
        kills_of: dict[str, set[str]] = collections.defaultdict(set)
        for mutant, tests in killers.items():
            for test in tests:
                kills_of[test].add(mutant)
        print(f"\n### Tests of `dsy_{package}` that kill no mutant no other test kills\n")
        print(
            f"{len(reached)} test functions reach the mutated modules; "
            f"{unattributed} killed mutants have no recorded killer.\n"
        )
        rows = collections.defaultdict(list)
        for test in sorted(reached):
            own = kills_of.get(test, set())
            unique = [m for m in own if len(killers[m]) == 1]
            if unique:
                continue
            others = {len(killers[m]) - 1 for m in own}
            kind = "kills nothing"
            if own:
                kind = f"every kill shared (at least {min(others)} other test)"
            rows[test.split("::", 1)[0]].append((test.split("::", 1)[1], kind, len(own)))
        if not rows:
            print("None.")
            continue
        print("| Test file | Test | Mutants killed | Reading |")
        print("| --- | --- | ---: | --- |")
        for file, tests in sorted(rows.items()):
            for name, kind, n in tests:
                print(f"| `{file}` | `{name}` | {n} | {kind} |")


if __name__ == "__main__":
    main()
