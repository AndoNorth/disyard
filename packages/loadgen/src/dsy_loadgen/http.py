"""The dispatch and control API over the standard library: a JSON request, and a chunked NDJSON
call whose answer is read by one thread while another sends the body, as the contract asks."""

import http.client
import json
import socket
import threading
import urllib.error
import urllib.request
from collections.abc import Iterable
from urllib.parse import urlsplit

CALL_TIMEOUT_S = 120.0


class HttpError(Exception):
    """A call the server refused before its answer, or an endpoint that cannot be reached."""


def request(
    url: str, method: str = "GET", body: bytes | None = None, timeout_s: float = CALL_TIMEOUT_S
) -> tuple[int, dict]:
    """The status and JSON body of one call."""
    call = urllib.request.Request(url, data=body, method=method)
    try:
        with urllib.request.urlopen(call, timeout=timeout_s) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")
    except (urllib.error.URLError, OSError) as error:
        raise HttpError(f"{url} unreachable: {error}") from error


def stream(url: str, lines: Iterable[bytes], timeout_s: float = CALL_TIMEOUT_S) -> list[dict]:
    """The answer lines of an NDJSON call. A connection the server drops returns the lines it
    answered, and a call refused before its answer raises HttpError."""
    parts = urlsplit(url)
    try:
        sock = socket.create_connection((parts.hostname, parts.port), timeout=timeout_s)
    except OSError as error:
        raise HttpError(f"{parts.netloc} unreachable: {error}") from error

    def send() -> None:
        try:
            sock.sendall(
                f"POST {parts.path} HTTP/1.1\r\nHost: {parts.netloc}\r\n"
                "Content-Type: application/x-ndjson\r\nTransfer-Encoding: chunked\r\n\r\n".encode()
            )
            for line in lines:
                sock.sendall(b"%x\r\n%b\r\n" % (len(line), line))
            sock.sendall(b"0\r\n\r\n")
        except OSError:
            # The server ended the call and closed, so the rest of the body has nowhere to go.
            pass

    sender = threading.Thread(target=send, daemon=True)
    sender.start()
    answers = []
    try:
        response = http.client.HTTPResponse(sock)
        response.begin()
        if response.status != 200:
            raise HttpError(f"{url} answered {response.status}: {response.read().decode()}")
        while text := response.readline():
            answers.append(json.loads(text))
    except (OSError, http.client.HTTPException):
        # The connection went with the server.
        pass
    finally:
        sender.join(timeout_s)
        sock.close()
    return answers
