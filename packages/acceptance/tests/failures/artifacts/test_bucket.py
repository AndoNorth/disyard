"""A pod's credentials writing a bucket their role does not grant a write to. The record is one
of the catalogue; `just failures -k bucket_write_role` runs it."""

import uuid

from dsy_acceptance.failures.artifacts import cluster_reads as reads
from dsy_acceptance.failures.artifacts import store
from dsy_acceptance.failures.artifacts.scenario import Run
from dsy_storecheck.s3 import ALLOWED, REFUSED

BUCKET = "dsy-components"
DENIED = ("", "PUT")


def test_bucket_write_role():
    with Run("bucket_write_role") as run:
        uri = f"s3://{BUCKET}/failures/{uuid.uuid4()}/probe.bin"
        body = b"written by a role that has no put grant"
        control_written = False
        try:
            before = reads.store_request_counts()
            refused = store.write_outcome(uri, "simulate", body)
            after = reads.store_request_counts()
            requests = after.get(DENIED, 0) - before.get(DENIED, 0)
            present = store.exists(uri, "workflow")
            run.observe(
                f"the simulate role's put of {uri}: {refused}; the store counted {requests} "
                f"refused request(s); the object is present afterwards: {present}"
            )
            allowed = store.write_outcome(uri, "compile", body)
            control_written = allowed == ALLOWED
            stored = control_written and store.exists(uri, "workflow")
            run.observe(
                f"control: the compile role's put of the same key: {allowed}; present: {stored}"
            )
        finally:
            if control_written:
                store.delete(uri, "reaper")
                run.observe(
                    f"cleanup: the control object is removed: {not store.exists(uri, 'reaper')}"
                )
        run.conclude(
            "pass" if refused == REFUSED and requests == 1 and not present and stored else "fail",
            {"no_job_lost": True, "no_job_doubled": True},
        )
