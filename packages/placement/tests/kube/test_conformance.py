"""What the reader and the snapshotter assume of the API server's answers, run over `FakeApi` by
default and over the real API server of a running cluster with `-m cluster`, so the fake answers in
the shapes the real server answers."""

from dsy_placement import kube, snapshot
from dsy_workflow.contract import naming


def test_nodes_carry_a_pool_label_and_allocatable_figures(reader):
    nodes = reader.nodes()

    assert nodes["items"]
    for item in nodes["items"]:
        assert item["metadata"]["name"]
        assert item["metadata"]["labels"][kube.topology()["pool_label"]] in kube.topology()["pools"]
        for figure in ("cpu", "memory"):
            assert snapshot.quantity(item["status"]["allocatable"][figure]) > 0


def test_pods_are_live_and_say_what_they_request(reader):
    pods = reader.pods()

    assert pods["items"]
    for item in pods["items"]:
        assert item["metadata"]["name"] and item["metadata"]["namespace"]
        assert item["status"]["phase"] not in snapshot.FINISHED
        for container in item["spec"]["containers"]:
            for figure in container.get("resources", {}).get("requests", {}).values():
                assert snapshot.quantity(figure) >= 0


def test_snapshotter_builds_a_pool_snapshot(reader):
    snapshotter = kube.Snapshotter(reader, every_s=60)
    snapshotter.read()
    current, age_s, error = snapshotter.current()

    assert error is None and age_s is not None
    assert set(current.pools) == set(naming().pools)
    compile_pool = current.pools["compile"]
    assert compile_pool.nodes and compile_pool.allocatable_cpu_milli > 0
