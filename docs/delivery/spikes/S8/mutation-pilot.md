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
