"""The job of the scenarios must let a resume read the checkpoints its guest writes: a bundle that
declares no checkpoint formats made the first run end in checkpoint_format_unreadable."""

import io
import json
import tarfile

from dsy_acceptance.checkpoint import KILL_AT
from dsy_acceptance.checkpoint.corrupt_head import SEGMENT_S
from dsy_acceptance.checkpoint.job import paced_job, source_bundle
from dsy_workloads import bundle


def test_the_bundle_declares_the_formats_paced_sim_writes():
    with tarfile.open(fileobj=io.BytesIO(source_bundle("v")), mode="r") as tar:
        declared = json.loads(tar.extractfile(bundle.FORMATS_FILE).read())
    assert declared == {"reads": [1], "writes": [1]}


def test_the_simulate_task_checkpoints_every_interval_of_a_ten_minute_job():
    task = paced_job({"uri": "s3://dsy-sources/x"})["tasks"]["sim"]
    assert (task["checkpoint"], task["checkpoint_interval_s"]) == (True, 60)
    assert task["params"]["workload"] == "paced_sim"
    assert task["params"]["args"]["sim_seconds"] / task["params"]["args"]["pace"] == 600


def test_a_bundle_declares_the_formats_it_is_given_in_place_of_the_librarys():
    both = {"reads": [1, 2], "writes": [1]}
    with tarfile.open(fileobj=io.BytesIO(source_bundle("v", formats=both)), mode="r") as tar:
        assert json.loads(tar.extractfile(bundle.FORMATS_FILE).read()) == both


def test_the_corrupt_head_job_ends_two_segments_before_its_kill():
    # The workflow holds a checkpoint only from a segment or attempt end, so a kill with fewer
    # behind it leaves the head alone and its corruption falls back to the start.
    task = paced_job({"uri": "s3://dsy-sources/x"}, segment_s=SEGMENT_S)["tasks"]["sim"]
    real_s = task["params"]["args"]["sim_seconds"] / task["params"]["args"]["pace"]
    assert task["checkpoint_interval_s"] <= task["segment_s"]
    assert 2 * task["segment_s"] < KILL_AT * real_s
