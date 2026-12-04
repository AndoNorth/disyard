# dsy-faults

The failure scenario library of epic #15: the `Cluster` interface that a scenario calls to inject a fault, a `FakeCluster` that follows it, and the loader of the [scenario contract](../../contracts/scenario/README.md).

`dsy_faults.cluster.Cluster` is the interface, and `dsy_faults.fake.FakeCluster` is its in-memory stand-in for tests that need no cluster.
`KubeCluster` (`kube.py`) and `DockerCluster` (`docker.py`) are the real wrappers; until lane I writes them they raise `NotImplementedError` naming the owner.
`packages/faults/tests/test_cluster_contract.py` is one contract test that every `Cluster` runs, so the fake cannot drift from the real wrappers.
