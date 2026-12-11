"""Preflight: refuses a run on a host or cluster that cannot give a valid reading.

`evaluate` is pure over a `Probe`, the raw readings, so each refusal is tested from a recorded
input.
`read_probe` takes the readings from the machine. The host header it prints is the `host` and
`cache_state`
of contracts/baseline's report header, and `quiet_check` is its `quiet_check`.
Exit 0 the host passes, 4 refused with the findings named. An unreadable sleep setting is a
required action, not a refusal.
"""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml

from dsy_characterize.model import Host, QuietCheck

ROOT = Path(__file__).resolve().parents[5]

# Growth per 100,000 jobs, both estimates a first measured run replaces: Temporal's Postgres at
# 35 KiB per job
# (spike S3b) and 100,000 results of 1 KiB in 371 MiB of the object store (spike S8, #12).
STATE_MIB_PER_100K_JOBS = 35 * 100_000 / 1024
STORE_MIB_PER_100K_JOBS = 371.0
# Temporal's closed-workflow retention is not in contracts/state/retention.yaml, and is 24 h.
TEMPORAL_RETENTION_S = 24 * 3600
SMOKE_MAX_AGE_S = 24 * 3600
# CPU of other containers, in percent of one core, above which the daemon is not quiet.
OTHER_LOAD_MAX_PCT = 10.0
CLUSTER_CONTAINER = re.compile(r"^dsy-(control-plane|worker\d*|registry)$")

Status = Literal["ok", "warn", "fail", "required_action"]


@dataclass(frozen=True)
class Finding:
    id: str
    status: Status
    detail: str


@dataclass(frozen=True)
class Sleep:
    """state: never (the host stays awake), sleeps, unreadable, or not_wsl."""

    state: Literal["never", "sleeps", "unreadable", "not_wsl"]
    detail: str


@dataclass(frozen=True)
class Probe:
    preset: str
    host: Host
    jobs: int
    run_length_s: float
    export_interval_s: float
    disk_path: str
    disk_free_mib: float
    doctor: list[dict] | None
    sleep: Sleep
    retention_s: dict[str, float]
    readyz: str | None
    open_jobs: int | None
    smoke_green_age_s: float | None
    other_load: dict[str, float]
    cache_live_entries: int | None


@dataclass(frozen=True)
class Result:
    host: Host
    cache_state: Literal["cold", "warm"] | None
    findings: list[Finding] = field(default_factory=list)

    @property
    def failures(self) -> list[Finding]:
        return [f for f in self.findings if f.status == "fail"]

    @property
    def exit_code(self) -> int:
        return 4 if self.failures else 0

    @property
    def quiet_check(self) -> QuietCheck:
        quiet = ("cluster-ready", "no-workload", "smoke-green", "daemon-quiet")
        bad = [f"{f.id}: {f.detail}" for f in self.findings if f.id in quiet and f.status == "fail"]
        return QuietCheck(passed=not bad, findings=bad)


def disk_budget_mib(jobs: int) -> float:
    return (STATE_MIB_PER_100K_JOBS + STORE_MIB_PER_100K_JOBS) * jobs / 100_000


def host_class(host: Host) -> str:
    return f"{host.cores}c-{round(host.ram_mib / 1024)}g{'-wsl' if host.wsl else ''}"


