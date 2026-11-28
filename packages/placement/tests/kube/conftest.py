"""The backends the reader's conformance body runs against: `FakeApi` by default, and the real API
server of the running kind cluster through `kubectl proxy` with `-m cluster`."""

import re
import subprocess

import pytest
from dsy_placement import kube

CONTEXT = "kind-dsy"
SERVING = re.compile(r"Starting to serve on (\S+)")


def pytest_collection_modifyitems(config, items):
    if "cluster" in (config.option.markexpr or ""):
        return
    skip = pytest.mark.skip(reason="reads a running cluster, selected with -m cluster")
    for item in items:
        if "cluster" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def proxy_url():
    """The address of a `kubectl proxy` to the kind cluster, which holds the credentials itself."""
    process = subprocess.Popen(
        ["kubectl", "--context", CONTEXT, "proxy", "--port=0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        line = process.stdout.readline()
        match = SERVING.search(line)
        assert match, f"kubectl proxy did not start: {line!r}"
        yield f"http://{match.group(1)}"
    finally:
        process.terminate()
        process.wait()


@pytest.fixture(params=["fake", pytest.param("cluster", marks=pytest.mark.cluster)])
def reader(request) -> kube.Reader:
    """A reader of the API server a test names by its parameter."""
    if request.param == "fake":
        api, tls, token = (request.getfixturevalue(name) for name in ("api", "tls", "token"))
        return kube.Reader(api.url, str(token), str(tls[0]))
    # The proxy is plain HTTP, so the token and the CA file are never used.
    tls, token = request.getfixturevalue("tls"), request.getfixturevalue("token")
    return kube.Reader(request.getfixturevalue("proxy_url"), str(token), str(tls[0]))
