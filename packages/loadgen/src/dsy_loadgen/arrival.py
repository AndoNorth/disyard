"""The arrival processes of a scenario: when each call goes out and how many entries it carries.

`burst`, `steady` and `ramp` are open-loop, so their schedule is a pure function of the scenario
and its seed, planned in full before anything is sent. Offsets are integer microseconds, and the
exponential gaps come from a hash-seeded integer stream and decimal arithmetic, which is exactly
rounded on every platform, so the same scenario gives the same schedule and the same hash on every
host. `hold-depth` is closed-loop: its call sizes follow the live depth, so what a plan can pin is
its policy, and `HoldDepthController` decides each call from a depth read.
"""

import hashlib
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from fractions import Fraction

from dsy_dispatchapi.models import Depth

from .http import HttpError
from .models import ENTRIES_MAX, HoldDepth, Scenario

MICROS = 1_000_000
DECIMAL_DIGITS = 40
HEADROOM_PERCENT = 20


@dataclass(frozen=True)
class PlannedCall:
    """One call of a run. Its entries are indexed from 0, and the job number of index 0 is
    `job_base`."""

    call_index: int
    tenant: str
    group: str
    offset_us: int
    entries: int
    job_base: int
    variant: int
    point: str | None = None

    def line(self) -> str:
        return (
            f"{self.call_index} {self.tenant} {self.offset_us} {self.entries} "
            f"{self.job_base} {self.variant}"
        )


@dataclass(frozen=True)
class HoldPolicy:
    k: int
    headroom: int
    poll_s: float
    max_call: int

    def lines(self) -> list[str]:
        return [
            f"k {self.k}",
            f"headroom {self.headroom}",
            f"poll_s {self.poll_s!r}",
            f"max_call {self.max_call}",
        ]


def apportion(total: int, weights: Sequence[float]) -> list[int]:
    """`total` split in proportion to `weights` by largest remainder, ties to the earlier."""
    shares = [Fraction(w) for w in weights]
    exact = [total * s / sum(shares) for s in shares]
    counts = [int(x) for x in exact]
    by_remainder = sorted(range(len(exact)), key=lambda i: (-(exact[i] - counts[i]), i))
    for i in by_remainder[: total - sum(counts)]:
        counts[i] += 1
    return counts


