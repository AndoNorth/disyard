"""The lock files, the ports and the image pins, none of which needs Docker."""

import os
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest
from dsy_itest import session
from dsy_itest.session import (
    REFUSED_EXIT,
    LockTimeout,
    host_port,
    image_ref,
    lock_paths,
    refusing_on_wait,
)


@pytest.fixture
def lock_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_T1_LOCK_DIR", str(tmp_path))
    return tmp_path


def test_lock_files_are_two_named_files_in_the_lock_dir(lock_dir):
    assert lock_paths() == [lock_dir / "dsy-t1.0.lock", lock_dir / "dsy-t1.1.lock"]


def test_default_lock_files_are_the_host_wide_pair(monkeypatch):
    monkeypatch.delenv("DSY_T1_LOCK_DIR", raising=False)
    assert [str(p) for p in lock_paths()] == ["/tmp/dsy-t1.0.lock", "/tmp/dsy-t1.1.lock"]


def test_two_sessions_hold_one_file_each_and_a_third_times_out_naming_the_holders(lock_dir):
    first = session._acquire_lock("run-a", timeout=1)
    second = session._acquire_lock("run-b", timeout=1)
    try:
        assert first != second
        with pytest.raises(LockTimeout) as raised:
            session._acquire_lock("run-c", timeout=0.3, poll=0.05)
        message = str(raised.value)
        assert "run=run-a" in message and "run=run-b" in message
        assert f"pid={os.getpid()}" in message
    finally:
        os.close(first)
        os.close(second)


def test_a_released_file_is_taken_by_the_next_session(lock_dir):
    first = session._acquire_lock("run-a", timeout=1)
    held = session._acquire_lock("run-b", timeout=1)
    os.close(first)
    third = session._acquire_lock("run-c", timeout=1)
    assert (lock_dir / "dsy-t1.0.lock").read_text().strip().endswith("run=run-c")
    os.close(held)
    os.close(third)


@pytest.mark.parametrize(
    ("slot", "k", "port"), [(0, 0, 19000), (0, 9, 19009), (1, 0, 19010), (9, 9, 19099)]
)
def test_host_ports_stay_in_the_slot_range(slot, k, port):
    assert host_port(slot, k) == port


@pytest.mark.parametrize(("slot", "k"), [(0, 10), (0, -1)])
def test_a_port_index_of_10_or_more_is_refused(slot, k):
    with pytest.raises(ValueError):
        host_port(slot, k)


@pytest.mark.parametrize("slot", ["10", "-1"])
def test_a_slot_outside_0_to_9_is_refused(slot, monkeypatch):
    monkeypatch.setenv("DSY_SLOT", slot)
    with pytest.raises(ValueError):
        session.slot_from_env()


def test_the_canary_image_is_pinned_by_digest():
    ref = image_ref("canary")
    assert ref.startswith("busybox:") and "@sha256:" in ref


def test_two_sessions_that_each_want_two_never_hold_one_file_while_waiting(lock_dir, monkeypatch):
    held = session._acquire_locks("run-a", 1, timeout=1)
    seen = []
    now = [0.0]

    def sleep(seconds):
        # A waiter that holds nothing leaves the second file free for anyone else to take.
        seen.append(session._acquire_locks("probe", 1, timeout=0))
        for fd in seen[-1].values():
            os.close(fd)
        now[0] += seconds

    # A clock that moves only when the waiter sleeps, so a slow runner cannot end the wait early.
    monkeypatch.setattr(
        session, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep), raising=True
    )
    try:
        with pytest.raises(LockTimeout):
            session._acquire_locks("run-b", 2, timeout=0.05)
        assert seen
    finally:
        for fd in held.values():
            os.close(fd)


def test_a_wait_that_runs_out_is_a_refusal_naming_the_holder(lock_dir):
    held = session._acquire_locks("run-a", 2, timeout=1)
    try:
        with pytest.raises(LockTimeout, match=r"^refused: .*run=run-a"):
            session._acquire_locks("run-b", 1, timeout=0.1, poll=0.02)
    finally:
        for fd in held.values():
            os.close(fd)


def test_a_tool_that_waits_out_the_lock_exits_4_with_the_refusal_on_stderr(lock_dir, capsys):
    held = session._acquire_locks("run-a", 2, timeout=1)
    try:
        with pytest.raises(SystemExit) as raised, refusing_on_wait():
            session._acquire_locks("run-b", 1, timeout=0.1, poll=0.02)
    finally:
        for fd in held.values():
            os.close(fd)
    assert raised.value.code == REFUSED_EXIT == 4
    assert capsys.readouterr().err.startswith("refused: ")


def test_a_pytest_run_queued_behind_held_locks_exits_4_and_fails_no_test(lock_dir, tmp_path):
    held = session._acquire_locks("run-a", 2, timeout=1)
    queued = tmp_path / "test_queued.py"
    queued.write_text(
        textwrap.dedent(
            """
            def test_uses_t1(t1):
                raise AssertionError("must not run")
            """
        )
    )
    env = {**os.environ, "DSY_T1_LOCK_TIMEOUT": "0.2", "DSY_T1_LOCK_DIR": str(lock_dir)}
    try:
        run = subprocess.run(
            [sys.executable, "-m", "pytest", str(queued), "-p", "no:cacheprovider"],
            capture_output=True,
            text=True,
            env=env,
            cwd=tmp_path,
            timeout=120,
        )
    finally:
        for fd in held.values():
            os.close(fd)
    assert run.returncode == REFUSED_EXIT, run.stdout + run.stderr
    assert "refused: " in run.stdout + run.stderr
    assert "must not run" not in run.stdout
    assert "1 failed" not in run.stdout and "1 error" not in run.stdout
