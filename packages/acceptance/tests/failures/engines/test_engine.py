"""The six engine outage scenarios of the catalogue, each run against the cluster by
`just failures -k <id>`, which names the test and reads the record it writes."""

import pytest
from dsy_acceptance.failures.engines.live import perform


@pytest.mark.timeout(3600)
def test_engine_temporal_short():
    perform("engine_temporal_short")


@pytest.mark.timeout(3600)
def test_engine_temporal_long():
    perform("engine_temporal_long")


@pytest.mark.timeout(3600)
def test_engine_appdb_short():
    perform("engine_appdb_short")


@pytest.mark.timeout(3600)
def test_engine_appdb_long():
    perform("engine_appdb_long")


@pytest.mark.timeout(3600)
def test_engine_tempdb_short():
    perform("engine_tempdb_short")


@pytest.mark.timeout(3600)
def test_engine_tempdb_long():
    perform("engine_tempdb_long")
