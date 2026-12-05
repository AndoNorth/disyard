"""The alert reader returns each firing alert with its start, and the cause when it is down."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest
from dsy_faults import Alert
from dsy_faults.alerts import forwarded, read_alerts

ACTIVE_AT = 1764972000.0  # 2025-12-05T22:00:00Z


class Prometheus(BaseHTTPRequestHandler):
    def do_GET(self):
        expr = parse_qs(urlsplit(self.path).query)["query"][0]
        labels = {"alertname": "DsyWatchdog", "severity": "none"}
        if expr.startswith("ALERTS_FOR_STATE"):
            result = [
                {"metric": {"__name__": "ALERTS_FOR_STATE", **labels}, "value": [1, str(ACTIVE_AT)]}
            ]
        else:
            result = [
                {
                    "metric": {"__name__": "ALERTS", "alertstate": "firing", **labels},
                    "value": [1, "1"],
                }
            ]
        body = json.dumps({"status": "success", "data": {"result": result}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def prometheus():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Prometheus)
    Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_a_firing_alert_is_returned_with_the_time_it_began(prometheus):
    reading = read_alerts(prometheus)
    assert (reading.alerts, reading.cause) == (
        [Alert("DsyWatchdog", "firing", "2025-12-05T22:00:00Z")],
        None,
    )


def test_an_unreachable_prometheus_gives_no_alerts_and_the_cause():
    reading = read_alerts("http://127.0.0.1:1")
    assert reading.alerts == []
    assert "127.0.0.1:1" in reading.cause and "refused" in reading.cause.lower()


@pytest.mark.failure
def test_the_watchdog_fires_on_the_live_stack_and_an_empty_list_when_prometheus_is_down():
    """Needs the stack of `DSY_OBS=on just up`, under the cluster lock."""
    with forwarded("kind-dsy", "dsy-obs", "svc/prometheus", 9090) as address:
        names = [a.name for a in read_alerts(address).alerts]
        started = [a.active_since for a in read_alerts(address).alerts if a.name == "DsyWatchdog"]
    assert "DsyWatchdog" in names and started[0] is not None
    down = read_alerts("http://127.0.0.1:1")
    assert (down.alerts, down.cause is not None) == ([], True)
