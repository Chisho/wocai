"""`python -m wocai` and the `wocai-server` command: start the app on
127.0.0.1 (copilot-local design §6, "start.ps1").

One uvicorn process, never with `--reload` or `--workers`: on Windows those
choose the selector event loop, which cannot start subprocesses, and the app
starts Copilot and scripts as subprocesses. So the Proactor loop is set
here, before uvicorn makes its loop. The port is `WOCAI_PORT` (default 8700).

`make_server` is the one recipe of the server. The browser tests'
backend (tests/e2e_backend.py) uses it too.
"""

from __future__ import annotations

import asyncio
from typing import Any

import uvicorn

from wocai.settings import load_settings

SHUTDOWN_LIMIT_S = 3
"""How long a stop waits for the open connections (BUG-007). Uvicorn waits
for them before it stops the lifespan, and a socket of the event hub ends
only when the lifespan stops (`hub.close()`): with no limit, a stop with a
browser tab open never ends."""


def make_server(app: Any, port: int) -> uvicorn.Server:
    """The server of `app` (the app, or its import string) on
    127.0.0.1:`port`. Sets the Proactor event loop policy first."""
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    return uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            loop="asyncio",
            timeout_graceful_shutdown=SHUTDOWN_LIMIT_S,
        )
    )


def main() -> None:
    make_server("wocai.main:app", load_settings().port).run()


if __name__ == "__main__":
    main()
