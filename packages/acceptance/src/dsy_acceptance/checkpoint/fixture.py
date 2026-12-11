"""The guest that fails at 97 percent: paced_sim with one added check, built from the library's own
source so the patch that removes it is the library as it stands."""

FAIL_AT = 0.97
# The least progress the last checkpoint before the failure must hold for the resume to repeat
# almost nothing of the run.
RESUME_FLOOR = 0.96
# Real seconds between checkpoints of the job that fails: with a 10 simulated second slice a
# checkpoint falls every 100 simulated seconds, so the last one before 97 percent is at 96.7.
FAIL_INTERVAL_S = 10

MODULE = "dsy_workloads/paced_sim.py"
ANCHOR = b"        second = until\n"
FAILURE = (
    f"        if second / total >= {FAIL_AT}:\n"
    f'            raise RuntimeError("injected failure at {round(FAIL_AT * 100)} percent")\n'
).encode()


def fail_at_97(files: dict[str, bytes]) -> None:
    """Edits the bundle's files in place so paced_sim raises once its progress reaches FAIL_AT."""
    source = files[MODULE]
    if source.count(ANCHOR) != 1:
        raise ValueError(f"{MODULE} no longer holds the one line the failure is added after")
    files[MODULE] = source.replace(ANCHOR, ANCHOR + FAILURE)
