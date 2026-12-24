"""The dispatch API wrapper that holds a crash window of the first submit chunk: it holds the first
chunk of a call whose rows are new, and neither a resent call nor the reconciler's publishes."""

import threading

import pytest
from dsy_acceptance.failures.intake import dispatch_pause
from dsy_dispatchapi import publish, submit


class Steps:
    """What the wrapped steps and the hold did, in order."""

    def __init__(self):
        self.events: list[str] = []
        self.said: list[str] = []


@pytest.fixture
def steps(monkeypatch):
    seen = Steps()

    def insert(self, jobs):
        seen.events.append(f"insert {jobs}")
        self.accepted = [j for j in jobs if j.startswith("new")]
        return []

    def receipt(self, conn, event):
        seen.events.append(f"receipt {event}")

    monkeypatch.setattr(submit._Call, "_insert", insert)
    monkeypatch.setattr(publish.Publisher, "_receipt", receipt)
    return seen


def install(step, steps):
    dispatch_pause.install(step, hold=lambda: steps.events.append("hold"), say=steps.said.append)


def call() -> submit._Call:
    return object.__new__(submit._Call)


def test_the_rows_step_holds_once_the_first_chunk_with_new_rows_is_inserted(steps):
    install("rows", steps)
    one = call()
    one._insert(["new-a"])
    one._insert(["new-b"])
    assert steps.events == ["insert ['new-a']", "hold", "insert ['new-b']"]
    assert steps.said == ["crash-window-pause step=rows held"]


def test_a_call_sent_again_is_not_held_in_its_later_chunks(steps):
    install("rows", steps)
    resent = call()
    resent._insert(["old-a"])
    resent._insert(["new-b"])
    assert "hold" not in steps.events
    assert steps.said == []


def test_the_publish_step_holds_the_first_receipt_of_the_first_chunk_on_entry(steps):
    install("publish", steps)
    one = call()
    one._insert(["new-a"])
    publisher = object.__new__(publish.Publisher)
    publisher._receipt(None, "e1")
    publisher._receipt(None, "e2")
    assert steps.events == ["insert ['new-a']", "hold", "receipt e1", "receipt e2"]
    assert steps.said == ["crash-window-pause step=publish held"]


def test_the_reconcilers_receipts_are_not_held_while_a_call_is_marked(steps):
    install("publish", steps)
    call()._insert(["new-a"])
    reconciler = threading.Thread(
        target=lambda: object.__new__(publish.Publisher)._receipt(None, "reconciled")
    )
    reconciler.start()
    reconciler.join()
    assert steps.events == ["insert ['new-a']", "receipt reconciled"]
    assert steps.said == []


def test_a_receipt_of_a_resent_call_is_not_held(steps):
    install("publish", steps)
    call()._insert(["old-a"])
    object.__new__(publish.Publisher)._receipt(None, "e1")
    assert "hold" not in steps.events


def test_a_step_the_wrapper_does_not_know_is_refused(steps):
    with pytest.raises(ValueError, match="answer"):
        install("answer", steps)
