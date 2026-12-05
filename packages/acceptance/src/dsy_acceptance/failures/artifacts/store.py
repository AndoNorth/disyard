"""The object store of the cluster as a scenario sees it: taken away and brought back, and an
object of it damaged and restored."""

import hashlib
import subprocess
from dataclasses import dataclass

from dsy_clusterkit import INFRA, store_credentials
from dsy_faults.bounds import REPO_ROOT
from dsy_storecheck.s3 import client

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
    byte: int
    sha256_before: str
    original: bytes


def damage(uri: str, role: str = "submit") -> Damage:
    """Inverts the middle byte of the object under its own key, as `role` signs, and keeps the
    original so the object can be restored."""
    bucket, key = split(uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        s3 = client(f"http://{address}", store_credentials()[role])
        body = bytearray(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
        original = bytes(body)
        at = len(body) // 2
        body[at] ^= FLIP
        s3.put_object(Bucket=bucket, Key=key, Body=bytes(body))
    return Damage(uri, at, hashlib.sha256(original).hexdigest(), original)


def restore(done: Damage, role: str = "submit") -> bool:
    """Writes the original bytes back and reads them again: whether the object is intact."""
    bucket, key = split(done.uri)
    with forwarded(INFRA, "svc/objectstore", 8333) as address:
        s3 = client(f"http://{address}", store_credentials()[role])
        s3.put_object(Bucket=bucket, Key=key, Body=done.original)
        back = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    return hashlib.sha256(back).hexdigest() == done.sha256_before
