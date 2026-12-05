"""The guest helpers of contracts/checkpoint print only lines that the contract accepts, and a kill
before the rename leaves no file that a line names (issue #985)."""

import hashlib
import signal
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from dsy_kernel import checkpoint

ROOT = Path(__file__).resolve().parents[3]
CHECK = ROOT / "contracts/checkpoint/check.sh"
LAYOUT = yaml.safe_load((ROOT / "contracts/checkpoint/layout.yaml").read_text())
WRITE = (
    "import sys\nfrom dsy_kernel.checkpoint import write_checkpoint\n"
    "write_checkpoint(sys.argv[1], 'checkpoint.bin', b'state-1', 1, 0.25, 1)\n"
)
KILLED_BEFORE_RENAME = (
    "import os, sys, time\n"
    "directory = sys.argv[1]\n"
    "def stall(src, dst):\n"
    "    open(os.path.join(directory, 'at-rename'), 'w').close()\n"
    "    time.sleep(60)\n"
    "os.rename = stall\n" + WRITE
)


def run_guest(code: str, directory: Path, **kwargs):
    return subprocess.Popen(
        [sys.executable, "-c", code, str(directory)], stderr=subprocess.PIPE, text=True, **kwargs
    )


def check_stderr(path: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(CHECK), str(path)], capture_output=True, text=True)


def test_constants_equal_the_contract_layout():
    assert checkpoint.LINE_WORD == LAYOUT["line_word"]
    assert checkpoint.TEMP_SUFFIX == LAYOUT["temp_suffix"]


def test_a_written_checkpoint_prints_a_line_that_check_sh_accepts(tmp_path, capfd):
    checkpoint.write_checkpoint(str(tmp_path), "checkpoint.bin", b"state-1", 1, 0.25, 1)
    stderr = capfd.readouterr().err
    (tmp_path / "out.stderr").write_text(stderr)
    assert stderr == (
        'CHECKPOINT {"format_version":1,"path":"checkpoint.bin","progress":0.25,"sequence":1,'
        f'"sha256":"{hashlib.sha256(b"state-1").hexdigest()}"}}\n'
    )
    assert check_stderr(tmp_path / "out.stderr").returncode == 0
    assert (tmp_path / "checkpoint.bin").read_bytes() == b"state-1"
    assert not (tmp_path / "checkpoint.bin.tmp").exists()


def test_lines_of_successive_sequences_run_without_a_gap(tmp_path, capfd):
    for sequence in (1, 2, 3):
        data = f"state-{sequence}".encode()
        checkpoint.write_checkpoint(
            str(tmp_path), "checkpoint.bin", data, sequence, sequence / 3, 1
        )
    (tmp_path / "out.stderr").write_text(capfd.readouterr().err)
    assert check_stderr(tmp_path / "out.stderr").returncode == 0


def test_two_calls_with_the_same_inputs_print_the_same_line(tmp_path, capfd):
    for _ in range(2):
        checkpoint.write_checkpoint(str(tmp_path), "checkpoint.bin", b"same", 1, 0.5, 1)
    first, second = capfd.readouterr().err.splitlines()
    assert first == second


def test_a_kill_between_the_write_and_the_rename_leaves_no_file_a_line_names(tmp_path):
    process = run_guest(KILLED_BEFORE_RENAME, tmp_path)
    while not (tmp_path / "at-rename").exists():
        assert process.poll() is None
    process.send_signal(signal.SIGKILL)
    stderr = process.communicate()[1]
    assert process.returncode == -signal.SIGKILL
    assert stderr == ""
    assert not (tmp_path / "checkpoint.bin").exists()
    assert (tmp_path / "checkpoint.bin.tmp").read_bytes() == b"state-1"


def test_a_guest_that_completes_names_a_file_that_exists_with_its_digest(tmp_path):
    process = run_guest(WRITE, tmp_path)
    stderr = process.communicate()[1]
    assert process.returncode == 0
    (tmp_path / "out.stderr").write_text(stderr)
    assert check_stderr(tmp_path / "out.stderr").returncode == 0
    assert hashlib.sha256((tmp_path / "checkpoint.bin").read_bytes()).hexdigest() in stderr


def test_resume_file_reads_the_mounted_checkpoint(tmp_path):
    (tmp_path / "checkpoint.bin").write_bytes(b"restored")
    assert checkpoint.resume_file(str(tmp_path), "checkpoint.bin") == b"restored"


@pytest.mark.parametrize("directory", ["missing", "empty"])
def test_resume_file_is_none_when_nothing_was_mounted(tmp_path, directory):
    mount = tmp_path / directory
    if directory == "empty":
        mount.mkdir()
    assert checkpoint.resume_file(str(mount), "checkpoint.bin") is None


def test_stop_requested_follows_the_marker(tmp_path):
    marker = tmp_path / ".stop"
    assert not checkpoint.stop_requested(str(marker))
    marker.write_bytes(b"")
    assert checkpoint.stop_requested(str(marker))
