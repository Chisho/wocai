"""The backend that the browser tests run against (TASK-046; copilot-local
design §12).

It is a test helper: no part of the app imports it. It starts the app
(`wocai.main`) on 127.0.0.1:8701 in this one process, on a new temporary
folder under %TEMP% that holds the projects root, the config root and the
export area. Copilot is the fake Copilot (tests/fake_copilot.py) in its
policy mode, started with the Python of the repo's .venv: it reads each
prompt file and plays the stage or the Assistant turn. No Copilot request
is spent.

It refuses to start when a root is relative, or is (or is in) the repo's
own config/, config-copilot/ or projects/ folder.

frontend/e2e/run.mjs starts it, from backend/:

    ..\\.venv\\Scripts\\python tests\\e2e_backend.py

It stops on Ctrl+C, and also when its standard input closes: run.mjs
closes it at the end, so the app stops its runs and turns and the
temporary folder is removed. If the process is killed, the folder stays
under %TEMP% (its name starts with `wocai-e2e-`).
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import uvicorn

from wocai.settings import REPO

APP_PORT = 8701
VENV_PYTHON = REPO / ".venv" / "Scripts" / "python.exe"
FAKE_COPILOT = Path(__file__).with_name("fake_copilot.py")
REAL_ROOTS = tuple(REPO / name for name in ("config", "config-copilot", "projects"))
"""The repo's own folders of real state. The e2e backend never writes in them."""
ROOT_VARIABLES = ("WOCAI_PROJECTS_ROOT", "WOCAI_CONFIG_ROOT", "WOCAI_EXPORTS_ROOT")


def check_roots(*roots: Path) -> None:
    """Stop (SystemExit) when a root is relative or is in a real root."""
    for root in roots:
        if not root.is_absolute():
            sys.exit(f"refusing a relative root for the e2e backend: {root}")
        resolved = root.resolve()
        for real in REAL_ROOTS:
            if resolved.is_relative_to(real.resolve()):
                sys.exit(f"refusing to run the e2e backend in a real folder of the repo: {root}")


def e2e_environment(base: Path) -> dict[str, str]:
    """The variables that point the app at the folders in `base` and at the
    fake Copilot."""
    return {
        "WOCAI_PROJECTS_ROOT": str(base / "projects"),
        "WOCAI_CONFIG_ROOT": str(base / "config"),
        "WOCAI_EXPORTS_ROOT": str(base / "exports"),
        "WOCAI_PORT": str(APP_PORT),
        # Vite serves the UI under test, not the built frontend/dist.
        "WOCAI_STATIC_ROOT": "",
        "WOCAI_COPILOT_COMMAND": json.dumps([str(VENV_PYTHON), str(FAKE_COPILOT)]),
        "FAKE_COPILOT_POLICY": "prompt",
    }


def _stop_when_stdin_closes(server: uvicorn.Server) -> None:
    """Stop `server` when the standard input of this process closes."""

    def wait() -> None:
        sys.stdin.buffer.read()
        server.should_exit = True

    threading.Thread(target=wait, daemon=True).start()


def main() -> None:
    # Before the temporary folder is made: it is not made in a real folder.
    check_roots(Path(tempfile.gettempdir()))
    base = Path(tempfile.mkdtemp(prefix="wocai-e2e-"))
    try:
        environment = e2e_environment(base)
        roots = [Path(environment[name]) for name in ROOT_VARIABLES]
        check_roots(*roots)
        for root in roots:
            root.mkdir()
        os.environ.update(environment)
        # The fake takes its actions from a script file when one is named.
        os.environ.pop("FAKE_COPILOT_SCRIPT", None)
        print(f"e2e backend: temporary folder {base}", flush=True)

        # The app needs the Proactor loop to start Copilot (wocai/__main__.py).
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        from wocai.main import app  # after the variables are set: the module builds the app

        # A socket of the event hub ends only when the lifespan stops, and
        # uvicorn waits for the open connections before it stops the
        # lifespan: the limit ends that wait (BUG-007).
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=APP_PORT, loop="asyncio", timeout_graceful_shutdown=3)
        )
        _stop_when_stdin_closes(server)
        server.run()
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
