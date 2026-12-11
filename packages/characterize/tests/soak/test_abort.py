"""Intent: a run whose slot count changed since its start stops as an infrastructure abort
(spec 24, Q.1: the slot counts are read back from the cluster and a drift aborts)."""

import pytest
from dsy_characterize.soak.abort import SoakAbort, check_slots, slot_drift


def test_no_change_is_no_drift():
    assert slot_drift({"simulate": 1, "compile": 2}, {"simulate": 1, "compile": 2}) == []


def test_a_changed_count_names_the_pool_and_both_counts():
    assert slot_drift({"simulate": 1, "compile": 2}, {"simulate": 2, "compile": 2}) == [
        "slots drifted: simulate had 1 at the start and 2 now"
    ]


def test_a_pool_that_vanished_or_appeared_is_drift():
    drift = slot_drift({"simulate": 1}, {"aggregate": 1})
    assert drift == [
        "slots drifted: aggregate had 0 at the start and 1 now",
        "slots drifted: simulate had 1 at the start and 0 now",
    ]


def test_check_slots_raises_with_the_drift_as_the_abort_evidence():
    with pytest.raises(SoakAbort) as stop:
        check_slots({"simulate": 1}, {"simulate": 0})
    assert stop.value.evidence == ["slots drifted: simulate had 1 at the start and 0 now"]
    check_slots({"simulate": 1}, {"simulate": 1})
