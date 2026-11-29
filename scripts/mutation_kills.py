"""Record which tests kill each killed mutant of one mutmut run.

mutmut stops at the first failing test, so its result says a mutant died but not which tests would
have killed it. This reruns every killed mutant against the tests that reach its function, without
stopping, and writes the failing tests per mutant as JSON.

usage: mutation_kills.py <mutants dir> <module path under src> <out.json> -- <pytest command prefix>
"""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

KILLED = {1, 3}


def mangled(name: str) -> str:
    return name.rsplit("__mutmut_", 1)[0]


def failing(output: str, known: set[str]) -> list[str]:
    hit = []
    for line in output.splitlines():
        if not line.startswith(("FAILED ", "ERROR ")):
            continue
        rest = line.split(" ", 1)[1]
        match = [t for t in known if rest == t or rest.startswith(t + " - ")]
        if match:
            hit.append(max(match, key=len))
    return hit


def main() -> None:
    mutants, module, out, *cmd = sys.argv[1:]
    cmd = cmd[1:]
    stats = json.load(open(f"{mutants}/mutmut-stats.json"))
    by_function = stats["tests_by_mangled_function_name"]
    exits = json.load(open(f"{mutants}/src/{module}.py.meta"))["exit_code_by_key"]
    env = {**os.environ, "PYTHONPATH": "src"}

    def run(name: str) -> tuple[str, list[str]]:
        tests = sorted(by_function.get(mangled(name), []))
        try:
            proc = subprocess.run(
                [
                    *cmd,
                    "-q",
                    "--tb=no",
                    "-rfE",
                    "-p",
                    "no:cacheprovider",
                    "-p",
                    "mutation_hypothesis",
                    "-p",
                    "no:randomly",
                    "-p",
                    "no:random-order",
                    *tests,
                ],
                cwd=mutants,
                env={**env, "MUTANT_UNDER_TEST": name},
                capture_output=True,
                text=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            return name, []
        return name, failing(proc.stdout, set(tests))

    killed = sorted(n for n, code in exits.items() if code in KILLED)
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
        kills = dict(pool.map(run, killed))
    reached = sorted({t for name in exits for t in by_function.get(mangled(name), [])})
    json.dump(
        {
            "module": module,
            "exits": exits,
            "kills": kills,
            "reached": reached,
            "tests": sorted({t for ts in by_function.values() for t in ts}),
        },
        open(out, "w"),
        indent=1,
    )


if __name__ == "__main__":
    main()
