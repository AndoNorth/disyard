# Mutation pilot

Question: which tests of four pure decision modules hold weight, and which mutants does nothing catch.

## Run

- Run: https://github.com/AndoNorth/disyard/actions/runs/46240638491 (workflow_dispatch of `weekly`, job `mutation`)
- The job took 7 minutes 25 seconds, against a 60 minute budget, so the pilot kept all four modules.
- Tool: mutmut 3 through `uv run --with mutmut`, so mutmut is in no lockfile and in no dependency of `check`.
  The job also loads pytest-cov through `--with`.
- Each module runs from a staging directory with a plain `src/` layout, against its own unit test file, in a non-editable environment.
  An editable install would load the original package and never the mutated copy, and a `packages/<pkg>/src` path makes mutmut name mutants after a module that cannot be imported.
- Tests per module are the unit-tier file of the module: `test_failures.py`, `test_budgets.py`, `test_control_table.py`, `test_policy.py`.
  The other tests of each package are not run, because several read repository paths that the staging directory does not have.

## Scores

| Module | Killed | Survived | Timeout | Total | Score |
| --- | ---: | ---: | ---: | ---: | ---: |
| `dsy_workflow/failures` | 250 | 7 | 0 | 257 | 97.3% |
| `dsy_workflow/budgets` | 31 | 0 | 0 | 31 | 100.0% |
| `dsy_dispatchapi/control_table` | 179 | 10 | 0 | 189 | 94.7% |
| `dsy_admission/policy` | 184 | 8 | 2 | 194 | 94.8% |

Score is killed over total.
The admission result moved between runs of the same code (182 killed locally, 184 in the run above), so a difference of two mutants is noise.

## Coverage

`pytest --cov` over the unit tier of the three packages passed 685 tests, with 61% line coverage in total (7442 statements).
The four pilot modules are at 100%, so line coverage cannot tell them apart from the mutation scores: the survivors below sit on lines that run.

| Module | Statements | Missed | Cover |
| --- | ---: | ---: | ---: |
| `dsy_admission/policy.py` | 118 | 0 | 100% |
| `dsy_dispatchapi/control_table.py` | 64 | 0 | 100% |
| `dsy_workflow/budgets.py` | 35 | 0 | 100% |
| `dsy_workflow/failures.py` | 85 | 0 | 100% |

## Surviving mutants worth a test

At most five per module, each with the test it needs.
Mutants that cannot change behaviour are listed after the table and need no test.

### `dsy_workflow/failures`

| Mutant | What survives | Test it needs |
| --- | --- | --- |
| `x_decide__mutmut_21` | `streak = ... if (oom) or True`: the OOM streak grows on every failure | `decide` of a `schedule_to_start_timeout` with `oom_streak=1` keeps the streak at 1 |
| `x_decide__mutmut_104` | `checkpoints=None` where `()` is meant, when `previous-checkpoint` has none left | the `end` decision of a lost checkpoint with one checkpoint left has `budgets.checkpoints == ()` |
| `x_decide__mutmut_227` | `made("end", None)` when the infra budget is spent | the `end` decision of an exhausted infra budget carries the unchanged `budgets` |
| `x_decide__mutmut_137` | text of the schedule-to-start `ValueError` | `pytest.raises(ValueError, match="needs the timeout that expired")`, low value |

Mutants 182, 183 and 184 change `budget = "none"` to another value that falls through to the same final `end`, so they are equivalent.

### `dsy_workflow/budgets`

No survivor.

### `dsy_dispatchapi/control_table`

| Mutant | What survives | Test it needs |
| --- | --- | --- |
| `x_decide__mutmut_1`, `_2` | the default `patch="none"` becomes `"XXnoneXX"` or `"NONE"` | `decide(..., action="pause")` without a `patch` argument returns a decision and does not raise |
| `x_decide__mutmut_10` | the message of "only a resume carries a patch" is `None` | `pytest.raises(ValueError, match="only a resume carries a patch")` |
| `x_decide__mutmut_14` | the message of "a job at <status> has a workflow" is `None` | `pytest.raises(ValueError, match="has no workflow")` for a status that has none |
| `x_decide__mutmut_15` to `_20` | the `'a'` or `'no'` word of that message is wrong | one parametrised case per status family asserting the full message |

