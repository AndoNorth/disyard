"""Source bundles that stress a compile: one that exhausts the memory of the compile pod while its
module is imported, and one whose lock needs a wheel from the package mirror."""

import tempfile
from pathlib import Path

from dsy_workloads import bundle

OOM_MODULE = "ballast"
PAGE = 4096
# Imported by componentize-py while it builds the snapshot, so the pages are touched by the build
# child and not by the worker. The Run class is what the compile task looks for in the entry module.
OOM_SOURCE = """\
from wit_world import exports

BALLAST = bytearray({size})
for at in range(0, len(BALLAST), {page}):
    BALLAST[at] = 1


class Run(exports.Run):
    def run(self) -> None:
        pass
"""

WHEEL = "wdf_fixture-1.0-py3-none-any.whl"
WHEEL_SHA256 = "49656a73061b2479456b1ad268004ac4b14cc47d2d66cece53d694d3f82cd3a3"
MIRROR = "http://mirror.dsy-infra.svc"
MIRROR_PYPROJECT = b"""\
[project]
name = "dsy-workloads"
version = "0"
requires-python = ">=3.13"
dependencies = ["wdf-fixture==1.0"]
"""
# What `uv lock --no-index --find-links` writes for MIRROR_PYPROJECT against the wheelhouse the
# mirror serves, with the sha256 of the wheel, kept as bytes so the bundle needs no uv at hand.
MIRROR_LOCK = f"""\
version = 1
revision = 5
requires-python = ">=3.13"

[[package]]
name = "dsy-workloads"
version = "0"
source = {{ virtual = "." }}
dependencies = [
    {{ name = "wdf-fixture" }},
]

[package.metadata]
requires-dist = [{{ name = "wdf-fixture", specifier = "==1.0" }}]

[[package]]
name = "wdf-fixture"
version = "1.0"
source = {{ registry = "{MIRROR}/" }}
wheels = [
    {{ url = "{MIRROR}/{WHEEL}", hash = "sha256:{WHEEL_SHA256}" }},
]
""".encode()


def oom_bundle(name: str, mib: int) -> bytes:
    """The library bundle of variant `name` plus a module that allocates and touches `mib` MiB when
    it is imported; the entry of a job that compiles it is OOM_MODULE."""
    files = {
        **bundle.files(name),
        f"{OOM_MODULE}.py": OOM_SOURCE.format(size=mib * 1024 * 1024, page=PAGE).encode(),
    }
    return _packed(files)


def mirror_bundle(name: str) -> bytes:
    """The library bundle of variant `name` whose lock pins one wheel of the package mirror, so
    the fetch step of its compile reaches the mirror."""
    files = {
        **bundle.files(name),
        "pyproject.toml": MIRROR_PYPROJECT,
        "uv.lock": MIRROR_LOCK,
    }
    return _packed(files)


def _packed(files: dict[str, bytes]) -> bytes:
    with tempfile.TemporaryDirectory(prefix="dsy-bundle-") as work:
        return bundle.pack(Path(work), files).read_bytes()


def entered(document: dict, entry: str) -> dict:
    """The job document with its compile task pointed at another entry module."""
    document["tasks"]["build"]["params"]["entry"] = entry
    return document
