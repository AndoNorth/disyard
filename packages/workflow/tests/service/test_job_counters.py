"""The counters whose alerts read `increase` are served at 0 before their first event, since a
series born at 1 makes `increase` read 0 and the alert cannot fire."""

import re
import urllib.request

from dsy_jobstate import status_vocabulary
from dsy_obs import metrics
from dsy_servicekit.testing import free_port
from dsy_workflow.service import BUCKETS, start_job_counters

CLASSES = ("short", "long")


def test_every_job_end_series_is_served_at_zero_before_any_job_ends():
    port = free_port()
    runtime = metrics.runtime(f"127.0.0.1:{port}", BUCKETS)

    start_job_counters(runtime.metric_meter, "dsy")

    with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as response:
        text = response.read().decode()
    served = set(re.findall(r"^dsy_workflow_jobs_total{([^}]*)} 0$", text, re.MULTILINE))
    wanted = {
        (job_class, outcome) for job_class in CLASSES for outcome in status_vocabulary().terminal
    }
    assert wanted
    found = {
        (m["job_class"], m["outcome"])
        for labels in served
        if (m := dict(re.findall(r'(\w+)="([^"]*)"', labels)))
    }
    assert found == wanted
    for labels in served:
        assert 'namespace="dsy"' in labels
        assert 'workflow_type="JobWorkflow"' in labels
        assert 'task_queue="' in labels


def test_alert_counters_are_served_at_zero_with_the_labels_the_workflow_adds():
    port = free_port()
    runtime = metrics.runtime(f"127.0.0.1:{port}", BUCKETS)

    start_job_counters(runtime.metric_meter, "dsy")

    with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as response:
        text = response.read().decode()
    for name in (
        "dsy_workflow_reschedules_total",
        "dsy_workflow_pause_half_limit_total",
    ):
        (labels,) = re.findall(rf"^{name}{{([^}}]*)}} 0$", text, re.MULTILINE)
        assert 'namespace="dsy"' in labels
        assert 'workflow_type="JobWorkflow"' in labels
        assert 'task_queue="' in labels
    fallbacks = re.findall(
        r"^dsy_workflow_checkpoint_fallbacks_total{([^}]*)} 0$", text, re.MULTILINE
    )
    assert sorted(re.search(r'to="([^"]*)"', labels).group(1) for labels in fallbacks) == [
        "previous",
        "start",
    ]
