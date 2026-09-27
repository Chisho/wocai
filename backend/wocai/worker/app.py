"""The script worker's HTTP service (Phase 8B): a minimal ASGI app on a Unix
socket. Not FastAPI: seven routes, and the one hard part — a client that
goes away must kill its script or its uv process — is written out here,
because Starlette does not cancel a handler when the client disconnects.
Phase 8C adds the environment routes: /env/sync streams uv's log as NDJSON
(`{"line": ...}` many times, then one `{"result": ...}`)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pydantic import ValidationError

from wocai.worker import env
from wocai.worker.runner import RequestRefused, check_paths, check_project, run_script, venv_dir
from wocai.worker.schema import (
    SYNC_LINE_FRAME_CAP,
    EnvRequest,
    EnvStateAnswer,
    EnvSyncResult,
    RunRequest,
    SyncRequest,
)

MAX_BODY_BYTES = 1_048_576
LINE_CUT_NOTE = " [wocai: line cut]"


def create_app(*, projects_root: Path, envs_root: Path, python: Path):
    """`python` is the base interpreter every project venv is built from."""
    # Every run_script and sync task now in flight, held here — at the
    # app's own scope, not the request handler's. On its graceful-shutdown timeout,
    # uvicorn 0.53 cancels a handler task without waiting for it, then goes
    # straight to the lifespan shutdown message, then re-raises the stop
    # signal with its own default handler once that message is answered. A
    # cancelled task sends SIGKILL to its process group (the script's or
    # uv's) and waits for the kill to land; that must finish inside that
    # window, or the worker process dies first and leaves it running. Waiting for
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
            await _run(receive, send, projects_root, envs_root, tasks)
        elif scope["method"] == "POST" and scope["path"] == "/env/sync":
            await _env_sync(receive, send, projects_root, envs_root, python, tasks)
        elif scope["method"] == "POST" and scope["path"] == "/env/state":
            await _env_state(receive, send, projects_root, envs_root)
        elif scope["method"] == "POST" and scope["path"] == "/env/delete":
            await _env_delete(receive, send, projects_root, envs_root)
        else:
            await _json(send, 404, {"error": "not_found"})

    return app


async def _run(receive, send, projects_root: Path, envs_root: Path, tasks: set[asyncio.Task]) -> None:
    request = await _request(receive, send, RunRequest)
    if request is None:
        return
    try:
        project, key = check_project(request.project_root, projects_root=projects_root, envs_root=envs_root)
        script, cwd = check_paths(script=request.script, cwd=request.cwd, projects_root=projects_root, project=project)
    except RequestRefused as exc:
        await _json(send, 400, {"error": exc.code})
        return
    if env.read_marker(envs_root, key) is None:
        await _json(send, 400, {"error": "env_not_built"})
        return
    python = venv_dir(envs_root, key) / "bin" / "python"
    finished, result = await _serve(
        receive, tasks, run_script(python=python, script=script, cwd=cwd, args=request.args, limits=request.limits)
    )
    if finished:
        await _json(send, 200, result.model_dump())


async def _env_sync(
    receive, send, projects_root: Path, envs_root: Path, python: Path, tasks: set[asyncio.Task]
) -> None:
    request = await _request(receive, send, SyncRequest)
    if request is None:
        return
    try:
        project, key = check_project(request.project_root, projects_root=projects_root, envs_root=envs_root)
    except RequestRefused as exc:
        await _json(send, 400, {"error": exc.code})
        return
    stream = env.sync(project=project, key=key, envs_root=envs_root, python=python, mode=request.mode)
    try:
        # The first item is pulled before the response starts: a refusal
        # comes before it, and must be a 400 or a 409, not a stream.
        try:
            first = await anext(stream)
        except RequestRefused as exc:
            await _json(send, 409 if exc.code == "env_busy" else 400, {"error": exc.code})
            return
        except StopAsyncIteration:
            raise RuntimeError("env.sync ended before its first item") from None
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/x-ndjson")]})
        # A client that goes away cancels the pump, and the close of the
        # stream kills uv (env._uv).
        await _serve(receive, tasks, _pump(send, first, stream))
    finally:
        # Releases the project's lock however the request ended.
        await stream.aclose()


async def _pump(send, first: str | EnvSyncResult, rest) -> None:
    """Send the first item, then every other item of the stream, as NDJSON.

    env.sync ends every stream with a result, a failure included. If it
    raises all the same (a defect), the stream still ends with a failed
    result, so the client never waits for one. A stream with no result at
    all means the connection closed (a cancel, a worker stop), and the
    client treats that as a failure too."""
    ended = False
    try:
        await _emit(send, first)
        async for item in rest:
            await _emit(send, item)
            ended = isinstance(item, EnvSyncResult)
    except Exception as exc:
        if ended:
            raise
        failed = EnvSyncResult(status="failed", pins=None, in_sha256=None, txt_sha256=None, error=f"worker error: {exc}")
        await _emit(send, failed)
    await send({"type": "http.response.body", "body": b"", "more_body": False})


def _frame(payload: dict) -> str:
    return json.dumps(payload, separators=(",", ":"))


def line_frame(text: str) -> str:
    """The `{"line": ...}` frame of one log line, at most
    SYNC_LINE_FRAME_CAP characters, so the app reads it. A longer line
    keeps its start and ends with LINE_CUT_NOTE. JSON escapes a character
    that is not ASCII to six or twelve characters: the cut counts each
    character as it is sent."""
    frame = _frame({"line": text})
    if len(frame) <= SYNC_LINE_FRAME_CAP:
        return frame
    budget = SYNC_LINE_FRAME_CAP - len(_frame({"line": LINE_CUT_NOTE}))
    # The text does not fit, so the loop stops before its end.
    used = count = 0
    while used + (cost := len(json.dumps(text[count])) - 2) <= budget:
        used += cost
        count += 1
    return _frame({"line": text[:count] + LINE_CUT_NOTE})


async def _emit(send, item: str | EnvSyncResult) -> None:
    frame = _frame({"result": item.model_dump()}) if isinstance(item, EnvSyncResult) else line_frame(item)
    data = frame.encode() + b"\n"
    await send({"type": "http.response.body", "body": data, "more_body": True})


async def _env_state(receive, send, projects_root: Path, envs_root: Path) -> None:
    request = await _request(receive, send, EnvRequest)
    if request is None:
        return
    try:
        _, key = check_project(request.project_root, projects_root=projects_root, envs_root=envs_root)
    except RequestRefused as exc:
        await _json(send, 400, {"error": exc.code})
        return
    await _json(send, 200, EnvStateAnswer(synced=env.read_marker(envs_root, key)).model_dump())


async def _env_delete(receive, send, projects_root: Path, envs_root: Path) -> None:
    request = await _request(receive, send, EnvRequest)
    if request is None:
        return
    try:
        _, key = check_project(
            request.project_root, projects_root=projects_root, envs_root=envs_root, must_exist=False
        )
    except RequestRefused as exc:
        await _json(send, 400, {"error": exc.code})
        return
    try:
        with env.claim(key):
            await env.forget(envs_root, key)
    except RequestRefused as exc:
        await _json(send, 409, {"error": exc.code})
        return
    await _json(send, 200, {"ok": True})


async def _serve(receive, tasks: set[asyncio.Task], work) -> tuple[bool, object]:
    """Run `work` (a coroutine) until it ends or the client goes away.
    Returns (finished, result). A client that goes away (a run cancel, an
    app stop, the app's own deadline) cancels the work and waits for its
    kill path. The task is held in the app-wide set too (see create_app):
    the request handler here can itself be cancelled without being
    awaited, so that set is what makes sure the kill path finishes."""
    task = asyncio.create_task(work)
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    gone = asyncio.create_task(_disconnected(receive))
    try:
        done, _ = await asyncio.wait({task, gone}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        # uvicorn's graceful-shutdown timeout cancels this handler: the
        # work's own kill path must still run before the worker exits.
        await _stop(task, gone)
        raise
    if task in done:
        gone.cancel()
        return True, task.result()
    await _stop(task, gone)
    return False, None


async def _request(receive, send, model):
    """Read and validate one JSON body. None when the answer is already sent
    or the client went away."""
    body = await _read_body(receive)
    if body is None:
        return None
    if len(body) > MAX_BODY_BYTES:
        await _json(send, 400, {"error": "body_too_large"})
        return None
    try:
        return model.model_validate_json(body)
    except ValidationError:
        await _json(send, 400, {"error": "bad_request"})
        return None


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
