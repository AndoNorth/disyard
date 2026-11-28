"""Stopping, freezing and resuming a container, against the canary image of deploy/versions.yaml."""

import json
import subprocess

import pytest
from dsy_itest.session import Container, ContainerError

pytestmark = [pytest.mark.integration, pytest.mark.isolated]


def status(container: Container) -> str:
    out = subprocess.run(
        ["docker", "inspect", "--format", "{{json .State.Status}}", container.id],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out)


def canary(t1):
    return t1.container("canary", ports={0: 8080}, command=["httpd", "-f", "-p", "8080"])


def test_a_stopped_container_refuses_connections_and_serves_again_on_the_same_port(t1):
    with canary(t1) as c:
        c.wait_ready(0)
        port = c.host_ports[0]
        c.stop()
        assert status(c) == "exited"
        with pytest.raises(ContainerError, match="did not accept"):
            c.wait_ready(0, timeout=0)
        c.start()
        c.wait_ready(0)
        assert c.host_ports[0] == port
        assert status(c) == "running"


def test_a_paused_container_runs_nothing_until_it_is_resumed(t1):
    with canary(t1) as c:
        c.wait_ready(0)
        c.pause()
        assert status(c) == "paused"
        with pytest.raises(ContainerError, match="paused"):
            c.exec("true")
        c.resume()
        assert status(c) == "running"
        assert c.exec("true").returncode == 0


def test_a_paused_block_resumes_the_container_when_it_ends(t1):
    with canary(t1) as c:
        with c.paused():
            assert status(c) == "paused"
        assert status(c) == "running"


def test_a_paused_container_is_resumed_when_the_test_body_fails(t1):
    with canary(t1) as c:
        with pytest.raises(ZeroDivisionError):
            with c.paused():
                raise ZeroDivisionError
        assert status(c) == "running"


def test_stopping_a_container_that_is_gone_raises_container_error(t1):
    with canary(t1) as c:
        pass
    with pytest.raises(ContainerError, match="stop"):
        c.stop()
