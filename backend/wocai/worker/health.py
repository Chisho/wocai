"""`python -m wocai.worker.health`: exit 0 when the worker answers
GET /health over its socket, 1 otherwise. Stdlib only: the image has no
curl, and the image's own HEALTHCHECK probes the app's port."""

from __future__ import annotations

import os
import socket
import sys


def main() -> int:
    path = os.environ.get("WOCAI_WORKER_SOCKET", "/run/wocai/worker.sock")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(path)
            s.sendall(b"GET /health HTTP/1.1\r\nHost: worker\r\nConnection: close\r\n\r\n")
            answer = s.recv(64)
    except OSError:
        return 1
    return 0 if answer.startswith(b"HTTP/1.1 200") else 1


if __name__ == "__main__":
    sys.exit(main())
