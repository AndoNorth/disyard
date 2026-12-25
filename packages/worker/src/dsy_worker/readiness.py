"""The worker's readiness over HTTP: `GET /readyz` answers 200 while the ready file exists and 503
otherwise, so a probe reads the ready file without starting a process in the container.

A process an exec probe starts is charged to the container's memory. While a task's child holds the
container at its limit, that process's allocation can invoke the OOM killer while the killed child
is still freeing its memory, and the kernel then takes the worker as its next choice. A kubelet's
HTTP probe runs outside the container.
"""

import asyncio
from contextlib import suppress
from functools import partial
from pathlib import Path

STUBBED = ()

PATH = "/readyz"
# How long a request may take to arrive, and the most header lines read from it, so a slow or
# endless request never holds a connection open.
READ_S = 5.0
HEADER_LINES = 100


async def serve_ready(host: str, port: int, ready_file: Path) -> asyncio.Server:
    """Answers the readiness of `ready_file` on host:port until the server is closed."""
    return await asyncio.start_server(partial(_answer, ready_file), host, port)


async def _answer(
    ready_file: Path, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    try:
        async with asyncio.timeout(READ_S):
            request = (await reader.readline()).split()
            # The whole request is read first: closing a socket with unread bytes resets the
            # connection, which can drop the answer before the peer reads it.
            for _ in range(HEADER_LINES):
                if not (await reader.readline()).strip():
                    break
        writer.write(_response(request, ready_file))
        await writer.drain()
    except (TimeoutError, ConnectionError, ValueError):
        pass
    finally:
        writer.close()
        with suppress(ConnectionError):
            await writer.wait_closed()


def _response(request: list[bytes], ready_file: Path) -> bytes:
    if request[:2] != [b"GET", PATH.encode()]:
        status = "404 Not Found"
    elif ready_file.exists():
        status = "200 OK"
    else:
        status = "503 Service Unavailable"
    return f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
