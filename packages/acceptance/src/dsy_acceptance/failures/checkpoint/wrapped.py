"""#18's six scenarios as catalogue ids: each runs its own scenario and writes a record, so
`just failures -k ckpt_` and `just checkpoint-e2e` give the same verdicts."""

from ...checkpoint import compressed, corrupt_head, format_refused, patch_resume, worker_kill
from .harness import record_result


def worker_kill_hard() -> None:
    record_result("ckpt_worker_kill", lambda: worker_kill.run(graceful=False))


def worker_kill_graceful() -> None:
    record_result("ckpt_worker_kill_graceful", lambda: worker_kill.run(graceful=True))


def fail_at_97_patch_resume() -> None:
    record_result("ckpt_fail_at_97_patch_resume", patch_resume.run)


def corrupt_head_fallback() -> None:
    record_result("ckpt_corrupt_head_fallback", corrupt_head.run)


def format_refused_scenario() -> None:
    record_result("ckpt_format_refused", format_refused.run)


def compressed_30d() -> None:
    record_result(
        "ckpt_compressed_30d", compressed.run, real_s=compressed.SIM_SECONDS / compressed.PACE
    )
