"""`dsy-load`: the command table. Each command is a module under `commands/` that declares its
own flags, so a lane never edits this file.
Exit codes: 0 ok, 1 a check failed, 2 usage, 3 stub, 4 refused."""

import argparse
import sys
from collections.abc import Sequence
from types import ModuleType

from .commands import aggregate, calibrate, control, plan, reconcile, run, status, summary, validate

OK, CHECK_FAILED, USAGE, STUB, REFUSED = 0, 1, 2, 3, 4

COMMANDS: dict[str, ModuleType] = {
    "validate": validate,
    "plan": plan,
    "run": run,
    "control": control,
    "status": status,
    "summary": summary,
    "reconcile": reconcile,
    "aggregate": aggregate,
    "calibrate": calibrate,
}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="dsy-load", description=__doc__.splitlines()[0])
    commands = root.add_subparsers(dest="command", required=True, metavar="command")
    for name, module in COMMANDS.items():
        summary = (module.__doc__ or "").strip().splitlines()[0]
        module.add_arguments(commands.add_parser(name, help=summary))
    return root


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    module = COMMANDS[args.command]
    if module.STUB:
        print(f"not implemented: owned by lane {module.LANE}", file=sys.stderr)
        return STUB
    return module.run(args)
