"""A real script worker for the tests (Phase 8B): `python -m wocai.worker`
as a subprocess on a temporary socket — the same process boundary as
production, with no in-process shortcut."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path


def start_worker(sock: Path, projects_root: Path, *, envs_root: Path, wheels: Path) -> subprocess.Popen:
    env = {
        **os.environ,
        "WOCAI_WORKER_SOCKET": str(sock),
        "WOCAI_PROJECTS_ROOT": str(projects_root),
        "WOCAI_ENVS_ROOT": str(envs_root),
        # No network in a test (SPEC §13): uv installs from the local wheels.
        "WOCAI_UV_FIND_LINKS": str(wheels),
        "WOCAI_UV_OFFLINE": "1",
    }
    proc = subprocess.Popen([sys.executable, "-m", "wocai.worker"], env=env)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the worker exited with {proc.returncode}")
        if sock.exists() and post(sock, "/health", None)[0] == 200:
            return proc
        time.sleep(0.05)
    proc.kill()
    raise RuntimeError("the worker did not become healthy in 15 s")


def post(sock: Path, path: str, body: bytes | None, *, timeout: float = 30) -> tuple[int, bytes]:
    """One HTTP/1.1 request over the socket, stdlib only. GET when body is None.
    It sends `Connection: close` and reads until EOF, so a chunked answer
    arrives whole (`post_ndjson` removes the chunk frames)."""
    method = "GET" if body is None else "POST"
    payload = body or b""
    head = (
        f"{method} {path} HTTP/1.1\r\nHost: worker\r\nContent-Length: {len(payload)}\r\n"
        "Content-Type: application/json\r\nConnection: close\r\n\r\n"
    ).encode()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(str(sock))
            s.sendall(head + payload)
            data = b""
            while chunk := s.recv(65536):
                data += chunk
    except OSError:
        return 0, b""
    if not data:
        # The worker closed the connection mid-request (a shutdown, a run
        # cancel) before it wrote a single byte back. Not an answer to
        # parse — the same "nothing came back" case as the OSError above.
        return 0, b""
    status = int(data.split(b" ", 2)[1])
    return status, data.split(b"\r\n\r\n", 1)[1]


CRLF = b"\r\n"


def _dechunk(body: bytes) -> bytes:
    out = b""
    while body:
        size_line, _, rest = body.partition(CRLF)
        size = int(size_line.split(b";")[0], 16)
        if size == 0:
            break
        out += rest[:size]
        body = rest[size + 2:]
    return out


def post_ndjson(sock: Path, path: str, payload: dict) -> tuple[list[str], dict]:
    """POST, read the whole NDJSON answer: the log lines and the result.
    Asserts the status is 200 — a refusal is tested with `post`."""
    import json

    status, raw = post(sock, path, json.dumps(payload).encode(), timeout=120)
    assert status == 200, raw
    frames = [json.loads(line) for line in _dechunk(raw).splitlines() if line.strip()]
    assert "result" in frames[-1]
    return [frame["line"] for frame in frames[:-1]], frames[-1]["result"]


def ready_venv(sock: Path, project_root: Path) -> None:
    """An empty environment for a test that only needs /run to work."""
    (project_root / "environment").mkdir(parents=True, exist_ok=True)
    (project_root / "environment" / "requirements.in").write_text("", encoding="utf-8")
    _, result = post_ndjson(sock, "/env/sync", {"project_root": str(project_root), "mode": "sync"})
    assert result["status"] == "ok", result


def worker_client():
    """The app's client, pointed at the session worker (`script_worker`)."""
    from wocai.runtime.worker_client import WorkerClient

    return WorkerClient(socket=Path(os.environ["WOCAI_WORKER_SOCKET"]))
