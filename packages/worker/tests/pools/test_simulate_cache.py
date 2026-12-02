"""The module cache of the simulate path stays within its budget, so a pod whose jobs each bring a
component of their own is not evicted for the size of its scratch volume."""

import asyncio
import os
from datetime import UTC, datetime, timedelta

import pytest
from dsy_runtime.run import _marker
from dsy_worker.pools import Context, simulate

MIB = 1024 * 1024
SLOT_MIB = 512


@pytest.fixture
def pod(tmp_path):
    """A scratch root, a component and the calls `_guest` makes to `_warm`."""
    component = tmp_path / "component.wasm"
    component.write_bytes(b"\0asm")
    warm_ups = []

    async def warm(component, scratch, cache):
        warm_ups.append(component)

    async def no_guest(*args, **kwargs):
        raise OSError("no guest in this test")

    simulate._warm, original = warm, simulate._warm
    simulate._run, run = no_guest, simulate._run
    yield tmp_path, component, warm_ups
    simulate._warm, simulate._run = original, run


def fill(cache, mib):
    entry = cache / "wasmtime" / "entry"
    entry.parent.mkdir(parents=True, exist_ok=True)
    with open(entry, "wb") as f:
        os.truncate(f.fileno(), mib * MIB)


def mark_warm(component, cache):
    marker = _marker(component, cache)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    return marker


def guest(component, scratch):
    work = scratch / simulate.TASK
    work.mkdir(parents=True, exist_ok=True)
    input_file = work / "input.json"
    input_file.write_text("{}")
    context = Context(store=None, scratch=scratch, slot_memory_mib=SLOT_MIB)
    deadline = datetime.now(UTC) + timedelta(seconds=60)
    return asyncio.run(simulate._guest(component, input_file, work, context, 256, deadline))


def test_cache_within_budget_keeps_its_markers_and_skips_the_warm_up(pod):
    scratch, component, warm_ups = pod
    cache = scratch / simulate.MODULES
    fill(cache, simulate.MODULES_BUDGET_MIB - 1)
    marker = mark_warm(component, cache)
    guest(component, scratch)
    assert warm_ups == []
    assert marker.exists()


def test_cache_over_budget_is_emptied_before_the_next_warm_up(pod):
    scratch, component, warm_ups = pod
    cache = scratch / simulate.MODULES
    fill(cache, simulate.MODULES_BUDGET_MIB + 1)
    other = scratch / "other.wasm"
    other.write_bytes(b"\0asm\1")
    stale = mark_warm(other, cache)
    guest(component, scratch)
    assert warm_ups == [component]
    assert not (cache / "wasmtime").exists()
    assert not stale.exists()


def test_cache_over_budget_is_kept_while_the_component_is_warm(pod):
    scratch, component, warm_ups = pod
    cache = scratch / simulate.MODULES
    fill(cache, simulate.MODULES_BUDGET_MIB + 1)
    marker = mark_warm(component, cache)
    guest(component, scratch)
    assert warm_ups == []
    assert marker.exists()
