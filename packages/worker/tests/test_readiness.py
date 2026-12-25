"""The worker answers its readiness over HTTP from the ready file, so the kubelet's probe needs no
process in the worker's container, which a task's child may hold at its memory limit."""

import asyncio
import http.client

from dsy_worker.readiness import PATH, serve_ready


def status(port: int, path: str) -> int:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path)
        return connection.getresponse().status
    finally:
        connection.close()


def test_answers_whether_the_ready_file_exists(tmp_path):
    ready = tmp_path / "ready"

    async def body():
        server = await serve_ready("127.0.0.1", 0, ready)
        port = server.sockets[0].getsockname()[1]
        async with server:
            seen = [await asyncio.to_thread(status, port, PATH)]
            ready.touch()
            seen.append(await asyncio.to_thread(status, port, PATH))
            seen.append(await asyncio.to_thread(status, port, "/metrics"))
            ready.unlink()
            seen.append(await asyncio.to_thread(status, port, PATH))
        return seen

    assert asyncio.run(asyncio.wait_for(body(), 30)) == [503, 200, 404, 503]
