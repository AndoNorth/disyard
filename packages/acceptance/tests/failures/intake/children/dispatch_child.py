"""The dispatch API as `python -m dsy_dispatchapi.service` runs it, over a store kept in a
directory and a gateway that records its signals, with the real broker of the test. One step named
by CRASH_STEP blocks once it has run (gate.py), and the test kills the process there.

The patches wrap the code under test and call it unchanged first, so the process is in the state
that the step leaves.
"""

import hashlib
import logging
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import gate  # noqa: E402
from dsy_artifactclient.client import Head, as_reference  # noqa: E402
from dsy_artifactclient.errors import ArtifactNotFound  # noqa: E402
from dsy_artifactclient.keys import content_key, uri_of  # noqa: E402
from dsy_events.models import ContentReference  # noqa: E402

STORE_ENV = "CRASH_STORE_DIR"
SIGNALS_ENV = "CRASH_SIGNALS"
MANIFEST_MARK = "manifest.written"


class DirStore:
    """The calls of the service's store client, over one file per content hash."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def put_content(self, source, kind, name, *, conn=None, job_id=None, deadline=None):
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as spool:
            if isinstance(source, bytes):
                spool.write(source)
            else:
                with open(source, "rb") as read:
                    shutil.copyfileobj(read, spool)
        sha256 = hashlib.sha256(Path(spool.name).read_bytes()).hexdigest()
        path = self.root / sha256
        os.replace(spool.name, path)
        if kind == "manifest":
            (self.root / MANIFEST_MARK).touch()
        return ContentReference(
            uri=uri_of(kind, content_key(kind, sha256)),
            sha256=sha256,
            size=path.stat().st_size,
            name=name,
            kind=kind,
        )

    def head(self, reference, **_) -> Head:
        return Head(size=self._path(reference).stat().st_size, etag=None)

    def get(self, reference, dest, **_) -> None:
        shutil.copyfile(self._path(reference), dest)

    def get_bytes(self, reference, max_bytes: int, **_) -> bytes:
        return self._path(reference).read_bytes()[: max_bytes + 1]

    def _path(self, reference) -> Path:
        path = self.root / as_reference(reference).sha256
        if not path.exists():
            raise ArtifactNotFound(as_reference(reference).uri)
        return path


class RecordingGateway:
    """Every job has a workflow that takes each signal, and each signal is appended to a file."""

    def exists(self, job_id: str) -> bool:
        return False

    def signal(self, job_id, name, signal) -> None:
        if os.environ.get(gate.STEP_ENV) == "grant":
            # A granted request stays undelivered until the process is killed.
            threading.Event().wait()
        gate.append(os.environ[SIGNALS_ENV], f"{job_id} {name} {signal.control_seq}")

    def status(self, job_id: str):
        raise LookupError(job_id)


def patch() -> None:
    from dsy_dispatchapi import control, publish, submit

    def after(owner, name, step, only=None):
        original = getattr(owner, name)

        def wrapped(*args, **kwargs):
            result = original(*args, **kwargs)
            if only is None or only(args):
                gate.reached(step)
            return result

        setattr(owner, name, wrapped)

    after(submit._Call, "_put_manifest", "manifest")
    after(submit._Call, "_link", "links")
    after(submit._Call, "_insert", "rows")
    after(
        submit._Call,
        "_write",
        "answer",
        only=lambda a: a[1:] and type(a[1]).__name__ == "EntryAnswer",
    )
    after(control, "control_job", "grant")

    receipt = publish.Publisher._receipt

    def before_receipt(self, conn, event):
        gate.reached("publish")
        receipt(self, conn, event)
        gate.reached("receipt")

    publish.Publisher._receipt = before_receipt


def main() -> None:
    from dsy_broker.client import connect
    from dsy_broker.tenancy import load
    from dsy_dispatchapi.service import Config, Service, run

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        filename=os.environ.get("CRASH_LOG"),
    )
    patch()
    config = Config.from_env(os.environ)
    store = DirStore(Path(os.environ[STORE_ENV]))
    run(Service(config, load(config.tenancy_profile), store, RecordingGateway(), connect))


if __name__ == "__main__":
    main()
