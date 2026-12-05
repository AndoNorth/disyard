"""Reads the firing alerts of Prometheus from its `ALERTS` series, and says why when it cannot."""

import json
import re
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from .cluster import Alert

QUERY = 'ALERTS{alertstate="firing"}'
READ_TIMEOUT_S = 5.0
FORWARD_READY_S = 15.0
_FORWARDING = re.compile(r"Forwarding from 127\.0\.0\.1:(\d+)")


@dataclass(frozen=True)
class Reading:
    """The alerts read, and the cause when Prometheus could not be read (then `alerts` is empty)."""

    alerts: list[Alert]
    cause: str | None = None


def _since(address: str, name: str) -> dict[str, float]:
    """The start of each firing alert: `ALERTS_FOR_STATE` holds its `activeAt` as a sample value."""
    answer = _get(address, f'ALERTS_FOR_STATE{{alertname="{name}"}}')
    return {_key(item["metric"]): float(item["value"][1]) for item in answer}


def _key(metric: dict) -> str:
    return json.dumps({k: v for k, v in metric.items() if k != "__name__"}, sort_keys=True)


def _get(address: str, expr: str) -> list[dict]:
    url = f"{address.rstrip('/')}/api/v1/query?{urlencode({'query': expr})}"
    with urlopen(url, timeout=READ_TIMEOUT_S) as response:
        body = json.loads(response.read())
    if body.get("status") != "success":
        raise ValueError(f"prometheus answered {body}")
    return body["data"]["result"]


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat().replace("+00:00", "Z")


def read_alerts(address: str) -> Reading:
    """Each firing alert with its start, or an empty list and the cause when the read fails."""
    try:
        firing = _get(address, QUERY)
        starts: dict[str, dict[str, float]] = {}
        alerts = []
        for item in firing:
            name = item["metric"]["alertname"]
            if name not in starts:
                starts[name] = _since(address, name)
            began = starts[name].get(
                _key({k: v for k, v in item["metric"].items() if k != "alertstate"})
            )
            alerts.append(Alert(name, "firing", None if began is None else _iso(began)))
        return Reading(alerts)
    except (URLError, HTTPError, TimeoutError, OSError, ValueError, KeyError) as error:
        return Reading([], f"{address}: {error}")


@contextmanager
def forwarded(context: str, namespace: str, target: str, port: int):
    """A `kubectl port-forward` on a free loopback port, yielding its address; ended on exit."""
    process = subprocess.Popen(
        [
            "kubectl",
            f"--context={context}",
            "-n",
            namespace,
            "port-forward",
            "--address",
            "127.0.0.1",
            target,
            f":{port}",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        line = process.stdout.readline()
        found = _FORWARDING.match(line)
        if found is None:
            raise OSError(f"port-forward to {target} did not start: {line.strip()}")
        yield f"http://127.0.0.1:{found[1]}"
    finally:
        process.terminate()
        process.wait()
