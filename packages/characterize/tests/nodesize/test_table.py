"""Issue #1051 (N.3): the node-size table is generated from the recorded reports, each cell is its
report's value, a row whose report is missing is an error, and the committed table is the output
of the generator."""

import shutil

import pytest
from dsy_characterize.nodesize.table import DOCS, TABLE, MissingReport, main, render_table


def row_of(table: str, variant: str) -> list[str]:
    line = next(line for line in table.splitlines() if line.startswith(f"| {variant} |"))
    return [cell.strip() for cell in line.strip("|").split("|")]


def test_each_cell_is_the_value_of_the_recorded_report():
    table = render_table(DOCS)
    # The values of 2026-12-08-harness-nodesize-default-2g-33f536fe.json and its 3 GiB sibling.
    stalled = row_of(table, "temporal 2 GiB, default cache keys")
    assert stalled[1:6] == ["stalled", "24.38", "2,041", "1,208", "temporal memory_stall"]
    assert stalled[6].startswith("[2026-12-08-harness-nodesize-default-2g-33f536fe]")
    done = row_of(table, "temporal 1 GiB, both cache keys capped")
    assert done[1:6] == ["completed", "25.95", "657", "3,439", "none"]
    assert done[6].startswith("[2026-12-08-harness-nodesize-capped-1g-33f536fe]")


def test_a_row_whose_report_is_missing_fails_the_generator(tmp_path, capsys):
    for path in DOCS.glob("*harness-nodesize-*"):
        if "default-3g" not in path.name:
            shutil.copy(path, tmp_path)
    with pytest.raises(MissingReport, match="default-3g"):
        render_table(tmp_path)
    assert main([str(tmp_path)]) == 1
    assert not (tmp_path / TABLE).exists()


def test_the_platform_row_says_it_was_not_run_and_why_until_its_report_exists(tmp_path):
    for path in DOCS.glob("*harness-nodesize-*"):
        shutil.copy(path, tmp_path)
    cells = row_of(
        render_table(tmp_path), "whole platform on preset soak, 16 h window at full load"
    )
    assert cells[1].startswith("not_run: ") and "#1050" in cells[1]
    assert cells[2:5] == ["n/a", "n/a", "n/a"]


def test_the_platform_row_is_the_value_of_its_committed_report():
    table = render_table(DOCS)
    # The values of 2026-12-14-soak-nodesize-platform-43982a2b.json: appdb peaked at 790 MiB,
    # temporaldb's store at 1,552 MiB, and no limit was reached.
    cells = row_of(table, "whole platform on preset soak, 16 h window at full load")
    assert cells[1:6] == ["completed", "0.27", "790", "1,552", "none"]
    assert cells[6].startswith("[2026-12-14-soak-nodesize-platform-43982a2b]")
    assert "has not run" not in table


def test_every_linked_report_exists_and_the_committed_table_is_the_generated_one():
    table = render_table(DOCS)
    links = {part.split("](")[1].split(")")[0] for part in table.split("[")[1:] if "](" in part}
    reports = {link for link in links if "harness-nodesize" in link}
    assert len(reports) == 8 and all((DOCS / link).is_file() for link in reports)
    assert (DOCS / TABLE).read_text() == table
