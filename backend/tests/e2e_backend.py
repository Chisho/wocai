"""The backend the browser test runs against (TASK-046, CR-005 delta 10).

Never in the image (it lives in tests/). It serves two ASGI apps in one
process: the mock OpenAI-compatible endpoint on 127.0.0.1:8702, playing the
agent with a stateless policy, and `create_app()` on 0.0.0.0:8701 with a
temporary projects root and a temporary config root that hold one model
entry pointing at the mock. It refuses to start on the real /data roots.
No token is spent: the only key string is `e2e-not-a-real-key`.

Run inside the dev container (frontend/e2e/run.mjs does this):
  docker compose -f docker-compose.dev.yml run --rm --no-deps --name wocai-e2e \
    -p 127.0.0.1:8701:8701 -e WOCAI_PROJECTS_ROOT=/tmp/e2e/projects \
    -e WOCAI_CONFIG_ROOT=/tmp/e2e/config backend python -m tests.e2e_backend
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
from pathlib import Path

import uvicorn

from tests.mock_openai import MockOpenAI, ok_text, ok_tool_call
from tests.user_helpers import set_assistant_model
from wocai.store.config import ConfigStore, ModelEntry

MOCK_PORT = 8702
APP_PORT = 8701
KEY = "e2e-not-a-real-key"
_RUN_FOLDER = re.compile(r"run folder for this run is (\S+)")


def check_roots(projects: str, config: str) -> None:
    for root in (projects, config):
        posix = Path(root).as_posix()
        if posix.startswith("/data/") or posix == "/data":
            sys.exit(f"refusing to run the e2e backend on a real data root: {root}")
        if not posix.startswith("/"):
            # A relative root would land under the container's cwd — the
            # repository's backend/ bind mount. Git Bash on Windows produces
            # one by rewriting `/tmp/e2e/...` on the command line; run.mjs
            # spawns through cmd, which does not.
            sys.exit(f"refusing a relative root for the e2e backend: {root}")


def agent_policy(body: dict) -> tuple[int, dict]:
    """First call of a stage: write the report. Any later call: finish with
    it. Anything that is not a stage: a plain reply."""
    messages = body.get("messages", [])
    # A stage names its run folder in the first user message (Phase 8D R1).
    opening = next((m.get("content") for m in messages if m.get("role") == "user"), "")
    found = _RUN_FOLDER.search(opening or "")
    if not found:
        return ok_text("Hello from the e2e mock.")
    run = found.group(1).rstrip(".")
    if not any(m.get("role") == "tool" for m in messages):
        return ok_tool_call("write_file", json.dumps({"path": f"{run}/report.md", "text": "# Report\n\nDone.\n"}))
    return ok_tool_call(
        "finish_stage", json.dumps({"outputs": [f"{run}/report.md"], "report": "Wrote the report."})
    )


def prepare(projects: Path, config: Path) -> None:
    for root in (projects, config):
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
    store = ConfigStore(config_root=config)
    store.save_model(
        ModelEntry(label="e2e-fake", base_url=f"http://127.0.0.1:{MOCK_PORT}", model="fake-1", api_key=KEY)
    )
    set_assistant_model(store, "e2e-fake")


async def serve() -> None:
    projects = os.environ.get("WOCAI_PROJECTS_ROOT", "")
    config = os.environ.get("WOCAI_CONFIG_ROOT", "")
    if not projects or not config:
        sys.exit("WOCAI_PROJECTS_ROOT and WOCAI_CONFIG_ROOT must name temporary folders")
    check_roots(projects, config)
    os.environ.pop("WOCAI_STATIC_ROOT", None)
    prepare(Path(projects), Path(config))

    from tests.wheels import build_test_index
    from tests.worker_harness import start_worker

    worker_sock = Path(projects).parent / "worker.sock"
    wheels = build_test_index(Path(projects).parent / "wheels")
    worker = start_worker(
        worker_sock, Path(projects), envs_root=Path(projects).parent / "envs", wheels=wheels
    )
    os.environ["WOCAI_WORKER_SOCKET"] = str(worker_sock)

    from wocai.main import create_app  # after the roots are set

    mock = MockOpenAI(policy=agent_policy)
    mock_server = uvicorn.Server(uvicorn.Config(mock.app, host="127.0.0.1", port=MOCK_PORT, log_level="warning"))
    app_server = uvicorn.Server(uvicorn.Config(create_app(), host="0.0.0.0", port=APP_PORT, log_level="info"))
    try:
        await asyncio.gather(mock_server.serve(), app_server.serve())
    finally:
        worker.terminate()
        worker.wait(timeout=10)


if __name__ == "__main__":
    asyncio.run(serve())
