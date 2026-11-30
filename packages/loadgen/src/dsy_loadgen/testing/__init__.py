"""Test doubles that the lanes of the load generator share."""

from .fake_api import FakeApi, FakeJob
from .store import FakeStore

__all__ = ["FakeApi", "FakeJob", "FakeStore"]
