# dsy-faults

The failure scenario library: the `Cluster` interface that a scenario calls to inject a fault, a `FakeCluster` that follows it, and the loader of the [scenario contract](../../contracts/scenario/README.md).

`dsy_faults.cluster.Cluster` is the interface, and `dsy_faults.fake.FakeCluster` is its in-memory stand-in for tests that need no cluster.
`KubeCluster` (`kube.py`) and `DockerCluster` (`docker.py`) are the real wrappers; until they are written they raise `NotImplementedError` naming the owner.
`dsy_faults.testing.ClusterContract` is one contract test that every `Cluster` runs (`tests/test_cluster_contract.py` runs it against the fake), so the fake cannot drift from the real wrappers.
