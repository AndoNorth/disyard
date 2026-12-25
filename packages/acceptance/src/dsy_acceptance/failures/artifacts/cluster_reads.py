"""Reads of the cluster that the compile and aggregate scenarios judge a run by: the pods of a
worker pool and the memory their cgroups count, the exit classes its attempts were counted under,
and the compile cache entries of the index."""

import json
import re
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass

import psycopg
from dsy_faults.alerts import forwarded

CONTEXT = "kind-dsy"
PROMETHEUS_TIMEOUT_S = 10


@dataclass(frozen=True)
class WorkerPod:
    name: str
    uid: str
    restarts: int


def worker_pods(selector: str) -> list[WorkerPod]:
    """The pods matching a label selector, with the restarts of their containers."""
    out = subprocess.run(
        ["kubectl", f"--context={CONTEXT}", "get", "pods", "-A", "-l", selector, "-o", "json"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [
        WorkerPod(
            item["metadata"]["name"],
            item["metadata"]["uid"],
            sum(c["restartCount"] for c in item["status"].get("containerStatuses", [])),
        )
        for item in json.loads(out)["items"]
    ]


NODE_READER = "dsy-node-reader"


@dataclass(frozen=True)
class Cgroup:
    """A cgroup on a node, read through the node-reader pod there (deploy/node-reader). A read runs
    in the reader and never in the pod the cgroup holds: a process started inside a cgroup held at
    its memory limit can be killed before it prints."""

    reader: str
    path: str

    def read(self, name: str) -> int:
        return int(_reader(self.reader, "cat", f"{self.path}/{name}"))


def pod_cgroups(selector: str, container: str) -> tuple[Cgroup, Cgroup]:
    """The cgroup of the one running pod a label selector matches, and that of its named container.
    The pod's cgroup counts the memory of all its containers and outlives a restart of one. Its
    limit also covers the init containers, so a container's own limit is read from the container's
    cgroup, which a restart of the container replaces."""
    items = json.loads(_kubectl("get", "pods", "-A", "-l", selector, "-o", "json"))["items"]
    running = [
        i
        for i in items
        if i["status"].get("phase") == "Running" and not i["metadata"].get("deletionTimestamp")
    ]
    if len(running) != 1:
        raise RuntimeError(f"{len(running)} running pods match {selector}, not one")
    pod = running[0]
    node = pod["spec"]["nodeName"]
    reader = _kubectl(
        "-n",
        NODE_READER,
        "get",
        "pods",
        "-l",
        "app=node-reader",
        "--field-selector",
        f"spec.nodeName={node},status.phase=Running",
        "-o",
        "jsonpath={.items[0].metadata.name}",
    ).strip()
    # The kubelet's systemd cgroup driver names a pod's slice after its uid with underscores, and
    # containerd names a container's scope beneath it after the container's id.
    slice_name = f"*pod{pod['metadata']['uid'].replace('-', '_')}.slice"
    found = _reader(
        reader, "find", "/sys/fs/cgroup", "-maxdepth", "4", "-type", "d", "-name", slice_name
    ).split()
    if len(found) != 1:
        raise RuntimeError(f"pod {pod['metadata']['name']} has {len(found)} cgroups on {node}")
    [status] = [s for s in pod["status"]["containerStatuses"] if s["name"] == container]
    scope = f"cri-containerd-{status['containerID'].removeprefix('containerd://')}.scope"
    return Cgroup(reader, found[0]), Cgroup(reader, f"{found[0]}/{scope}")


def _kubectl(*args: str) -> str:
    return subprocess.run(
        ["kubectl", f"--context={CONTEXT}", *args], capture_output=True, text=True, check=True
    ).stdout


def _reader(pod: str, *command: str) -> str:
    return _kubectl("-n", NODE_READER, "exec", pod, "-c", "reader", "--", *command)


def container_memory(deployment: str, namespace: str = "dsy-workers") -> tuple[str, str]:
    """The name of the first container of the deployment and the memory limit its template asks
    for, as Kubernetes writes it."""
    spec = json.loads(_kubectl("-n", namespace, "get", "deployment", deployment, "-o", "json"))
    container = spec["spec"]["template"]["spec"]["containers"][0]
    return container["name"], container["resources"]["limits"]["memory"]


def set_container_memory(
    deployment: str, container: str, memory: str, namespace: str = "dsy-workers"
) -> None:
    """Sets the memory request and limit of the container together, so the pod keeps its
    guaranteed class, and returns once the rollout has left only the new pod, ready."""
    memory_of = {"memory": memory}
    resources = {"requests": memory_of, "limits": memory_of}
    spec = {"containers": [{"name": container, "resources": resources}]}
    patch = {"spec": {"template": {"spec": spec}}}
    _kubectl("-n", namespace, "patch", "deployment", deployment, "-p", json.dumps(patch))
    until_rolled_out(deployment, namespace)


def until_rolled_out(deployment: str, namespace: str = "dsy-workers") -> None:
    """Returns once the deployment's last rollout has left only pods of its current template, all
    ready, and raises CalledProcessError when that takes longer than kubectl's 300 s."""
    _kubectl("-n", namespace, "rollout", "status", f"deployment/{deployment}", "--timeout=300s")


def exit_classes(pool: str) -> dict[str, float]:
    """The attempts of the pool counted so far, by the exit class the worker gave them."""
    query = f'sum by (exit_class) (dsy_worker_tasks_total{{pool="{pool}"}})'
    with forwarded(CONTEXT, "dsy-obs", "svc/prometheus", 9090) as address:
        url = f"{address.rstrip('/')}/api/v1/query?{urllib.parse.urlencode({'query': query})}"
        with urllib.request.urlopen(url, timeout=PROMETHEUS_TIMEOUT_S) as response:
            result = json.loads(response.read())["data"]["result"]
    return {item["metric"]["exit_class"]: float(item["value"][1]) for item in result}


@dataclass(frozen=True)
class CacheEntry:
    row_id: int
    wasm_uri: str
    key: str


def live_entries(conn: psycopg.Connection, source_key: str) -> list[CacheEntry]:
    """The live compile cache entries of a key, which at most one may be."""
    rows = conn.execute(
        "select row_id, wasm_uri, cache_key from artifact"
        " where kind = 'compile-cache' and cache_key = %s and deleted_at is null",
        (source_key,),
    ).fetchall()
    return [CacheEntry(*row) for row in rows]


def newest_entry(conn: psycopg.Connection, since) -> CacheEntry | None:
    """The newest live compile cache entry recorded at or after `since`."""
    row = conn.execute(
        "select row_id, wasm_uri, cache_key from artifact where kind = 'compile-cache'"
        " and deleted_at is null and created_at >= %s order by created_at desc limit 1",
        (since,),
    ).fetchone()
    return None if row is None else CacheEntry(*row)


STORE_METRICS = "wget -qO- http://$(hostname -i):9328/metrics"
_STORE_COUNT = re.compile(
    r'^SeaweedFS_s3_request_seconds_count\{bucket="([^"]*)",type="([A-Z]+)"\} (\d+)$', re.M
)


def parse_store_counts(metrics: str) -> dict[tuple[str, str], int]:
    return {(b, verb): int(n) for b, verb, n in _STORE_COUNT.findall(metrics)}


def store_request_counts() -> dict[tuple[str, str], int]:
    """The requests the object store counted since it started, by bucket and verb. A request it
    refused has no bucket, so it is counted under the empty one."""
    out = subprocess.run(
        [
            "kubectl",
            f"--context={CONTEXT}",
            "-n",
            "dsy-infra",
            "exec",
            "objectstore-0",
            "-c",
            "store",
            "--",
            "sh",
            "-c",
            STORE_METRICS,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return parse_store_counts(out)
