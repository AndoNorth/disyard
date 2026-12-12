"""The bundles a run uploads hold the module that a faulty call names, so the submit check passes
and the compile task is what refuses it."""

import io
import json
import tarfile
from pathlib import Path

import pytest
from dsy_compile import bundle
from dsy_jobcheck import validate
from dsy_jobcheck.resolver import BundleNotFound
from dsy_loadgen import shapes
from dsy_loadgen.arrival import PlannedCall
from dsy_loadgen.client import Sources, Templates
from dsy_loadgen.validate import limits_profile
from dsy_runtime.models import CheckpointFormats
from dsy_workloads import bundle as workload_bundle
from dsy_workloads.paced_sim import FORMAT_VERSION

from .conftest import scenario


class UploadedSources:
    """The resolver of the API over the bundles of a Sources, read as the API reads a bundle."""

    def __init__(self, sources: Sources, tmp_path: Path):
        self.sources, self.tmp_path = sources, tmp_path

    def resolve_source(self, ref):
        for data, reference in self.sources._made.values():
            if reference["sha256"] == ref.sha256:
                path = self.tmp_path / "bundle.tar"
                path.write_bytes(data)
                return bundle.info(path)
        raise BundleNotFound(ref.sha256)

    def exists(self, ref):
        return False


@pytest.mark.parametrize(
    "shape, entries",
    [
        ({"bundle": {"fault": 0.0}}, {"c0-build": shapes.REAL_ENTRY}),
        ({"bundle": {"fault": 1.0}}, {"c0-build": shapes.NO_RUN_ENTRY}),
        (
            {"chains": 2, "failing_chains": 1},
            {"c0-build": shapes.REAL_ENTRY, "c1-build": shapes.NO_RUN_ENTRY},
        ),
    ],
)
def test_the_submit_check_accepts_a_template_with_a_fault_in_its_bundle_or_its_chains(
    shape, entries, tmp_path
):
    sc = scenario(shapes=[{"name": "echo", "aggregate": "digest_list", **shape}])
    templates = Templates(sc)
    built = templates.of(PlannedCall(0, "acme", "acme", 0, 1, 0, 0))
    tasks = built.document["tasks"]
    assert {task: tasks[task]["params"]["entry"] for task in entries} == entries
    report = validate(
        json.dumps(built.document).encode(),
        limits_profile("ci"),
        UploadedSources(templates.sources, tmp_path),
    )
    assert [(i.code, i.path) for i in report.issues] == []


def test_every_variant_holds_the_module_with_no_run_class_and_differs_in_bytes():
    sources = Sources()
    first, second = sources.get("default", 0), sources.get("default", 1)
    assert first[1]["sha256"] != second[1]["sha256"]
    for data, _ in (first, second):
        assert shapes.NO_RUN_SOURCE in data


def test_every_variant_declares_the_checkpoint_format_paced_sim_writes():
    """A module whose bundle declares no formats reads none, so the resume of a checkpointed
    paced_sim task, after a worker or node loss, was refused as checkpoint_format_unreadable."""
    sources = Sources()
    for variant in (0, 1):
        data, _ = sources.get("default", variant)
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            declared = tar.extractfile(workload_bundle.FORMATS_FILE).read()
        assert FORMAT_VERSION in CheckpointFormats.model_validate_json(declared).reads
