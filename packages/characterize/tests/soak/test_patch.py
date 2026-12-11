"""Intent: the soak's deliberate pause resumes the 60 h job with a committed patch template. The
template is the one the long preset and the patched bundle build today, the dispatch API's checks
take it as a patch of the job that the soak submits with the seeded fault in its bundle, and the
module it compiles reads the checkpoint format `paced_sim` wrote before the pause."""

import io
import json
import tarfile
import tempfile
from pathlib import Path

from dsy_characterize.soak import patch
from dsy_characterize.soak.fault import FaultedSources
from dsy_characterize.soak.scenario import load
from dsy_compile import bundle as compile_bundle
from dsy_dispatchapi.service import limits_profile
from dsy_jobcheck import validate
from dsy_jobpatch import patch_check
from dsy_loadgen.client import build_template
from dsy_loadgen.verify import seed_of
from dsy_plan import bind, compile_plan
from dsy_runtime.models import CheckpointFormats
from dsy_workloads import bundle as workload_bundle
from dsy_workloads.paced_sim import FORMAT_VERSION


class Bundles:
    """The validator's resolver over bundle bytes, read as the API's resolver reads a stored
    bundle."""

    def __init__(self, *bundles: bytes):
        self.bundles = {patch.reference(data)["sha256"]: data for data in bundles}

    def resolve_source(self, ref):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / compile_bundle.NAME
            path.write_bytes(self.bundles[ref.sha256])
            return compile_bundle.info(path)

    def exists(self, ref):
        return False


def plan_of(template: dict, resolver, profile, seed: int):
    """The template validated, compiled and bound to the job's params, as the resume route of the
    API prepares each side of the patch check."""
    report = validate(json.dumps(template).encode(), profile, resolver)
    assert report.ok, report.issues
    return bind(compile_plan(report.document, profile), {"seed": seed, "parameters": {}}, profile)


def test_the_committed_template_is_the_one_the_long_preset_and_the_patched_bundle_build():
    assert json.loads(patch.TEMPLATE.read_text()) == patch.build(), (
        "the workload library changed: write the template again with "
        "`nix develop -c uv run --frozen python -m dsy_characterize.soak.patch`"
    )


def test_the_api_takes_the_template_as_a_patch_of_the_60_hour_job_that_recompiles_its_build():
    scenario = load(patch.LONG_PRESET)
    [shape] = scenario.shapes
    # The soak submits the job on the load's bundle with the seeded fault in it.
    job_bundle, job_source = FaultedSources(1_797_000_000).get(shape.bundle.name, 0)
    patched_bundle = patch.bundle_bytes()
    resolver, profile = Bundles(job_bundle, patched_bundle), limits_profile()
    seed = seed_of(scenario.seed, 0)

    submitted = plan_of(build_template(shape, job_source, False), resolver, profile, seed)
    patched = plan_of(json.loads(patch.TEMPLATE.read_text()), resolver, profile, seed)
    # At the pause the build has completed and the simulate task holds its checkpoint.
    report = patch_check(submitted, patched, {"c0-build"})

    assert report.compatible, report.issues
    assert report.recompile == ("c0-build",)
    assert report.changed == ()


def test_the_patched_module_reads_the_checkpoint_format_paced_sim_writes():
    template = json.loads(patch.TEMPLATE.read_text())
    [named] = patch.sources(template)
    data = patch.bundle_bytes()
    assert patch.reference(data)["sha256"] == named
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        declared = tar.extractfile(workload_bundle.FORMATS_FILE).read()
    assert FORMAT_VERSION in CheckpointFormats.model_validate_json(declared).reads
