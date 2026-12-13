"""Shared by every test: the stack of a test that pytest-timeout kills under pytest-xdist, and
the private runtime directory of a test that runs Tilt.

The thread method dumps stacks to a worker stderr that xdist discards, then os._exit()s,
so the controller only reports a crashed worker.
Each worker arms faulthandler a second before the timeout to write to a file instead,
and the controller appends that file to the crash report.
"""

import faulthandler
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

import pytest

_LEAD_SECONDS = 1


def _dump_path(controller_pid: int, nodeid: str) -> Path:
    name = hashlib.sha1(nodeid.encode()).hexdigest()
    return Path(tempfile.gettempdir()) / f"dsy-hang-dumps-{controller_pid}" / name


def _timeout_of(item: pytest.Item) -> float:
    marker = item.get_closest_marker("timeout")
    value = None
    if marker:
        value = marker.args[0] if marker.args else marker.kwargs.get("timeout")
    return float(value if value is not None else item.config.getini("timeout") or 0)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    timeout = _timeout_of(item)
    if not hasattr(item.config, "workerinput") or timeout <= _LEAD_SECONDS:
        return (yield)
    path = _dump_path(os.getppid(), item.nodeid)
    path.parent.mkdir(exist_ok=True)
    with path.open("w") as sink:
        faulthandler.dump_traceback_later(timeout - _LEAD_SECONDS, file=sink)
        try:
            return (yield)
        finally:
            faulthandler.cancel_dump_traceback_later()
            path.unlink(missing_ok=True)


@pytest.hookimpl(optionalhook=True)
def pytest_handlecrashitem(crashitem, report, sched):
    try:
        dump = _dump_path(os.getpid(), crashitem).read_text()
    except OSError:
        return
    if dump:
        report.longrepr = f"{report.longrepr}\n\n{dump}"


def pytest_sessionfinish(session):
    if not hasattr(session.config, "workerinput"):
        shutil.rmtree(_dump_path(os.getpid(), "").parent, ignore_errors=True)


@pytest.fixture(scope="session")
def private_tilt_runtime_dir(tmp_path_factory):
    # Every Tilt on the default port writes the kubeconfig it hands to local commands to one file
    # under XDG_RUNTIME_DIR. A test's fixture kubeconfig written there would replace the one a
    # running `tilt up` or `tilt ci` gave its local resources, and the running Tilt's kubeconfig
    # there would point the test's local commands at the live cluster, so a test's Tilt keeps a
    # runtime directory of its own.
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XDG_RUNTIME_DIR", str(tmp_path_factory.mktemp("xdg-runtime")))
        yield