def _stream(seed: int, label: str, k: int) -> int:
    digest = hashlib.sha256(f"{seed}:{label}:{k}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def _exponential(seed: int, label: str, k: int) -> Decimal:
    """A unit-rate exponential variate from the integer stream, -ln(U) with U in (0, 1]."""
    return -((Decimal(_stream(seed, label, k)) + 1) / Decimal(2**64)).ln()


def _poisson(seed: int, count: int, rate: float) -> list[int]:
    with localcontext() as context:
        context.prec = DECIMAL_DIGITS
        per_second = Decimal(repr(rate))
        at, offsets = 0, []
        for k in range(count):
            at += int(_exponential(seed, "steady", k) * MICROS / per_second)
            offsets.append(at)
        return offsets


def _fixed(count: int, rate: float) -> list[int]:
    with localcontext() as context:
        context.prec = DECIMAL_DIGITS
        per_second = Decimal(repr(rate))
        return [int(Decimal(k) * MICROS / per_second) for k in range(count)]


def _ramp(seed: int, count: int, start: float, end: float, duration_s: float) -> list[int]:
    """A Poisson process whose rate runs linearly from `start` to `end` over `duration_s` and then
    holds `end`: unit-rate arrivals mapped through the inverse of the cumulative rate."""
    with localcontext() as context:
        context.prec = DECIMAL_DIGITS
        r0, r1, span = Decimal(repr(start)), Decimal(repr(end)), Decimal(repr(duration_s))
        slope = (r1 - r0) / span
        ramped = span * (r0 + r1) / 2
        unit, offsets = Decimal(0), []
        for k in range(count):
            unit += _exponential(seed, "ramp", k)
            if unit <= ramped:
                seconds = (
                    (-r0 + (r0 * r0 + 2 * slope * unit).sqrt()) / slope if slope else unit / r0
                )
            else:
                seconds = span + (unit - ramped) / r1
            offsets.append(int(seconds * MICROS))
        return offsets


def _split(total: int, parts: int) -> list[int]:
    sizes = [total // parts + (i < total % parts) for i in range(parts)]
    return [s for s in sizes if s]


def _chunks(size: int) -> list[int]:
    return [min(ENTRIES_MAX, size - done) for done in range(0, size, ENTRIES_MAX)]


def _bases(counts: Sequence[int]) -> list[int]:
    bases, total = [], 0
    for n in counts:
        bases.append(total)
        total += n
    return bases


def _variants(scenario: Scenario) -> dict[str, int]:
    variants = {s.name: s.bundle.variants for s in scenario.shapes}
    return {t.name: variants[t.shape] for t in scenario.tenants}


def plan(scenario: Scenario) -> list[PlannedCall]:
    """The calls of a `burst`, `steady` or `ramp` scenario in order, each with its offset from the
    start of the run. The jobs are split between tenants by weight into contiguous job numbers.

    A burst of N jobs becomes one call per bundle variant, split further into calls of at most
    `ENTRIES_MAX` entries, all at offset 0. A steady or ramp schedule is calls of
    `entries_per_call` entries with the last call of a tenant taking the rest, the tenants'
    calls interleaved in proportion to their size.
    """
    arrival = scenario.arrival
    if arrival.kind == "hold-depth":
        raise ValueError("a hold-depth scenario has no planned schedule, only a policy")
    tenants = scenario.tenants
    counts = apportion(scenario.jobs, [t.weight for t in tenants])
    bases = _bases(counts)
    variants = _variants(scenario)
    sized: list[tuple[Fraction, int, int, int, int]] = []
    for i, (tenant, n) in enumerate(zip(tenants, counts, strict=True)):
        if arrival.kind == "burst":
            parts = _split(n, variants[tenant.name])
            sizes = [(v, c) for v, part in enumerate(parts) for c in _chunks(part)]
        else:
            full, rest = divmod(n, arrival.entries_per_call)
            sizes = [(j % variants[tenant.name], arrival.entries_per_call) for j in range(full)]
            sizes += [(full % variants[tenant.name], rest)] * bool(rest)
        done = 0
        for j, (variant, size) in enumerate(sizes):
            rank = Fraction(2 * j + 1, 2 * len(sizes))
            sized.append((rank, i, variant, size, bases[i] + done))
            done += size
    if arrival.kind != "burst":
        sized.sort(key=lambda c: (c[0], c[1]))
    offsets = _offsets(scenario, len(sized))
    return [
        PlannedCall(k, tenants[i].name, tenants[i].name, offsets[k], size, base, variant)
        for k, (_, i, variant, size, base) in enumerate(sized)
    ]


def _offsets(scenario: Scenario, count: int) -> list[int]:
    arrival = scenario.arrival
    match arrival.kind:
        case "burst":
            return [0] * count
        case "steady" if arrival.process == "fixed":
            return _fixed(count, arrival.rate_per_s)
        case "steady":
            return _poisson(scenario.seed, count, arrival.rate_per_s)
        case _:
            return _ramp(
                scenario.seed,
                count,
                arrival.from_rate_per_s,
                arrival.to_rate_per_s,
                arrival.duration_s,
            )


def hold_policy(arrival: HoldDepth) -> HoldPolicy:
    headroom = arrival.k * HEADROOM_PERCENT // 100 if arrival.headroom is None else arrival.headroom
    return HoldPolicy(arrival.k, headroom, arrival.poll_s, arrival.max_call)


def schedule(scenario: Scenario) -> tuple[list[str], str]:
    """The printed plan of a scenario and the sha256 it carries, which covers the schedule of an
    open-loop scenario and only the policy of a hold-depth one."""
    arrival = scenario.arrival
    header = f"scenario {scenario.name} {arrival.kind} seed {scenario.seed}"
    if arrival.kind == "hold-depth":
        policy = hold_policy(arrival)
        digest = _sha256(policy.lines())
        counts = apportion(scenario.jobs, [t.weight for t in scenario.tenants])
        jobs = [f"tenant {t.name} jobs {n}" for t, n in zip(scenario.tenants, counts, strict=True)]
        return [header, *policy.lines(), f"sha256 {digest}", *jobs], digest
    calls = plan(scenario)
    body = [header, *(call.line() for call in calls)]
    digest = _sha256(body)
    totals = f"calls {len(calls)} entries {sum(c.entries for c in calls)}"
    return [*body, totals, f"sha256 {digest}"], digest


def _sha256(lines: Iterable[str]) -> str:
    return hashlib.sha256("".join(f"{line}\n" for line in lines).encode()).hexdigest()


# Hold-depth.

Get = Callable[[str], tuple[int, dict]]


def read_depth(http: Get, tenant: str, classes: Iterable[str]) -> int:
    """The entries at `accepted` of a tenant in the priority classes `classes`, summed over their
    job classes. `http` answers a GET of a path on the dispatch listener with the status and the
    JSON body; an empty `depth` object is 0."""
    status, body = http(f"/v1/tenants/{tenant}/depth")
    if status != 200:
        raise HttpError(f"the depth read of {tenant} answered {status}: {body}")
    wanted = set(classes)
    return sum(
        count
        for priority_class, cells in Depth.model_validate(body).depth.items()
        if priority_class in wanted
        for count in cells.values()
    )


class Backlog(Exception):
    """A tenant already holds entries at the start of a hold-depth run."""

    def __init__(self, tenant: str, depth: int):
        super().__init__(f"{tenant} already has {depth} entries at accepted; pass --allow-backlog")
        self.tenant, self.depth = tenant, depth


@dataclass
class _Held:
    name: str
    classes: tuple[str, ...]
    remaining: int
    base: int
    variants: int
    launched: int = 0
    calls: int = 0
    open: dict[int, list[int]] = field(default_factory=dict)

    def pending(self) -> int:
        return sum(size - answered for size, answered in self.open.values())


class HoldDepthController:
    """Keeps each tenant's depth at or above K by submitting calls sized from a depth read.

    A call is sized to bring the tenant's depth to K plus headroom, at most `max_call`, and none is
    launched while the depth plus the entries of the tenant's own calls that are still being
    answered is at or above K. A tenant has at most `calls_in_flight` calls open. K applies to each
    tenant, and the jobs of the scenario are split between tenants by weight.
    """

    def __init__(
        self,
        scenario: Scenario,
        read: Callable[[str, tuple[str, ...]], int],
    ):
        arrival = scenario.arrival
        if arrival.kind != "hold-depth":
            raise ValueError("a controller needs a hold-depth scenario")
        self.policy = hold_policy(arrival)
        self.calls_in_flight = arrival.calls_in_flight
        self._read = read
        counts = apportion(scenario.jobs, [t.weight for t in scenario.tenants])
        variants = _variants(scenario)
        self._tenants = [
            _Held(t.name, (t.priority_class,), n, base, variants[t.name])
            for t, n, base in zip(scenario.tenants, counts, _bases(counts), strict=True)
        ]
        self._lock = threading.Lock()
        self._calls = 0

    def start(self, allow_backlog: bool = False) -> dict[str, int]:
        """The depth of each tenant before anything is sent. Raises Backlog when one is above 0,
        unless `allow_backlog`."""
        depths = {t.name: self._read(t.name, t.classes) for t in self._tenants}
        if not allow_backlog:
            for tenant, depth in depths.items():
                if depth:
                    raise Backlog(tenant, depth)
        return depths

    @property
    def done(self) -> bool:
        with self._lock:
            return all(not t.remaining and not t.open for t in self._tenants)

    def poll(self) -> list[PlannedCall]:
        """One poll: the calls to launch now, each already counted as open."""
        launches = []
        for tenant in self._tenants:
            with self._lock:
                if not tenant.remaining or len(tenant.open) >= self.calls_in_flight:
                    continue
                # Read the open calls first: an entry answered between the two reads is then
                # counted twice, which holds a call back, and never missed, which would send one.
                pending = tenant.pending()
            depth = self._read(tenant.name, tenant.classes) + pending
            if depth >= self.policy.k:
                continue
            with self._lock:
                size = min(
                    self.policy.max_call,
                    self.policy.k + self.policy.headroom - depth,
                    tenant.remaining,
                )
                call = PlannedCall(
                    self._calls,
                    tenant.name,
                    tenant.name,
                    0,
                    size,
                    tenant.base + tenant.launched,
                    tenant.calls % tenant.variants,
                )
                self._calls += 1
                tenant.calls += 1
                tenant.launched += size
                tenant.remaining -= size
                tenant.open[call.call_index] = [size, 0]
            launches.append(call)
        return launches

    def answered(self, call: PlannedCall, entries: int) -> None:
        """The call has had `entries` of its entries answered so far."""
        with self._lock:
            tenant = next(t for t in self._tenants if t.name == call.tenant)
            tenant.open[call.call_index][1] = entries

    def finished(self, call: PlannedCall) -> None:
        with self._lock:
            tenant = next(t for t in self._tenants if t.name == call.tenant)
            tenant.open.pop(call.call_index, None)
