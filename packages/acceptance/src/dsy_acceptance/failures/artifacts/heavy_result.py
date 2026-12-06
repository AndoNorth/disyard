"""A source bundle whose simulate writes the largest result the staging cap allows, so the
aggregate that reduces it holds as much as one result can make it hold."""

import tempfile
from pathlib import Path

from dsy_workloads import bundle

RESULT_MODULE = "bigresult"
# About 42 bytes a row in the document, which puts the result a little under the 64 MiB cap of
# contracts/artifact/staging.yaml.
ROWS = 1_450_000
BLOCK = "big"
SOURCE = """\
from pathlib import Path

from dsy_kernel import writer
from wit_world import exports

OUTPUT = Path("/out")


def blocks():
    rows = ({{"step": i, "value": i * 0.5}} for i in range({rows}))
    yield {{"id": "{block}", "kind": "series", "rows": rows}}


class Run(exports.Run):
    def run(self) -> None:
        with open(OUTPUT / "results.xml", "wb") as sink:
            writer.write(sink, 7, blocks())
"""
AGGREGATION = {
    "aggregation": "summary_stats",
    "args": {"blocks": [BLOCK], "columns": ["step", "value"]},
}


def result_bundle(name: str) -> bytes:
    """The library bundle of variant `name` plus the module that writes the large result."""
    files = {
        **bundle.files(name),
        f"{RESULT_MODULE}.py": SOURCE.format(rows=ROWS, block=BLOCK).encode(),
    }
    with tempfile.TemporaryDirectory(prefix="dsy-bundle-") as work:
        return bundle.pack(Path(work), files).read_bytes()


def document(template: dict) -> dict:
    """The template pointed at the large result: its entry module, and a statistics aggregate that
    reads every row of it."""
    template["tasks"]["build"]["params"]["entry"] = RESULT_MODULE
    template["tasks"]["agg"]["params"] = dict(AGGREGATION)
    return template
