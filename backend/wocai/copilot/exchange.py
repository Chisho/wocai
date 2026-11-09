"""The exchange of the `wocai` command (sandbox design §5.1): how a stage
attempt or a turn calls its tools through files, not HTTP.

`run_with_grant` (wocai/copilot/runner.py) starts one `Exchange` for each
stage attempt and each turn, and stops it when Copilot ended. The task
looks in the attempt's `calls\\` folder every 100 ms. This module has no
file call of its own: the file side is `wocai.store.attempts`.

The rules, all required:

1. No token. The exchange holds the attempt's `Grant`: the folder names the
   author of each call.
2. Move first. A request is renamed into `taken\\` and read only there. If
   the rename fails, the request does not run, so it runs one time.
3. One task for each request. The check never waits for `dispatch`, so a
   long call (`wait_for_run`) does not stop the others. At most
   MAX_IN_FLIGHT calls of one attempt run at one time.
4. Plain files only (`AttemptStore.pending`, `read_request`), and at most
   MAX_TAKEN_PER_CHECK requests taken in one check.
5. A request is read to 32 MiB plus one byte and checked with a typed
   model. A request that does not parse, a wrong shape and each exception
   of `dispatch` get an error answer: `wocai` never waits with no answer.
6. An answer is written in `taken\\`, then renamed into `calls\\`, with one
   try and no sleep. A folder that is gone is accepted.
7. At the end, the check stops, and the calls in flight are not cancelled
   (the Assistant service waits for them: `_RecordFirst.settled`). A
   request found then gets the answer of an ended attempt.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from wocai.store.attempts import AttemptFolder, AttemptStore, RequestRefused
from wocai.store.author import Author
from wocai.store.paths import PathError
from wocai.tooltypes import ToolCall

log = logging.getLogger(__name__)

CHECK_INTERVAL_S = 0.1
MAX_IN_FLIGHT = 16
"""The calls of one attempt that run at one time, at most. A request over
the limit waits in `calls\\` for the next check."""
MAX_TAKEN_PER_CHECK = 16
ENDED_MESSAGE = "This wocai call belongs to a stage or turn that has ended."


class Grant(BaseModel):
    """What one attempt allows: the project, the author of everything its
    calls record, and the toolset that its calls may use."""

    project: str
    author: Author
    """The author of every history entry that a call of the attempt makes."""
    kind: Literal["stage", "turn"]
    toolset: Any = Field(exclude=True)
    """The toolset of the calls: it has `specs()` and `async dispatch(call)`.
    It is not data, so a dump leaves it out."""


class ToolView(BaseModel):
    """One entry of `calls\\tools.json`. Keep equal to what wocai/cli.py
    reads: `name`, `description`, `parameters`."""

    name: str
    description: str
    parameters: dict


class CallRequest(BaseModel):
    """The body of `<id>.request.json`. Keep equal to what wocai/cli.py
    writes."""

    model_config = ConfigDict(extra="forbid")

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class CallAnswer(BaseModel):
    """The body of `<id>.response.json`. Keep equal to what wocai/cli.py
    reads. `done` and `said_no` are the tool's own result (exit 0 and 1);
    `refused` is the app's refusal of the call (exit 3)."""

    outcome: Literal["done", "said_no", "refused"]
    content: str


def _refused(message: str) -> CallAnswer:
    return CallAnswer(outcome="refused", content=message)


class Exchange:
    """The exchange of one stage attempt or one turn."""

    def __init__(
        self,
        attempts: AttemptStore,
        folder: AttemptFolder,
        grant: Grant,
        *,
        interval_s: float = CHECK_INTERVAL_S,
    ) -> None:
        self._attempts = attempts
        self._folder = folder
        self._grant = grant
        self._interval_s = interval_s
        self._check: asyncio.Task | None = None
        self._calls: set[asyncio.Task] = set()

    @property
    def in_flight(self) -> int:
        """The calls of this attempt that run now."""
        return len(self._calls)

    def start(self) -> None:
        """Write `calls\\tools.json` and start the check. Before Copilot starts,
        so `wocai tools` and each call read the tools from the file."""
        views = [
            ToolView(name=spec.name, description=spec.description, parameters=spec.parameters).model_dump()
            for spec in self._grant.toolset.specs()
        ]
        self._attempts.write_tools(self._folder, json.dumps(views, ensure_ascii=False))
        self._check = asyncio.create_task(self._run())

    def stop(self) -> None:
        """Stop the check (rule 7). The calls in flight go on to their end. A
        request that waits now gets the answer of an ended attempt."""
        if self._check is not None:
            self._check.cancel()
            self._check = None
        try:
            for call_id in self._attempts.pending(self._folder, limit=MAX_TAKEN_PER_CHECK):
                if self._attempts.take(self._folder, call_id):
                    self._write(call_id, _refused(ENDED_MESSAGE))
        except Exception:  # noqa: BLE001 — the end of the attempt goes on
            log.exception("the late requests of %s could not be answered", self._folder.path)

    async def _run(self) -> None:
        while True:
            try:
                self._check_once()
            except Exception:  # noqa: BLE001
                # A failed check is not the end of the attempt: the next
                # check tries again.
                log.exception("a check of %s failed", self._folder.path)
            await asyncio.sleep(self._interval_s)

    def _check_once(self) -> None:
        room = MAX_IN_FLIGHT - len(self._calls)
        if room <= 0:
            return
        for call_id in self._attempts.pending(self._folder, limit=min(room, MAX_TAKEN_PER_CHECK)):
            # Rule 2: no dispatch without a good move.
            if not self._attempts.take(self._folder, call_id):
                continue
            task = asyncio.create_task(self._serve(call_id))
            self._calls.add(task)
            task.add_done_callback(self._calls.discard)

    async def _serve(self, call_id: str) -> None:
        try:
            answer = await self._answer(call_id)
        except Exception as exc:  # noqa: BLE001 — rule 5: every call gets an answer
            log.exception("wocai call %s of %s failed", call_id, self._grant.author.id)
            answer = _refused(f"Wocai could not run this call: {type(exc).__name__}. The app log has the details.")
        if answer is not None:
            self._write(call_id, answer)

    async def _answer(self, call_id: str) -> CallAnswer | None:
        """The answer of one taken request, or None when the attempt folder
        is gone before the request was read: nobody waits for an answer."""
        try:
            data = await asyncio.to_thread(self._attempts.read_request, self._folder, call_id)
        except FileNotFoundError:
            return None
        except RequestRefused as exc:
            return _refused(exc.message)
        try:
            request = CallRequest.model_validate_json(data)
        except ValidationError as exc:
            # The message and the place only: never the input.
            first = exc.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            problem = f"{where}: {first['msg']}" if where else first["msg"]
            return _refused(f"The request is not a valid wocai call ({problem}).")
        try:
            result = await self._grant.toolset.dispatch(ToolCall(name=request.name, arguments=request.arguments))
        except PathError as exc:
            return _refused(exc.message)
        return CallAnswer(outcome="said_no" if result.is_error else "done", content=result.content)

    def _write(self, call_id: str, answer: CallAnswer) -> None:
        try:
            self._attempts.answer(self._folder, call_id, answer.model_dump_json())
        except OSError:
            log.exception("the answer of wocai call %s could not be written", call_id)
