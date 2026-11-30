"""The report over a ledger alone: counts, and the distributions of call durations, rates, lag and
job latency. It reads the ledger file and nothing else."""

import math
from collections import Counter
from collections.abc import Iterable, Sequence

from .models import Distribution, Header, Summary

QUANTILES = (("p50", 0.50), ("p90", 0.90), ("p99", 0.99))


def distribution(values: Sequence[float]) -> Distribution:
    """The count, nearest-rank p50, p90 and p99, and the max. An empty sample has only a count."""
    if not values:
        return Distribution(count=0)
    ranked = sorted(values)
    pick = {name: ranked[math.ceil(q * len(ranked)) - 1] for name, q in QUANTILES}
    return Distribution(count=len(ranked), max=ranked[-1], **pick)


def summarize(run_id: str, lines: Iterable) -> Summary:
    requests, ends, outcomes, answered, reasons = {}, {}, Counter(), Counter(), Counter()
    run = None
    lag, latency = [], {}
    for line in lines:
        match line.kind:
            case "run":
                run = run or line
            case "request":
                requests[line.call_id] = line
                lag.append((line.sent_at - line.planned_at) / 1e6)
            case "call":
                ends[line.call_id] = line
            case "entry":
                outcomes[line.outcome] += 1
                answered[line.call_id] += 1
                if line.reason:
                    reasons[line.reason] += 1
            case "observation":
                if line.name == "job" and line.created_at and line.terminal_at:
                    latency[line.job_id] = (line.terminal_at - line.created_at).total_seconds()
    seconds = {
        call_id: (ends[call_id].ts - request.ts).total_seconds()
        for call_id, request in requests.items()
        if call_id in ends
    }
    rates = [answered[c] / s for c, s in seconds.items() if s > 0 and answered[c]]
    return Summary(
        run_id=run_id,
        header=run
        and Header(
            scenario=run.scenario,
            scenario_sha256=run.scenario_sha256,
            seed=run.seed,
            git_sha=run.git_sha,
            api_contract=run.api_contract,
            endpoint=run.endpoint,
            started=run.started,
        ),
        calls=len(requests),
        entries=outcomes.total(),
        accepted=outcomes["accepted"],
        duplicate=outcomes["duplicate"],
        rejected=outcomes["rejected"],
        rejected_by_reason=dict(sorted(reasons.items())),
        submit_duration_s=distribution(list(seconds.values())),
        entries_per_s=distribution(rates),
        lag_s=distribution(lag),
        job_latency_s=distribution(list(latency.values())) if latency else None,
    )


def table(summary: Summary) -> str:
    rows = [("run", summary.run_id)]
    if header := summary.header:
        rows += [
            ("scenario", f"{header.scenario} ({header.scenario_sha256[:12]})"),
            ("seed", str(header.seed)),
            ("git sha", header.git_sha or "-"),
            ("endpoint", header.endpoint),
            ("started", header.started.isoformat()),
        ]
    rows += [
        ("calls", str(summary.calls)),
        ("entries", str(summary.entries)),
        ("accepted", str(summary.accepted)),
        ("duplicate", str(summary.duplicate)),
        ("rejected", str(summary.rejected)),
        *((f"  {reason}", str(n)) for reason, n in summary.rejected_by_reason.items()),
    ]
    out = [f"{name:<12}{value}" for name, value in rows]
    for title, dist in (
        ("submit duration (s)", summary.submit_duration_s),
        ("entries per second", summary.entries_per_s),
        ("send lag (s)", summary.lag_s),
        ("job latency (s)", summary.job_latency_s),
    ):
        if dist is None:
            continue
        figures = "  ".join(
            f"{name} {getattr(dist, name):.6g}" for name in ("p50", "p90", "p99", "max")
            if getattr(dist, name) is not None
        )  # fmt: skip
        out.append(f"{title:<20}n={dist.count}  {figures}".rstrip())
    return "\n".join(out)
