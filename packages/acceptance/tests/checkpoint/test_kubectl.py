"""The pod commands of the scenarios."""

import json

from dsy_acceptance.checkpoint import kubectl


def test_a_graceful_delete_keeps_the_grace_period_of_the_pod():
    assert kubectl.delete_argv("dsy-workers", "simulate-worker-1", None) == [
        "--namespace",
        "dsy-workers",
        "delete",
        "pod",
        "simulate-worker-1",
        "--wait=false",
    ]


def test_a_hard_delete_is_forced_at_grace_zero():
    assert kubectl.delete_argv("dsy-workers", "simulate-worker-1", 0) == [
        "--namespace",
        "dsy-workers",
        "delete",
        "pod",
        "simulate-worker-1",
        "--wait=false",
        "--grace-period=0",
        "--force",
    ]


def pod(name: str, ready: bool, deleting: bool = False) -> dict:
    meta = {"name": name, **({"deletionTimestamp": "2026-12-08T13:00:00Z"} if deleting else {})}
    status = {"conditions": [{"type": "Ready", "status": "True" if ready else "False"}]}
    return {"metadata": meta, "status": status}


def test_the_replacement_is_the_ready_pod_that_is_not_being_deleted(monkeypatch):
    items = [pod("simulate-worker-old", True, deleting=True), pod("simulate-worker-new", False)]
    monkeypatch.setattr(kubectl, "run_kubectl", lambda *a: json.dumps({"items": items}))
    assert kubectl.ready_pods("dsy-workers", "x=y") == []
    items.append(pod("simulate-worker-up", True))
    assert kubectl.ready_pods("dsy-workers", "x=y") == ["simulate-worker-up"]
    assert (
        kubectl.wait_replacement("dsy-workers", "x=y", "simulate-worker-old", 1.0)
        == "simulate-worker-up"
    )
