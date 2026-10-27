"""`python -m wocai` and the `wocai-server` command: start the app on
127.0.0.1 (copilot-local design §6, "start.ps1").

One uvicorn process, never with `--reload` or `--workers`: on Windows those
choose the selector event loop, which cannot start subprocesses, and the app
starts Copilot and scripts as subprocesses. So the Proactor loop is set
here, before uvicorn makes its loop. The port is `WOCAI_PORT` (default 8700).
"""

from __future__ import annotations

import asyncio

import uvicorn

from wocai.settings import load_settings


def main() -> None:
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    uvicorn.run(
        "wocai.main:app",
        host="127.0.0.1",
        port=load_settings().port,
        loop="asyncio",
    )


if __name__ == "__main__":
    main()
