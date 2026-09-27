"""WorkerClient (Phase 8B, extended Phase 8C): the app's side of the script
worker's socket, with the app's own deadline and a strict, capped answer.
Four calls: `run` (one script), `env_state` (a project's built venv, if
any), `sync` (build or refresh one, its log streamed as it runs) and
`forget` (remove its venv)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path

import httpx
from pydantic import ValidationError

from wocai.worker.schema import (
    SYNC_LINE_FRAME_CAP,
    SYNC_TIMEOUT_S,
    EnvRequest,
    EnvStateAnswer,
    EnvSynced,
    EnvSyncResult,
    RunRequest,
    ScriptLimits,
    ScriptResult,
    SyncMode,
    SyncRequest,
)

# The worker's own kill grace (2 s) + pipe drain (5 s) + a margin.
_GRACE_S = 12.0
# JSON escaping can grow text: \uXXXX for control bytes is six characters.
_ANSWER_BYTES_PER_OUTPUT_BYTE = 6
_ANSWER_OVERHEAD_BYTES = 65_536
# env_state and forget answer with one small JSON object each — there is no
# script output to size the cap by, so a fixed one is enough. Also the cap
# on a sync refusal's error body (fix round 1, Important 3): small like the
# others, since it too is one JSON object, never a script's output.
_ENV_DEADLINE_S = 10.0
_ENV_CAP_BYTES = 64 * 1024
# forget's own deadline (fix round 1, Important 2): the worker's removal
# runs in a thread and is not cancel-aware, so it keeps going once started,
# however long a large venv on a Docker volume takes to remove. A short
# deadline here would only make the CLIENT give up early — the delete
# itself is unaffected — so this is generous rather than tight.
_FORGET_DEADLINE_S = 120.0
# The whole streamed sync answer. One line of uv's log has its own cap
# (SYNC_LINE_FRAME_CAP); the result frame, which holds the pins, has this one.
_SYNC_ANSWER_CAP = 4 * 1024 * 1024


class WorkerUnavailable(Exception):
    """The worker did not give an answer the app can use. Ends the run
    (`ended_by = "infrastructure"`): it is not the agent's mistake."""


class WorkerRefused(Exception):
    """The worker refused the request. The app's scope gate should have
    refused it first, so this is a defect in the app."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def _read_capped(response: httpx.Response, cap: int) -> bytes:
    """Read `response`'s whole body, up to `cap` bytes. Raises
    `WorkerUnavailable` past the cap, so no answer — an ordinary one or a
    refusal's error body alike — grows without bound in memory (fix round
    1, Important 3: `sync`'s non-200 branch used an uncapped `aread()`;
    this is the one reader `_post` and that branch now share)."""
    data = bytearray()
    async for chunk in response.aiter_bytes():
        data += chunk
        if len(data) > cap:
            raise WorkerUnavailable(f"answer too large (over {cap} bytes)")
    return bytes(data)


def _parse_sync_frame(line: str, *, have_result: bool) -> tuple[str, str | EnvSyncResult]:
    """Parse one NDJSON line of `/env/sync`'s answer into `("line", text)`
    or `("result", EnvSyncResult)`. A second `"result"` line, once
    `have_result` is already true, is treated the same as any other
    malformed line.

    Every failure here — bad JSON, a top-level value that is not a JSON
    object (fix round 2, Minor: a bare number crashes an unguarded `in`
    check with a `TypeError`; a list can too, whenever it happens to hold
    the literal string "line" or "result"), neither key present, a
    `"result"` that does not validate — raises
    `WorkerUnavailable("malformed answer")` directly, never a bare
    `ValueError`, `TypeError` or `ValidationError` (fix round 1,
    Important 1): the caller's own `on_line` is awaited outside this
    function, so nothing it raises ever reaches here to be mistaken for a
    parse failure of the worker's answer."""
    try:
        frame = json.loads(line)
    except ValueError as exc:
        raise WorkerUnavailable("malformed answer") from exc
    if not isinstance(frame, dict):
        raise WorkerUnavailable("malformed answer")
    if "line" in frame:
        return "line", str(frame["line"])
    if "result" in frame and not have_result:
        try:
            return "result", EnvSyncResult.model_validate(frame["result"])
        except ValidationError as exc:
            raise WorkerUnavailable("malformed answer") from exc
    raise WorkerUnavailable("malformed answer")