The two default mutants are the ones that guard behaviour.
The message mutants are cheap to kill with one `match=` each and guard what an operator reads.

### `dsy_admission/policy`

| Mutant | What survives | Test it needs |
| --- | --- | --- |
| `Counts.fits_mutmut_8`, `_10`, `_11` | the default quota of a tenant missing from `quotas` becomes `None`, absent or 1 | `fits` of a tenant without a quota with nothing live is `False` |
| `Counts.fits_mutmut_16`, `_18`, `_19` | the default cap of a job class missing from `job_class` becomes `None`, absent or 1 | `fits` of an unknown job class with nothing live is `False` |
| `plan_mutmut_33` | a resume is tested against the open cap, `opens=None`, and `opens=False` is meant | `plan` with the open cap full still grants a resume |
| `plan_mutmut_89` | a granted resume takes an open slot | `plan` grants a resume and then a new job when exactly one open slot is left |
| `plan_mutmut_62` (timeout) | `queue or fits(...)` where `and` is meant, which reads `queue.blocked_on` of `None` | `plan` over a tenant with no queue and a free class grants nothing and returns |

Mutants 8, 10 and 11 differ only in the default value of one `get`, so one test with an unknown tenant kills all three.
The same holds for 16, 18 and 19 with an unknown job class.

## Reading

- The suites of these modules hold weight: 94% or more of every mutant is caught, with 100% line coverage.
- Every survivor is one of three things: an error message nobody asserts, a default for a key that no test leaves out, or an `opens` flag of the resume path.
  The last one is the only survivor that could change who is admitted, so it is the first test to write.
- Line coverage did not predict the gap, so a weekly mutation run is the better report for this kind of module.
- No test was edited or deleted for this result.

## After the tests of 2026-11-29

Run: https://github.com/AndoNorth/disyard/actions/runs/46244684169 (workflow_dispatch of `weekly` from the branch that adds the tests, job `mutation`).
Only tests were added, none edited or deleted.

| Module | Killed | Survived | Timeout | Total | Score | Survivors before |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `dsy_workflow/failures` | 254 | 3 | 0 | 257 | 98.8% | 7 |
| `dsy_workflow/budgets` | 31 | 0 | 0 | 31 | 100.0% | 0 |
| `dsy_dispatchapi/control_table` | 189 | 0 | 0 | 189 | 100.0% | 10 |
| `dsy_admission/policy` | 191 | 2 | 1 | 194 | 98.5% | 10 (8 survived, 2 timeout) |

Survivors went from 25 to 6, and what is left needs no test:

- `failures` 182, 183 and 184 are the equivalent mutants named above.
- `policy` `plan_mutmut_33` and `plan_mutmut_89` are equivalent too, which corrects the table above: they change `opens=False` to `opens=None`, and `fits` and `take` read `opens` only as truthy, so `None` behaves as `False`.
  The tests that grant a resume at a full open cap, and a resume before a new job with one open slot left, kill `opens=True`, the change that would alter who is admitted.
- `policy` `plan_mutmut_62` still times out: `queue or fits(...)` grants a queue that does not fit, forever, so the first test that reaches it hangs before any assertion runs.
  The test of a tenant without a queue kills it by assertion when run alone.

## Wider run of 2026-11-29

Run: https://github.com/AndoNorth/disyard/actions/runs/46254887605 (workflow_dispatch of `weekly` from the branch that adds the job, jobs `mutation-wide`).
The job is a matrix with one leg per package, each leg under its own 60 minute budget.
The slowest leg, `plan`, took 37 minutes; the others took 4 to 24 minutes.
Every score above is the same as in a local run of the same code.

Modules were picked from the branching count of each source file and from the coverage table: pure decision, parsing and validation code with unit tests, and none of the glue and IO code.
Modules at low coverage are mostly IO (`storecheck`, `broker/dlq`, `artifactreaper`), so they were left out.
`events/profile` is left out too: its tests run `check.sh` in a subprocess that does not see the mutated copy, so every mutant would die for the wrong reason.

