"""The objects behind a fake API: uploads by hash and result objects by reference, with the count of
reads of each, so a test can prove that a command read nothing."""

import hashlib
import threading
from collections import Counter


class FakeStore:
    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}
        self._lock = threading.Lock()
        self.reads: Counter[str] = Counter()

    def put(self, uri: str, data: bytes) -> bool:
        """Stores the bytes under the uri, and says whether the uri was new."""
        with self._lock:
            new = uri not in self._objects
            self._objects[uri] = data
            return new

    def has(self, uri: str) -> bool:
        with self._lock:
            return uri in self._objects

    def get(self, uri: str) -> bytes:
        """The bytes under the uri, counted as one read. Raises KeyError for a uri never stored."""
        with self._lock:
            data = self._objects[uri]
            self.reads[uri] += 1
            return data

    @property
    def read_count(self) -> int:
        return self.reads.total()


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
