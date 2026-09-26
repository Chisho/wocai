"""`python -m wocai.worker`: make the envs folders, bind the socket (mode
0600) and serve."""

from __future__ import annotations

import os
import socket
from pathlib import Path

import uvicorn

from wocai.worker.app import create_app


def main() -> None:
    sock_path = Path(os.environ.get("WOCAI_WORKER_SOCKET", "/run/wocai/worker.sock"))
    projects_root = Path(os.environ.get("WOCAI_PROJECTS_ROOT", "/data/projects"))
    envs_root = Path(os.environ.get("WOCAI_ENVS_ROOT", "/data/envs"))
    python = Path(os.environ.get("WOCAI_ENV_PYTHON", "/usr/local/bin/python3.12"))
    (envs_root / "venvs").mkdir(parents=True, exist_ok=True)
    (envs_root / "cache").mkdir(parents=True, exist_ok=True)
    sock_path.unlink(missing_ok=True)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    # umask at bind time, not a chmod after it: no moment exists in which
    # the socket is open to other users.
    previous = os.umask(0o177)
    try:
        sock.bind(str(sock_path))
    finally:
        os.umask(previous)
    config = uvicorn.Config(
        create_app(projects_root=projects_root, envs_root=envs_root, python=python),
        lifespan="on",
        log_level="info",
        timeout_graceful_shutdown=3,
    )
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
