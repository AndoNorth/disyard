"""A command whose module is still a stub exits 3 and names its lane; a lane flips its own STUB."""

import pytest
from dsy_loadgen.cli import COMMANDS, STUB, main

NINE = {
    "validate",
    "plan",
    "run",
    "control",
    "status",
    "summary",
    "reconcile",
    "aggregate",
    "calibrate",
}


def test_the_table_has_the_nine_commands():
    assert set(COMMANDS) == NINE


@pytest.mark.parametrize("name", sorted(NINE))
def test_a_stub_exits_3_naming_its_lane(name, capsys):
    module = COMMANDS[name]
    if not module.STUB:
        pytest.skip(f"{name} is implemented")
    assert main([name, "x"]) == STUB
    captured = capsys.readouterr()
    assert captured.err == f"not implemented: owned by lane {module.LANE}\n"
    assert captured.out == ""


def test_run_is_owned_by_lane_c(capsys):
    if not COMMANDS["run"].STUB:
        pytest.skip("run is implemented")
    main(["run", "x"])
    assert "not implemented: owned by lane C" in capsys.readouterr().err


def test_an_unknown_command_is_a_usage_error():
    with pytest.raises(SystemExit) as exit_:
        main(["nosuch"])
    assert exit_.value.code == 2
