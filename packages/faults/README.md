# dsy-faults

The failure scenario library: the `Cluster` interface that a scenario calls to inject a fault, a `FakeCluster` that follows it, and the loader of the [scenario contract](../../contracts/scenario/README.md).

`dsy_faults.cluster.Cluster` is the interface, and `dsy_faults.fake.FakeCluster` is its in-memory stand-in for tests that need no cluster.
`KubeCluster` (`kube.py`) and `DockerCluster` (`docker.py`) are the real wrappers: every call needs `DSY_CLUSTER_LOCK_HELD` (so `LockNotHeld` otherwise, with no command run) and a cluster `just up` started, and a container without the cluster's label raises `ForeignCluster`. Their tests against a real cluster carry the `failure` marker and run under `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1`.
`dsy_faults.testing.ClusterContract` is one contract test that every `Cluster` runs (`tests/test_cluster_contract.py` runs it against the fake), so the fake cannot drift from the real wrappers.
`dsy_faults.batches` closes what a scenario submitted: the runner names a file per scenario in `DSY_FAILURES_BATCHES`, every batch submit of the acceptance clients notes its tenant and batch key there before it sends, and after the test ends, however it ends, the runner cancels each batch with a job open and waits until none is.