def evaluate(p: Probe) -> Result:
    out: list[Finding] = []

    def add(id: str, status: Status, detail: str) -> None:
        out.append(Finding(id, status, detail))

    need = disk_budget_mib(p.jobs)
    status = "ok" if p.disk_free_mib >= need else "fail"
    add(
        "disk-budget",
        status,
        f"{p.disk_free_mib:.0f} MiB free at {p.disk_path}, {need:.0f} MiB needed for {p.jobs} jobs"
        " (estimate: 35 KiB of state and 3.8 KiB of store per job)",
    )

    if p.doctor is None:
        add("doctor", "fail", "scripts/doctor.sh output could not be read")
    else:
        for row in p.doctor:
            status = {"ok": "ok", "warn": "warn"}.get(row["status"], "fail")
            add(f"doctor:{row['id']}", status, row["detail"])

    if p.sleep.state == "unreadable":
        add(
            "sleep",
            "required_action",
            f"the sleep setting is unreadable ({p.sleep.detail}); confirm the host stays awake",
        )
    elif p.sleep.state == "sleeps":
        add("sleep", "fail", p.sleep.detail)
    else:
        add("sleep", "ok", p.sleep.detail)

    for store, window in sorted(p.retention_s.items()):
        if window < p.export_interval_s:
            add(
                f"retention:{store}",
                "fail",
                f"retention {window / 3600:.1f} h is shorter than the export interval "
                f"{p.export_interval_s / 3600:.1f} h"
                f" of a {p.run_length_s / 3600:.0f} h run, so data expires before it is exported",
            )
        else:
            add(
                f"retention:{store}",
                "ok",
                f"retention {window / 3600:.1f} h covers the export interval "
                f"{p.export_interval_s / 3600:.1f} h",
            )

    if p.readyz is None:
        add("cluster-ready", "fail", "the cluster is not ready: /readyz is unreachable")
    elif " 200 " not in p.readyz:
        add("cluster-ready", "fail", f"the cluster is not ready: /readyz answered {p.readyz!r}")
    else:
        add("cluster-ready", "ok", "/readyz answered 200")
        if p.open_jobs is None:
            add("no-workload", "fail", "the open jobs of the cluster could not be read")
        elif p.open_jobs:
            add(
                "no-workload",
                "fail",
                f"{p.open_jobs} jobs are open on the cluster, so it is not quiet",
            )
        else:
            add("no-workload", "ok", "no open jobs")

    if p.smoke_green_age_s is None:
        add("smoke-green", "fail", "no green smoke is recorded, run just smoke first")
    elif p.smoke_green_age_s > SMOKE_MAX_AGE_S:
        add(
            "smoke-green",
            "fail",
            f"the last green smoke is {p.smoke_green_age_s / 3600:.1f} h old, more than 24 h",
        )
    else:
        add("smoke-green", "ok", f"smoke was green {p.smoke_green_age_s / 3600:.1f} h ago")

    loud = {n: c for n, c in p.other_load.items() if c >= OTHER_LOAD_MAX_PCT}
    if loud:
        add(
            "daemon-quiet",
            "fail",
            "another container load on the Docker daemon: "
            + ", ".join(f"{n} {c:.0f}% of a core" for n, c in sorted(loud.items())),
        )
    else:
        add(
            "daemon-quiet",
            "ok",
            f"{len(p.other_load)} other containers, none at {OTHER_LOAD_MAX_PCT:.0f}% of a core",
        )

    cache = None
    if p.cache_live_entries is not None:
        cache = "warm" if p.cache_live_entries else "cold"
        add(
            "cache-state",
            "ok",
            f"{p.cache_live_entries} live compile-cache entries at the start: {cache}",
        )
    return Result(p.host, cache, out)


def run(
    cmd: list[str], timeout: float = 30, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None


def read_host() -> Host:
    cpu = next(
        (
            m.group(1)
            for m in re.finditer(
                r"^model name\s*:\s*(.+)$", Path("/proc/cpuinfo").read_text(), re.M
            )
        ),
        "unknown",
    )
    mem = re.search(r"^MemTotal:\s*(\d+) kB", Path("/proc/meminfo").read_text(), re.M)
    kernel = platform.release()
    return Host(
        cpu_model=cpu,
        cores=os.cpu_count() or 1,
        ram_mib=int(mem.group(1)) // 1024 if mem else 1,
        kernel=kernel,
        wsl="microsoft" in kernel.lower(),
    )


def read_doctor(preset: str) -> list[dict] | None:
    # A virtualenv's bin directory on PATH would shadow the flake's python3 in the provenance check.
    venv = os.environ.get("VIRTUAL_ENV")
    path = os.pathsep.join(
        d for d in os.environ.get("PATH", "").split(os.pathsep) if not venv or d != f"{venv}/bin"
    )
    r = run(
        [str(ROOT / "scripts/doctor.sh"), "--json"],
        env={**os.environ, "DSY_PRESET": preset, "PATH": path},
    )
    if r is None:
        return None
    try:
        rows = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None
    return rows if isinstance(rows, list) else None


def read_sleep(host: Host) -> Sleep:
    if not host.wsl:
        return Sleep("not_wsl", "not a WSL host, no Windows power setting applies")
    exe = shutil.which("powercfg.exe") or "/mnt/c/Windows/System32/powercfg.exe"
    r = (
        run([exe, "/query", "SCHEME_CURRENT", "SUB_SLEEP", "STANDBYIDLE"], timeout=15)
        if Path(exe).exists() or shutil.which(exe)
        else None
    )
    if r is None or r.returncode != 0:
        return Sleep("unreadable", "powercfg.exe is not reachable from WSL")
    m = re.search(r"Current AC Power Setting Index:\s*0x([0-9a-fA-F]+)", r.stdout)
    if not m:
        return Sleep("unreadable", "powercfg.exe printed no AC sleep timeout")
    seconds = int(m.group(1), 16)
    if seconds == 0:
        return Sleep("never", "Windows sleep on AC power is set to never")
    return Sleep(
        "sleeps", f"Windows sleeps after {seconds} s on AC power, so a long run would be suspended"
    )


def read_retention(path: Path = ROOT / "contracts/state/retention.yaml") -> dict[str, float]:
    windows = yaml.safe_load(path.read_text())["windows"]
    days = {
        name: spec.get("drop_after_days", spec.get("expire_after_days"))
        for name, spec in windows.items()
    }
    return {
        **{f"{n}": d * 86400.0 for n, d in days.items()},
        "temporal": float(TEMPORAL_RETENTION_S),
    }


def dispatch_endpoint() -> str:
    ports = yaml.safe_load((ROOT / "deploy/host/ports.yaml").read_text())["ports"]
    return next(f"127.0.0.1:{x['host_port']}" for x in ports if x["name"] == "dispatch-api")


def read_readyz() -> str | None:
    try:
        with urllib.request.urlopen(f"http://{dispatch_endpoint()}/readyz", timeout=5) as r:
            return f"HTTP {r.status} {r.reason}"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code} {e.reason}"
    except (OSError, ValueError):
        return None


