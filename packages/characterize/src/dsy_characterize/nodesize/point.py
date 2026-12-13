"""The whole-platform row as a registered point, `just characterize nodesize-platform`.

The cluster side of `platform.run_platform`: the soak runner's own readers and loop parts, wired to
the live soak cluster. The modules behind the point are imported when it runs, because this
package is imported with `dsy_characterize` itself, which Temporal's workflow sandbox imports.
"""

import subprocess
import sys
from pathlib import Path
from typing import Any

from ..model import Measurement
from ..registry import Context, PointRefused, register

OWNER = 1050
# One run takes 16 hours, so a second repeat would only double the cluster time the row holds.
REPEATS = 1
CONTEXT = "kind-dsy"
RECONCILE_WAIT_S = 3600.0


def store_mount(pod: dict) -> tuple[str, str]:
    """The container and mount path of the first persistent volume of a store's pod."""
    claims = {v["name"] for v in pod["spec"]["volumes"] if "persistentVolumeClaim" in v}
    for container in pod["spec"]["containers"]:
        for mount in container.get("volumeMounts", []):
            if mount["name"] in claims:
                return container["name"], mount["mountPath"]
    raise ValueError(f"{pod['metadata']['name']} mounts no persistent volume")


def parse_du_kib(output: str) -> float:
    """MiB of the `du -sk` line of a volume."""
    return int(output.split()[0]) / 1024


def run(ctx: Context) -> Any:
    from dsy_faults.kube import KubeCluster

    from ..harness import preflight
    from ..report.layout import RunFolder
    from ..soak import export, runner
    from ..soak.abort import SoakAbort, live_monitor
    from .platform_row import (
        JOB_CAP,
        LOAD_PRESET,
        PRESET,
        WINDOW_S,
        Ports,
        Refused,
        load_sample,
        run_platform,
    )

    if ctx.preset != PRESET:
        raise PointRefused(f"the row runs on preset {PRESET}, not {ctx.preset}")
    folder = RunFolder(ctx.data_dir.parent, ctx.data_dir.name)
    try:
        # The soak runner's own start: a characterization sweep leaves a pool at one pod.
        for change in runner.restore_replicas():
            print(f"scaled {change}")
        cluster = KubeCluster()
        run_id = export.ledger_id(folder.path.name, LOAD_PRESET)
        ports = Ports(
            preflight=lambda: preflight.evaluate(
                preflight.read_probe(PRESET, JOB_CAP, WINDOW_S, export.INTERVAL_S)
            ),
            read_slots=runner.read_replicas,
            start_load=lambda: runner.start_dsy_load(LOAD_PRESET, folder.path),
            monitor=live_monitor(folder, PRESET),
            host_load=load_sample,
            memory_by_pod=_memory_by_pod,
            ended=_ended_since,
            store_size=_store_size,
            finish=lambda wait: _finish(run_id, wait),
            annotate=cluster.annotate,
            abort_requested=lambda: (folder.path / "abort.requested").exists(),
        )
        runner.current_pointer().write_text(f"{folder.path}\n")
        return run_platform(ports, folder.path, runner.git_sha())
    except (Refused, SoakAbort) as error:
        raise PointRefused(str(error)) from error


def _memory_by_pod() -> dict[str, float]:
    from dsy_faults.alerts import forwarded
    from dsy_obs.query import prom

    from ..soak import export

    # The platform of the soak export, so an observability pod is never the row's peak.
    expr = f'sum by (pod) (container_memory_working_set_bytes{{{export.PLATFORM},container!=""}})'
    with forwarded(CONTEXT, "dsy-obs", "svc/prometheus", 9090) as address:
        return {r["metric"]["pod"]: float(r["value"][1]) / 1048576 for r in prom(address, expr)}


def _ended_since(wall_s: float) -> int:
    from ..soak import export, runner

    return runner.app_sql(
        "select count(distinct job_id) from event "
        f"where event_time >= to_timestamp({wall_s:.3f}) and type ~ '{export.TERMINAL_TYPE}'"
    )


def _store_size(pod: str) -> float:
    import json

    got = subprocess.run(
        ["kubectl", "--context", CONTEXT, "-n", "dsy-infra", "get", "pod", pod, "-o", "json"],
        capture_output=True, text=True, timeout=60, check=True,
    )  # fmt: skip
    container, path = store_mount(json.loads(got.stdout))
    du = subprocess.run(
        ["kubectl", "--context", CONTEXT, "-n", "dsy-infra", "exec", pod, "-c", container,
         "--", "du", "-sk", path],
        capture_output=True, text=True, timeout=600, check=True,
    )  # fmt: skip
    return parse_du_kib(du.stdout)


def reconcile_command(run_id: str, endpoint: str, wait: bool) -> list[str]:
    """`--recover` resolves the call a SIGTERM caught between the load's once-a-second writes of its
    ledger, which would otherwise read as unknown jobs and duplicated ones."""
    from ..soak.jobs import CONTROL_ENDPOINT

    return [
        sys.executable, "-m", "dsy_loadgen", "reconcile", run_id, "--times",
        "--endpoint", endpoint, "--control-endpoint", CONTROL_ENDPOINT, "--recover",
        *(["--wait"] if wait else []),
    ]  # fmt: skip


def _finish(run_id: str, wait: bool):
    """Cancels what the load left in flight, so it counts `stopped_expected`, then reconciles the
    ledger. Without `wait`, after an abort, the reconcile does not wait for jobs the cluster may
    never finish."""
    import json

    from dsy_loadgen.control import Controller, Executor, Scheduler
    from dsy_loadgen.ledger import LedgerWriter, RunDir, read
    from dsy_loadgen.models import Control, Scenario, Selector
    from dsy_loadgen.reconcile import Reads

    from ..points.live import read_step
    from ..report.runner import dispatch_endpoint
    from ..soak.jobs import CONTROL_ENDPOINT
    from .platform_row import Finish

    directory = RunDir(run_id)
    lines, _ = read(directory.ledger)
    scenario = Scenario.model_validate_json(directory.scenario.read_bytes())
    control = f"http://{CONTROL_ENDPOINT}"
    with LedgerWriter.open(directory.ledger) as writer:
        executor = Executor(
            lines, writer, directory, Controller(control),
            Reads(f"http://{dispatch_endpoint()}", control),
        )  # fmt: skip
        outcome = Scheduler(scenario, executor).fire(
            Control(at_s=0, action="cancel", selector=Selector())
        )
    done = subprocess.run(
        reconcile_command(run_id, dispatch_endpoint(), wait),
        capture_output=True, text=True, timeout=RECONCILE_WAIT_S, check=False,
    )  # fmt: skip
    if done.returncode not in (0, 1):
        raise OSError(
            f"dsy-load reconcile {run_id} exited {done.returncode}: {done.stderr.strip()}"
        )
    reconcile = json.loads((Path(directory.path) / "reconcile.json").read_text())
    step = read_step(run_id, scenario.jobs)
    return Finish(outcome.counts["applied"], reconcile, step.terminal_at)


def measure(raw: Any) -> list[Measurement]:
    from .platform_row import measure as measure_raw

    return measure_raw(raw)


register("nodesize-platform", owner=OWNER, run=run, measure=measure, repeats=REPEATS)
