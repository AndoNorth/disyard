"""Grafana annotations for a run and for each disruption, through its HTTP API.

The credential is the admin one `just up` writes into the state directory.
"""

import base64
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .errors import FaultsError

GRAFANA = "http://127.0.0.1:13000"
TAG = "dsy-failure"
TIMEOUT_S = 5.0


class AnnotationError(FaultsError):
    """Grafana refused or did not answer an annotation call."""


@dataclass(frozen=True)
class Annotation:
    id: int
    text: str
    tags: list[str]
    time_ms: int
    time_end_ms: int


def credential() -> str:
    state = os.environ.get("DSY_STATE_DIR") or str(
        Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "disyard"
    )
    return (Path(state) / "grafana.credential").read_text().strip()


def _ms(epoch_s: float) -> int:
    return int(epoch_s * 1000)


class Annotator:
    def __init__(self, address: str = GRAFANA, password: str | None = None):
        self.address = address.rstrip("/")
        self._password = password

    def _call(self, method: str, path: str, body: dict | None = None):
        login = base64.b64encode(f"admin:{self._password or credential()}".encode()).decode()
        headers = {"Authorization": f"Basic {login}", "Content-Type": "application/json"}
        data = None if body is None else json.dumps(body).encode()
        try:
            with urlopen(
                Request(f"{self.address}{path}", data=data, headers=headers, method=method),
                timeout=TIMEOUT_S,
            ) as response:
                return json.loads(response.read() or b"{}")
        except OSError as error:
            raise AnnotationError(f"grafana {method} {path}: {error}") from error

    def post(
        self,
        text: str,
        tags: list[str],
        at_s: float | None = None,
        end_s: float | None = None,
    ) -> int:
        """Writes one annotation, a region when `end_s` is given, and returns its id."""
        body: dict = {"text": text, "tags": [TAG, *tags], "time": _ms(at_s or time.time())}
        if end_s is not None:
            body["timeEnd"] = _ms(end_s)
        return self._call("POST", "/api/annotations", body)["id"]

    def read(self, tags: list[str]) -> list[Annotation]:
        query = urlencode([("tags", t) for t in [TAG, *tags]] + [("limit", 100)])
        return [
            Annotation(a["id"], a["text"], a["tags"], a["time"], a.get("timeEnd", a["time"]))
            for a in self._call("GET", f"/api/annotations?{query}")
        ]

    def delete(self, annotation_id: int) -> None:
        self._call("DELETE", f"/api/annotations/{annotation_id}")

    def run(self, scenario_id: str, verdict: str, at_s: float | None = None) -> int:
        """The run's mark: the scenario id and its verdict."""
        return self.post(
            f"{scenario_id}: {verdict}",
            ["run", f"scenario:{scenario_id}", f"verdict:{verdict}"],
            at_s,
        )

    def disruption(self, scenario_id: str, injection: str, start_s: float, end_s: float) -> int:
        """One region from the injection to its end."""
        return self.post(
            f"{scenario_id}: {injection}",
            ["disruption", f"scenario:{scenario_id}", f"injection:{injection}"],
            start_s,
            end_s,
        )