Each module runs against the whole unit tier of its package, not one test file, so a test of another file can kill a mutant.
A test that already fails before any mutation is deselected, and the leg prints it.
That covers `plan/test_manifest.py::test_manifest_reference_passes_the_artifact_loader` and the kernel import-purity tests.
`scripts/mutation.sh` runs a leg and `scripts/mutation_kills.py` reruns each killed mutant against the tests that reach it without stopping at the first failure, which mutmut does not do.
`scripts/mutation_report.py` merges the legs into the list of tests that kill no mutant no other test kills.

| Module | Killed | Survived | Timeout | Total | Score |
| --- | ---: | ---: | ---: | ---: | ---: |
| `dsy_plan/binding` | 264 | 49 | 0 | 313 | 84.3% |
| `dsy_plan/evolution` | 205 | 19 | 0 | 224 | 91.5% |
| `dsy_plan/compiler` | 136 | 7 | 0 | 143 | 95.1% |
| `dsy_plan/stats` | 110 | 19 | 0 | 129 | 85.3% |
| `dsy_jobcheck/graph` | 140 | 6 | 3 | 149 | 94.0% |
| `dsy_jobcheck/references` | 215 | 52 | 0 | 267 | 80.5% |
| `dsy_jobcheck/resolver` | 124 | 32 | 0 | 156 | 79.5% |
| `dsy_jobcheck/limits` | 88 | 28 | 0 | 116 | 75.9% |
| `dsy_compat/evolution` | 174 | 38 | 0 | 212 | 82.1% |
| `dsy_compat/window` | 19 | 1 | 0 | 20 | 95.0% |
| `dsy_kernel/format` | 263 | 41 | 0 | 304 | 86.5% |
| `dsy_kernel/summary` | 288 | 58 | 0 | 346 | 83.2% |
| `dsy_kernel/digest` | 89 | 2 | 0 | 91 | 97.8% |
| `dsy_kernel/rows` | 238 | 9 | 0 | 247 | 96.4% |
| `dsy_kernel/reader` | 177 | 21 | 0 | 198 | 89.4% |
| `dsy_jobpatch/check` | 214 | 52 | 0 | 266 | 80.5% |
| `dsy_placement/snapshot` | 185 | 26 | 0 | 211 | 87.7% |
| `dsy_artifactclient/aggregate` | 180 | 32 | 0 | 262 | 68.7% |

`artifactclient/aggregate` has 50 mutants that no unit test reaches, so its score is partly missing coverage and not weak assertions.

## Reading of the wider run

- These suites are weaker than the pilot ones: 68.7% to 97.8%, against 94% or more in the pilot.
  The weakest are `artifactclient/aggregate`, `jobcheck/limits`, `jobcheck/resolver`, `jobcheck/references` and `jobpatch/check`, and the survivors of the weakest ones are the first tests worth writing.
- [mutation-wide-candidates.md](mutation-wide-candidates.md) lists 155 test functions in 7 packages that kill nothing that another test does not also kill.
- Almost all of them are redundancy and not dead weight.
  Most share their kills with ten or more other tests, because a mutant that breaks an import or a core function fails a whole file.
  Their kills are a poor measure of what they guard.
- Three tests kill no mutant at all: `test_bad_body_is_400`, `test_service_placer_contract_end_to_end` and `test_unknown_route_is_404` in `placement/tests/service/test_service.py`.
  They reach `snapshot` only through the service, and they test the HTTP behaviour of `service.py`, which was not mutated, so the run gives no evidence against them.
- Reading the candidates that sit in files named after a mutated module, none is a duplicate of another test: each pins a separate case, such as a window constant or a published FNV value.
  So no test is proposed for deletion, and this PR deletes none.
- The next useful step is to mutate the modules these tests actually guard, such as `plan/canonical` and `placement/service`, before any of them is judged.

## After the tests of issue 863