def read_open_jobs() -> int | None:
    port = next(
        x["host_port"]
        for x in yaml.safe_load((ROOT / "deploy/host/ports.yaml").read_text())["ports"]
        if x["name"] == "temporal-ui"
    )
    query = urllib.parse.quote('ExecutionStatus="Running"')
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/v1/namespaces/dsy/workflow-count?query={query}",
            timeout=10,
        ) as r:
            # Temporal's JSON omits a zero count, so an idle cluster answers {}.
            return int(json.load(r).get("count", 0))
    except (OSError, ValueError):
        return None


def smoke_stamp() -> Path:
    state = os.environ.get("DSY_STATE_DIR") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state", "disyard"
    )
    return Path(state) / "smoke.green"


def read_smoke_age(now: float) -> float | None:
    try:
        return max(0.0, now - smoke_stamp().stat().st_mtime)
    except OSError:
        return None


def read_other_load() -> dict[str, float]:
    r = run(["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.CPUPerc}}"], timeout=60)
    if r is None or r.returncode != 0:
        return {}
    load = {}
    for line in r.stdout.splitlines():
        name, _, pct = line.partition(" ")
        if name and not CLUSTER_CONTAINER.match(name) and not name.startswith("dsy-2"):
            load[name] = float(pct.rstrip("%") or 0)
    return load


def read_cache_entries() -> int | None:
    sql = "select count(*) from artifact where kind='compile-cache' and deleted_at is null"
    r = run(
        [
            "kubectl",
            "--context",
            "kind-dsy",
            "-n",
            "dsy-infra",
            "exec",
            "appdb-0",
            "--",
            "psql",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-At",
            "-c",
            sql,
        ]
    )
    try:
        return int(r.stdout.strip()) if r and r.returncode == 0 else None
    except ValueError:
        return None


def read_probe(
    preset: str,
    jobs: int,
    run_length_s: float,
    export_interval_s: float,
    now: Callable[[], float] = time.time,
) -> Probe:
    host = read_host()
    data_dir = Path(
        yaml.safe_load((ROOT / f"deploy/presets/{preset}.yaml").read_text())["host"]["data_dir"]
    ).expanduser()
    existing = next(p for p in [data_dir, *data_dir.parents] if p.exists())
    free = shutil.disk_usage(existing).free / 2**20
    return Probe(
        preset=preset,
        host=host,
        jobs=jobs,
        run_length_s=run_length_s,
        export_interval_s=export_interval_s,
        disk_path=str(existing),
        disk_free_mib=free,
        doctor=read_doctor(preset),
        sleep=read_sleep(host),
        retention_s=read_retention(),
        readyz=read_readyz(),
        open_jobs=read_open_jobs(),
        smoke_green_age_s=read_smoke_age(now()),
        other_load=read_other_load(),
        cache_live_entries=read_cache_entries(),
    )


def render(r: Result, preset: str) -> str:
    h = r.host
    lines = [
        f"preset: {preset}",
        f"host: {h.cpu_model}, {h.cores} cores, {h.ram_mib} MiB, kernel {h.kernel}, "
        f"wsl {str(h.wsl).lower()}",
        f"host class: {host_class(h)}",
        f"cache state: {r.cache_state or 'unreadable'}",
        f"quiet check: {'passed' if r.quiet_check.passed else 'failed'}",
    ]
    lines += [f"{f.status} {f.id}: {f.detail}" for f in r.findings]
    lines.append("preflight: " + ("refused" if r.failures else "passed"))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="characterize-preflight")
    ap.add_argument("--preset", default=os.environ.get("DSY_PRESET", "ci"))
    ap.add_argument(
        "--jobs", type=int, default=100_000, help="jobs the run submits, for the disk budget"
    )
    ap.add_argument("--run-hours", type=float, default=72.0)
    ap.add_argument("--export-hours", type=float, default=6.0)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    result = evaluate(
        read_probe(args.preset, args.jobs, args.run_hours * 3600, args.export_hours * 3600)
    )
    if args.json:
        print(
            json.dumps(
                {
                    "host": result.host.model_dump(),
                    "cache_state": result.cache_state,
                    "quiet_check": result.quiet_check.model_dump(),
                    "findings": [f.__dict__ for f in result.findings],
                }
            )
        )
    else:
        print(render(result, args.preset))
    for f in result.findings:
        if f.status == "required_action":
            print(f"required action: {f.detail}", file=sys.stderr)
    for f in result.failures:
        print(f"refused: {f.id}: {f.detail}", file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
