"""The scenario ids of `just checkpoint-e2e` and the pytest test each one runs."""

TESTS = "packages/acceptance/tests/checkpoint"

# One id per scenario, in the order a full run takes them. An id is the name of its test without
# `test_`, so `-k worker_kill` is that scenario alone and not every id that starts with it.
SCENARIOS = {
    "worker_kill": f"{TESTS}/test_worker_kill.py::test_worker_kill",
    "worker_kill_graceful": f"{TESTS}/test_worker_kill.py::test_worker_kill_graceful",
    "fail_at_97": f"{TESTS}/test_patch_resume.py::test_fail_at_97",
    "corrupt_head": f"{TESTS}/test_corrupt_head.py::test_corrupt_head",
    "format_refused": f"{TESTS}/test_format_refused.py::test_format_refused",
    "compressed_30d": f"{TESTS}/test_compressed.py::test_compressed_30d",
}


class Unknown(ValueError):
    pass


def select(ids: list[str]) -> list[str]:
    """The test ids of the chosen scenarios, every scenario when none is chosen. An unknown id
    raises Unknown naming the ones there are."""
    for name in ids:
        if name not in SCENARIOS:
            raise Unknown(f"unknown scenario '{name}', one of: {', '.join(SCENARIOS)}")
    chosen = ids or list(SCENARIOS)
    return [SCENARIOS[name] for name in dict.fromkeys(chosen)]