class WorkerBusy(WorkerRefused):
    """The worker refused a sync or a delete because another one of the
    same project's environment is already running (409 `env_busy`). Not a
    defect: two requests for one project's environment can legitimately
    overlap, and the caller decides whether to wait and retry."""


class WorkerClient:
    def __init__(self, *, socket: Path, grace_s: float = _GRACE_S) -> None:
        self.socket = socket
        self._grace_s = grace_s

    async def run(
        self, *, project_root: Path, script: Path, cwd: Path, args: Sequence[str] = (), limits: ScriptLimits
    ) -> ScriptResult:
        """`limits` is required and never defaulted (BUG-006). Cancelling
        the awaiting task closes the request and returns at once; it does
        not wait for the kill. The worker sends SIGKILL to the script's
        process group as soon as it sees the request close, so a script
        can write only for the moment that takes."""
        body = RunRequest(
            project_root=str(project_root), script=str(script), cwd=str(cwd), args=list(args), limits=limits
        )
        cap = 2 * limits.output_cap_bytes * _ANSWER_BYTES_PER_OUTPUT_BYTE + _ANSWER_OVERHEAD_BYTES
        deadline = limits.timeout_s + self._grace_s
        status, data = await self._post("/run", body.model_dump_json().encode(), deadline=deadline, cap=cap)
        self._raise_for(status, data)
        try:
            return ScriptResult.model_validate_json(data)
        except ValidationError as exc:
            raise WorkerUnavailable("malformed answer") from exc

    async def env_state(self, project_root: Path) -> EnvSynced | None:
        """The synced state of one project's environment, or None when it
        has no built venv (never built, or stale — G18)."""
        body = EnvRequest(project_root=str(project_root)).model_dump_json().encode()
        status, data = await self._post("/env/state", body, deadline=_ENV_DEADLINE_S, cap=_ENV_CAP_BYTES)
        self._raise_for(status, data)
        try:
            return EnvStateAnswer.model_validate_json(data).synced
        except ValidationError as exc:
            raise WorkerUnavailable("malformed answer") from exc

    async def sync(
        self, project_root: Path, *, mode: SyncMode, on_line: Callable[[str], Awaitable[None]]
    ) -> EnvSyncResult:
        """Build or refresh one project's environment. `on_line` is awaited
        once per line of uv's log, in the order the worker sent them,
        before the final result comes back.

        `on_line` is the caller's own code, not part of the worker's
        answer: an exception it raises propagates unchanged, never folded
        into `WorkerUnavailable("malformed answer")` (fix round 1,
        Important 1) and never into `WorkerUnavailable("no answer before
        the deadline")` either, even when what it raises happens to be a
        `TimeoutError` of its own (fix round 2, Important 1) — the two are
        told apart by asking the `asyncio.timeout` context itself whether
        IT is what expired (`cm.expired()`), not by the exception's type,
        since both wear the same type. Each line's own shape — valid JSON,
        a JSON object, a "line" or a "result" key, a result that validates
        — is checked in its own narrow step, and only THAT step's failure
        becomes `WorkerUnavailable`; `on_line` is called outside every such
        step.

        One deadline over the whole exchange (`SYNC_TIMEOUT_S` plus the
        worker's own kill grace) still bounds all of this, `on_line`
        included: the worker applies its own deadline only while uv itself
        runs (`env.py`), never while it waits to send a line to a client
        that has stopped reading — so the client is the one that must give
        up and close the connection, and a genuine deadline expiry (or an
        `httpx.ReadTimeout`) still becomes `WorkerUnavailable`."""
        body = SyncRequest(project_root=str(project_root), mode=mode).model_dump_json()
        deadline = SYNC_TIMEOUT_S + self._grace_s
        total = 0
        result: EnvSyncResult | None = None
        try:
            async with asyncio.timeout(deadline) as cm:
                async with httpx.AsyncClient(transport=self._transport(), timeout=self._timeout(deadline)) as client:
                    async with client.stream(
                        "POST", "http://worker/env/sync", content=body,
                        headers={"content-type": "application/json"},
                    ) as response:
                        if response.status_code != 200:
                            self._raise_for(response.status_code, await _read_capped(response, _ENV_CAP_BYTES))
                        async for line in response.aiter_lines():
                            total += len(line)
                            if total > _SYNC_ANSWER_CAP:
                                raise WorkerUnavailable("answer too large")
                            if not line.strip():
                                continue
                            kind, value = _parse_sync_frame(line, have_result=result is not None)
                            if kind == "line":
                                if len(line) > SYNC_LINE_FRAME_CAP:
                                    raise WorkerUnavailable("line too long")
                                await on_line(value)
                            else:
                                result = value
        except TimeoutError as exc:
            # A TimeoutError that is NOT the deadline's own is on_line's —
            # cm.expired() is the only reliable way to tell them apart,
            # since both raise the identical builtin exception type.
            if not cm.expired():
                raise
            raise WorkerUnavailable(f"no answer before the deadline ({deadline:.0f} s)") from exc
        except httpx.ReadTimeout as exc:
            raise WorkerUnavailable(f"no answer before the deadline ({deadline:.0f} s)") from exc
        except httpx.HTTPError as exc:
            raise WorkerUnavailable(f"{type(exc).__name__}: {exc}") from exc
        if result is None:
            raise WorkerUnavailable("no result frame in the answer")
        return result

    async def forget(self, project_root: Path) -> None:
        """Remove one project's environment. Not an error when it has none.

        A `WorkerUnavailable` here (the deadline passed with no answer) does
        not mean the delete did not happen: the worker's removal is a
        `shutil.rmtree` in a thread, already running, and finishes on the
        worker's side regardless of whether this call is still waiting for
        it. Treat `forget` as best effort — calling it again is always
        safe, since removing an already-removed environment is not an
        error either."""
        body = EnvRequest(project_root=str(project_root)).model_dump_json().encode()
        status, data = await self._post("/env/delete", body, deadline=_FORGET_DEADLINE_S, cap=_ENV_CAP_BYTES)
        self._raise_for(status, data)

    # -- shared plumbing --------------------------------------------------

    def _transport(self) -> httpx.AsyncHTTPTransport:
        return httpx.AsyncHTTPTransport(uds=str(self.socket))

    def _timeout(self, deadline: float) -> httpx.Timeout:
        return httpx.Timeout(connect=2.0, read=deadline, write=5.0, pool=2.0)

    async def _post(self, path: str, body: bytes, *, deadline: float, cap: int) -> tuple[int, bytes]:
        """POST `body` to `path` over the socket and read the answer whole.

        One deadline over the whole exchange, beside httpx's per-read
        timeout: a worker that sends its bytes slowly never lets one read
        time out, and must not hold the call open for that. The answer is
        read to a cap, past which the call ends rather than buffering an
        unbounded reply."""
        try:
            async with asyncio.timeout(deadline):
                async with httpx.AsyncClient(transport=self._transport(), timeout=self._timeout(deadline)) as client:
                    async with client.stream(
                        "POST", f"http://worker{path}", content=body,
                        headers={"content-type": "application/json"},
                    ) as response:
                        data = await _read_capped(response, cap)
                        status = response.status_code
        except (TimeoutError, httpx.ReadTimeout) as exc:
            raise WorkerUnavailable(f"no answer before the deadline ({deadline:.0f} s)") from exc
        except httpx.HTTPError as exc:
            raise WorkerUnavailable(f"{type(exc).__name__}: {exc}") from exc
        return status, data

    def _raise_for(self, status: int, data: bytes) -> None:
        """200 passes. 400 -> WorkerRefused(code), 409 -> WorkerBusy(code),
        anything else -> WorkerUnavailable."""
        if status == 200:
            return
        if status in (400, 409):
            try:
                code = str(httpx.Response(status, content=data).json()["error"])
            except (ValueError, KeyError, TypeError):
                code = "unknown"
            raise (WorkerBusy if status == 409 else WorkerRefused)(code)
        raise WorkerUnavailable(f"HTTP {status}")
