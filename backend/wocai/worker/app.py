"""The script worker's HTTP service (Phase 8B): a minimal ASGI app on a Unix
socket. Not FastAPI: four routes at most (8C adds three), and the one hard
part — a client that goes away must kill its script — is written out here,
because Starlette does not cancel a handler when the client disconnects."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pydantic import ValidationError

from wocai.worker.runner import RequestRefused, check_paths, run_script
from wocai.worker.schema import RunRequest

MAX_BODY_BYTES = 1_048_576


def create_app(*, projects_root: Path):
    # Every run_script task now in flight, held here — at the app's own
    # scope, not the request handler's. On its graceful-shutdown timeout,
    # uvicorn 0.53 cancels a handler task without waiting for it, then goes
    # straight to the lifespan shutdown message, then re-raises the stop
    # signal with its own default handler once that message is answered. A
    # cancelled run_script sends SIGKILL to the script's group and waits
    # for the kill to land; that must finish inside that window, or the
    # worker process dies first and leaves the script running. Waiting for
    # this set below, before the shutdown message is answered, is what
    # closes that window.
    tasks: set[asyncio.Task] = set()

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    for task in list(tasks):
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] != "http":
            return
        if scope["method"] == "GET" and scope["path"] == "/health":
            await _json(send, 200, {"ok": True})
        elif scope["method"] == "POST" and scope["path"] == "/run":
            await _run(receive, send, projects_root, tasks)
        else:
            await _json(send, 404, {"error": "not_found"})

    return app


async def _run(receive, send, projects_root: Path, tasks: set[asyncio.Task]) -> None:
    body = await _read_body(receive)
    if body is None:
        return
    if len(body) > MAX_BODY_BYTES:
        await _json(send, 400, {"error": "body_too_large"})
        return
    try:
        request = RunRequest.model_validate_json(body)
    except ValidationError:
        await _json(send, 400, {"error": "bad_request"})
        return
    try:
        script, cwd = check_paths(script=request.script, cwd=request.cwd, projects_root=projects_root)
    except RequestRefused as exc:
        await _json(send, 400, {"error": exc.code})
        return
    task = asyncio.create_task(run_script(script=script, cwd=cwd, args=request.args, limits=request.limits))
    # Held at the app's own scope too (see create_app): the request handler
    # here can itself be cancelled without being awaited, so the app-wide
    # set is what actually guarantees the kill path finishes.
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    gone = asyncio.create_task(_disconnected(receive))
    try:
        done, _ = await asyncio.wait({task, gone}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        # uvicorn's graceful-shutdown timeout cancels this handler: the
        # script's own kill path must still run before the worker exits.
        await _stop(task, gone)
        raise
    if task in done:
        gone.cancel()
        await _json(send, 200, task.result().model_dump())
        return
    # The app closed the request (a run cancel, an app stop, the app's own
    # deadline): SIGKILL the script's process group at once (run_script's
    # cancel path), then return nothing.
    await _stop(task, gone)


async def _stop(task: asyncio.Task, gone: asyncio.Task) -> None:
    gone.cancel()
    task.cancel()
    await asyncio.wait({task})


async def _read_body(receive) -> bytes | None:
    body = b""
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return None
        body += message.get("body", b"")
        if len(body) > MAX_BODY_BYTES or not message.get("more_body"):
            return body


async def _disconnected(receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass


async def _json(send, status: int, payload: dict) -> None:
    data = json.dumps(payload, separators=(",", ":")).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode())]})
    await send({"type": "http.response.body", "body": data})
