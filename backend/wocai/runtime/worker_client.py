"""The app's side of the script worker (Phase 8B). The same `run()` as the
executor it replaces, so the toolset, the loop and the run manager do not
change — plus what a process boundary needs: the app's own deadline (a
stalled worker must not hang a run), a cap on the answer's size, and a
strict parse of it."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from pathlib import Path

import httpx
from pydantic import ValidationError

from wocai.worker.schema import RunRequest, ScriptLimits, ScriptResult

# The worker's own kill grace (2 s) + pipe drain (5 s) + a margin.
_GRACE_S = 12.0
# JSON escaping can grow text: \uXXXX for control bytes is six characters.
_ANSWER_BYTES_PER_OUTPUT_BYTE = 6
_ANSWER_OVERHEAD_BYTES = 65_536


class WorkerUnavailable(Exception):
    """The worker did not give an answer the app can use. Ends the run
    (`ended_by = "infrastructure"`): it is not the agent's mistake."""


class WorkerRefused(Exception):
    """The worker refused the request. The app's scope gate should have
    refused it first, so this is a defect in the app."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class WorkerClient:
    def __init__(self, *, socket: Path, grace_s: float = _GRACE_S) -> None:
        self.socket = socket
        self._grace_s = grace_s

    async def run(
        self, *, script: Path, cwd: Path, args: Sequence[str] = (), limits: ScriptLimits
    ) -> ScriptResult:
        """`limits` is required and never defaulted (BUG-006). Cancelling
        the awaiting task closes the request and returns at once; it does
        not wait for the kill. The worker sends SIGKILL to the script's
        process group as soon as it sees the request close, so a script
        can write only for the moment that takes."""
        body = RunRequest(script=str(script), cwd=str(cwd), args=list(args), limits=limits)
        cap = 2 * limits.output_cap_bytes * _ANSWER_BYTES_PER_OUTPUT_BYTE + _ANSWER_OVERHEAD_BYTES
        deadline = limits.timeout_s + self._grace_s
        timeout = httpx.Timeout(connect=2.0, read=deadline, write=5.0, pool=2.0)
        transport = httpx.AsyncHTTPTransport(uds=str(self.socket))
        data = bytearray()
        try:
            # One deadline over the whole exchange, beside httpx's per-read
            # timeout: a worker that sends its bytes slowly never lets one
            # read time out, and must not hold a run for that.
            async with asyncio.timeout(deadline):
                async with httpx.AsyncClient(transport=transport, timeout=timeout) as client:
                    async with client.stream(
                        "POST", "http://worker/run", content=body.model_dump_json(),
                        headers={"content-type": "application/json"},
                    ) as response:
                        async for chunk in response.aiter_bytes():
                            data += chunk
                            if len(data) > cap:
                                raise WorkerUnavailable(f"answer too large (over {cap} bytes)")
        except (TimeoutError, httpx.ReadTimeout) as exc:
            raise WorkerUnavailable(f"no answer before the deadline ({deadline:.0f} s)") from exc
        except httpx.HTTPError as exc:
            raise WorkerUnavailable(f"{type(exc).__name__}: {exc}") from exc
        if response.status_code == 400:
            try:
                code = str(httpx.Response(400, content=bytes(data)).json()["error"])
            except (ValueError, KeyError, TypeError):
                code = "unknown"
            raise WorkerRefused(code)
        if response.status_code != 200:
            raise WorkerUnavailable(f"HTTP {response.status_code}")
        try:
            return ScriptResult.model_validate_json(bytes(data))
        except ValidationError as exc:
            raise WorkerUnavailable("malformed answer") from exc
