"""Raw data lands outside the working copy (a raw path under it is refused)."""

import json
from pathlib import Path

import pytest
from dsy_characterize.report import layout
from dsy_characterize.report.layout import RawPathError, RunFolder

WORKING_COPY = layout.WORKING_COPY


def test_the_working_copy_is_the_repository_root():
    assert (WORKING_COPY / "justfile").is_file() and (WORKING_COPY / "contracts/baseline").is_dir()


@pytest.mark.parametrize(
    "relative", ["", "raw", "packages/characterize/raw", "docs/../raw", "./a/b/c"]
)
def test_a_path_under_the_working_copy_is_refused(relative):
    with pytest.raises(RawPathError, match="outside the working copy"):
        layout.refuse_in_working_copy(WORKING_COPY / relative)


def test_a_symlink_into_the_working_copy_is_refused(tmp_path):
    link = tmp_path / "data"
    link.symlink_to(WORKING_COPY / "docs")
    with pytest.raises(RawPathError):
        layout.refuse_in_working_copy(link)
    with pytest.raises(RawPathError):
        RunFolder(link, "run-1")


def test_a_sibling_with_the_same_prefix_is_not_inside(tmp_path):
    sibling = WORKING_COPY.with_name(WORKING_COPY.name + "-raw")
    assert layout.refuse_in_working_copy(sibling) == sibling
    assert layout.refuse_in_working_copy(tmp_path) == tmp_path.resolve()


def test_the_data_directory_follows_the_environment():
    assert layout.data_dir({"DSY_CHARACTERIZE_DATA": "/srv/raw"}) == Path("/srv/raw")
    assert layout.data_dir({"XDG_DATA_HOME": "/xdg"}) == Path("/xdg/disyard/characterize")
    assert layout.data_dir({}) == Path.home() / ".local/share/disyard/characterize"


def test_a_raw_dict_holding_models_and_times_is_written(tmp_path):
    from datetime import UTC, datetime

    from dsy_characterize.model import QuietCheck

    folder = RunFolder(tmp_path, "nested-1").create()
    folder.write_json(
        "raw.json",
        {
            "at": datetime(2026, 12, 2, 14, 37, tzinfo=UTC),
            "quiet": QuietCheck(passed=True, findings=[]),
        },
    )
    assert json.loads((folder.path / "raw.json").read_text()) == {
        "at": "2026-12-02T14:37:00Z",
        "quiet": {"passed": True, "findings": []},
    }


def test_a_run_folder_is_created_once(tmp_path):
    folder = RunFolder(tmp_path, "throughput-1").create()
    assert (folder.path / "series").is_dir()
    with pytest.raises(FileExistsError):
        RunFolder(tmp_path, "throughput-1").create()
