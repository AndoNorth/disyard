"""The object store of the cluster as a scenario sees it: taken away and brought back, and an
object of it damaged and restored."""

import hashlib
import subprocess
from dataclasses import dataclass

from dsy_clusterkit import INFRA, store_credentials
from dsy_faults.bounds import REPO_ROOT
from dsy_storecheck.s3 import client, outcome

from ...smoke import forwarded

OUTAGE = REPO_ROOT / "scripts/artifacts/store-outage.sh"
FLIP = 0xFF


def outage(action: str) -> str:
    """`stop` or `start`: the store scaled to 0 and gone, or scaled to 1 and ready. The script
    keeps the data volume, so a stopped store comes back with every object."""
    done = subprocess.run([str(OUTAGE), action], capture_output=True, text=True, cwd=REPO_ROOT)
    if done.returncode != 0:
        raise RuntimeError(f"store-outage.sh {action} exited {done.returncode}: {done.stderr}")
    return done.stdout.strip()


def split(uri: str) -> tuple[str, str]:
    bucket, _, key = uri.removeprefix("s3://").partition("/")
    return bucket, key


@dataclass(frozen=True)
class Damage:
    uri: str
    byte: int  # the flipped byte, or -1 for an object that was deleted
    sha256_before: str
    original: bytes


def damage(uri: str, role: str = "submit", reader: str | None = None) -> Damage:
    """Inverts the middle byte of the object under its own key, writing as `role` and reading as
    `reader` when the role that may write the bucket may not read it, and keeps the original so
    the object can be restored."""
    bucket, key = split(uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        credentials = store_credentials()
        read = client(f"http://{address}", credentials[reader or role])
        write = client(f"http://{address}", credentials[role])
        body = bytearray(read.get_object(Bucket=bucket, Key=key)["Body"].read())
        original = bytes(body)
        at = len(body) // 2
        body[at] ^= FLIP
        write.put_object(Bucket=bucket, Key=key, Body=bytes(body))
    return Damage(uri, at, hashlib.sha256(original).hexdigest(), original)


def remove(uri: str, remover: str, reader: str) -> Damage:
    """Deletes the object under its own key, as `remover` signs, and keeps the original that
    `reader` fetched first so the object can be restored."""
    bucket, key = split(uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        credentials = store_credentials()
        read = client(f"http://{address}", credentials[reader])
        original = read.get_object(Bucket=bucket, Key=key)["Body"].read()
        client(f"http://{address}", credentials[remover]).delete_object(Bucket=bucket, Key=key)
    return Damage(uri, -1, hashlib.sha256(original).hexdigest(), original)


def read_text(uri: str, role: str) -> str:
    bucket, key = split(uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        s3 = client(f"http://{address}", store_credentials()[role])
        return s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()


def restore(done: Damage, role: str = "submit", reader: str | None = None) -> bool:
    """Writes the original bytes back and reads them again: whether the object is intact."""
    bucket, key = split(done.uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        credentials = store_credentials()
        write = client(f"http://{address}", credentials[role])
        read = client(f"http://{address}", credentials[reader or role])
        write.put_object(Bucket=bucket, Key=key, Body=done.original)
        back = read.get_object(Bucket=bucket, Key=key)["Body"].read()
    return hashlib.sha256(back).hexdigest() == done.sha256_before


def holds_its_key(uri: str, role: str) -> bool:
    """Whether the object of a content-addressed uri hashes to the last part of its key."""
    bucket, key = split(uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        s3 = client(f"http://{address}", store_credentials()[role])
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    return hashlib.sha256(body).hexdigest() == key.rsplit("/", 1)[-1]


def write_outcome(uri: str, role: str, body: bytes) -> str:
    """Whether a put of the object signed as `role` is `allowed`, `refused` or an `error:<code>`."""
    bucket, key = split(uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        s3 = client(f"http://{address}", store_credentials()[role])
        return outcome(lambda: s3.put_object(Bucket=bucket, Key=key, Body=body))


def exists(uri: str, role: str) -> bool:
    bucket, key = split(uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        s3 = client(f"http://{address}", store_credentials()[role])
        listed = s3.list_objects_v2(Bucket=bucket, Prefix=key).get("Contents", [])
    return any(item["Key"] == key for item in listed)


def delete(uri: str, role: str) -> None:
    bucket, key = split(uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        client(f"http://{address}", store_credentials()[role]).delete_object(Bucket=bucket, Key=key)
