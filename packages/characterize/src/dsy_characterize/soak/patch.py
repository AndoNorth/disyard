"""The template that the soak's deliberate pause resumes the 60 h job with, and the bundle it names.

The template is the job's own template as `dsy-load` builds it from the long preset, with its
compile task on the patched bundle: the workload library with the checkpoint formats that
`paced_sim` reads declared. A module that declares no formats reads none, so the resume recompiles
the job on the patched bundle and continues from the checkpoint the pause kept.

The bundle is content-addressed over the library's sources, so a change to `dsy_workloads` or
`dsy_kernel` changes the template. `python -m dsy_characterize.soak.patch` writes it again.
"""

import hashlib
import json
import sys
import tempfile
from pathlib import Path

from dsy_artifactclient.keys import content_key, uri_of
from dsy_loadgen.client import SOURCE_NAME, build_template
from dsy_workloads import bundle

from .scenario import load

LONG_PRESET = "soak-long-60h"
VARIANT = "soak-long-patched"
TEMPLATE = Path(__file__).with_name("patch-template.json")


def bundle_bytes() -> bytes:
    """The patched bundle, the same bytes for the same library sources."""
    files = bundle.files(VARIANT, bundle.CHECKPOINT_FORMATS)
    with tempfile.TemporaryDirectory(prefix="dsy-soak-patch-") as work:
        return bundle.pack(Path(work), files).read_bytes()


def reference(data: bytes) -> dict:
    """The reference the dispatch API answers for an upload of the source bundle `data`."""
    sha256 = hashlib.sha256(data).hexdigest()
    return {
        "uri": uri_of("source", content_key("source", sha256)),
        "sha256": sha256,
        "size": len(data),
        "name": SOURCE_NAME,
        "kind": "source",
    }


def build(data: bytes | None = None) -> dict:
    """The long preset's job template with its compile task on `data`, the patched bundle unless
    given."""
    [shape] = load(LONG_PRESET).shapes
    return build_template(shape, reference(bundle_bytes() if data is None else data), False)


def sources(template: dict) -> set[str]:
    """The SHA-256 of each source bundle that a compile task of the template names."""
    return {
        task.get("params", {}).get("source", {}).get("sha256")
        for task in template.get("tasks", {}).values()
        if isinstance(task, dict) and task.get("type") == "compile"
    }


def write(path: Path = TEMPLATE) -> Path:
    path.write_text(json.dumps(build(), indent=2) + "\n")
    return path


def main() -> int:
    print(f"wrote {write()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
