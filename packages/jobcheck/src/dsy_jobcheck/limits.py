"""The limits pass: counts, per task ceilings and the numbers that come from the compiled plan.

The plan size, the critical path bound and the history estimate are read from the plan library,
so submit, placement and the workflow share one number for each.
"""

from dsy_jobdoc import Document, Issue
from dsy_jobdoc.issues import pointer
from dsy_jobdoc.models import DEFAULT_SEGMENT_S
from dsy_plan import canonical_bytes, compile_plan, stats

__all__ = ["check_limits"]


def check_limits(document: Document, profile, with_plan: bool = True) -> tuple[Issue, ...]:
    """The limits of a document, and with `with_plan` those that need its compiled plan.

    The plan limits are skipped by a caller that already knows the graph or a reference is broken,
    since the plan of such a document says nothing a fix would not change.
    """
    issues = []
    if len(document.tasks) > profile.max_tasks:
        issues.append(
            Issue(
                "too-many-tasks",
                "/tasks",
                f"{len(document.tasks)} tasks, at most {profile.max_tasks} are allowed",
            )
        )
    if document.max_parallel is not None and document.max_parallel > profile.max_parallel:
        issues.append(
            Issue(
                "max-parallel-exceeded",
                "/max_parallel",
                f"{document.max_parallel}, at most {profile.max_parallel} is allowed",
            )
        )
    for task_id, task in document.tasks.items():
        if task.type == "compile":
            continue
        checkpointed = task.type == "simulate" and task.checkpoint
        if checkpointed:
            # A checkpointed task runs in segments, so the attempt cap applies to a segment and its
            # whole run is bounded by the job duration.
            segment = task.segment_s or DEFAULT_SEGMENT_S
            whole = profile.max_job_duration_days * 86400
            if segment > profile.max_run_timeout_s:
                issues.append(
                    Issue(
                        "run-timeout-too-long",
                        pointer(["tasks", task_id, "segment_s"]),
                        f"{segment} s, at most {profile.max_run_timeout_s} s per segment",
                    )
                )
            if task.run_timeout_s > whole:
                issues.append(
                    Issue(
                        "run-timeout-too-long",
                        pointer(["tasks", task_id, "run_timeout_s"]),
                        f"{task.run_timeout_s} s, at most {whole} s for a checkpointed task",
                    )
                )
        elif task.run_timeout_s > profile.max_run_timeout_s:
            issues.append(
                Issue(
                    "run-timeout-too-long",
                    pointer(["tasks", task_id, "run_timeout_s"]),
                    f"{task.run_timeout_s} s, at most {profile.max_run_timeout_s} s per attempt",
                )
            )
        if task.retries > profile.max_retries:
            issues.append(
                Issue(
                    "retries-too-many",
                    pointer(["tasks", task_id, "retries"]),
                    f"{task.retries} retries, at most {profile.max_retries} are allowed",
                )
            )
    return tuple(issues) + (_plan_limits(document, profile) if with_plan else ())


def _plan_limits(document: Document, profile) -> tuple[Issue, ...]:
    try:
        plan = compile_plan(document, profile)
    except ValueError:
        # A graph fault is the graph pass's finding, and there is no plan to measure.
        return ()
    issues = []
    size = len(canonical_bytes(plan))
    if size > profile.max_plan_bytes:
        issues.append(
            Issue(
                "plan-too-large",
                "",
                f"the plan is {size} canonical bytes, at most {profile.max_plan_bytes} are allowed",
            )
        )
    measured = stats(plan, profile)
    if measured.critical_path_timeout_bound_s > profile.critical_path_limit_s:
        issues.append(
            Issue(
                "critical-path-too-long",
                "",
                f"the longest path bound is {measured.critical_path_timeout_bound_s} s, "
                f"at most {profile.critical_path_limit_s} s",
            )
        )
    if measured.estimated_history_events > profile.max_history_events:
        issues.append(
            Issue(
                "history-budget-exceeded",
                "",
                f"about {measured.estimated_history_events} history events, "
                f"at most {profile.max_history_events} are allowed",
            )
        )
    return tuple(issues)
