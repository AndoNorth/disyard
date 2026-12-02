"""A database with the connection slots a test module declares in MAX_CONNECTIONS, as appdb sets
them on the cluster."""

import pytest
from dsy_migrate import fixtures


@pytest.fixture(scope="module")
def appdb_server(t1, request):
    command = (*fixtures.TELEMETRY_OFF, "-c", f"max_connections={request.module.MAX_CONNECTIONS}")
    with t1.container(
        fixtures.IMAGE,
        ports={0: 5432},
        command=command,
        env={"POSTGRES_PASSWORD": fixtures.PASSWORD},
    ) as container:
        fixtures._connect(container.host_ports[0]).close()
        yield container.host_ports[0]