Run locally with `scripts/mutation.sh`, mutmut 3.9.0, the same module list, unit tier and test selection as the wider run above.
The baseline of every module was run again first and gave the score of the wider run to the mutant, so the two columns compare.
Only tests were added, none edited or deleted, and no production code changed.

| Module | Before | After | Survivors after |
| --- | ---: | ---: | ---: |
| `dsy_artifactclient/aggregate` | 180 of 262, 68.7% | 254 of 262, 96.9% | 8 |
| `dsy_jobcheck/limits` | 88 of 116, 75.9% | 116 of 116, 100.0% | 0 |
| `dsy_jobcheck/resolver` | 124 of 156, 79.5% | 156 of 156, 100.0% | 0 |
| `dsy_jobcheck/references` | 215 of 267, 80.5% | 263 of 267, 98.5% | 4 |
| `dsy_jobpatch/check` | 214 of 266, 80.5% | 258 of 266, 97.0% | 8 |
| `dsy_compat/evolution` | 174 of 212, 82.1% | 212 of 212, 100.0% | 0 |
| `dsy_kernel/summary` | 288 of 346, 83.2% | 343 of 346, 99.1% | 3 |
| `dsy_plan/binding` | 264 of 313, 84.3% | 304 of 313, 97.1% | 9 |
| `dsy_plan/stats` | 110 of 129, 85.3% | 129 of 129, 100.0% | 0 |

The total of each module is the same before and after, so the rise comes from killed mutants and not from dropped ones.

What the gaps were:

- `aggregate`: `put_index` and `open_results` ran only in the integration tier, so no unit test reached 50 of their mutants.
  Unit tests with a fake client now check the upload, the one-file-at-a-time rule, the lost-result error and the cleanup when the consumer stops.
- Everywhere else the survivors were the path and the message of an issue.
  The tests of those modules asserted the code of an issue, so a wrong pointer or an empty message passed.
  The new tests assert code, path and message together.
- `jobcheck/references`, `jobpatch/check` and `compat/evolution` also had a loop that stops at the first fault instead of going on, and bounds that no test pushed one past their value.

### Accepted survivors

Each one is equivalent: no input can tell it from the original, so no test is written.

| Module | Mutants | Why they are equivalent |
| --- | --- | --- |
| `artifactclient/aggregate` | `_line` 2, 5, 8, 9 | the index models hold only strings and integers, which `model_dump` gives alike in `json` and Python mode |
| `artifactclient/aggregate` | `build_index` 9, `read_index` 43 | `previous = ""` instead of `None`: a task id is never empty, so `task <= ""` is never true |
| `artifactclient/aggregate` | `open_results` 25, 26 | `missing_ok` in the final cleanup: `contextlib.suppress(OSError)` already swallows the `FileNotFoundError` |
| `jobcheck/references` | `_inputs` 60, 74, 76, 97 | the registry has at most one accepted kind and a minimum of one, so the join separator and `accepted += 1` against `= 1` or `+= 2` read the same |
| `jobpatch/check` | `_dump` 1, 3 to 7 | the plan models hold only strings, numbers, lists and mappings, and both plans go through the same dump |
| `jobpatch/check` | `_task_issues` 51, 55 | the key to skip is `""` against `None` or `"XXXX"`, and no params key has that name |
| `kernel/summary` | `_close` 12, 13 | `REL_TOL` is 1e-9 and `abs_tol` 0, the defaults of `math.isclose` |
| `kernel/summary` | `main` 17 | `open(path)` reads text, and `json.load` takes text as well as bytes |
| `plan/binding` | `_bound` 10, 12 to 16 | the same dump argument as above, on a plan that holds no other types |
| `plan/binding` | `_bound` 22, 23 | a compile task has no `args` and no seed placeholder, so treating it as another type changes nothing |
| `plan/binding` | `_bound` 27 | `args` is a model field with a default, so `"args" in params` is always true |

### Not done

Nothing else of the issue is open: all nine modules are covered.
The weekly job was not run from this branch, so the CI score of these modules stays that of the wider run until the next weekly run.
The weekly jobs now call `uv run --with mutmut==3.9.0`, so a new mutmut release cannot change a score between two runs.
