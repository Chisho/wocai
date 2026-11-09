"""The exchange of the `wocai` command (sandbox design §5.1): how a stage
attempt or a turn calls its tools through files, not HTTP.

`run_with_grant` (wocai/copilot/runner.py) starts one `Exchange` for each
stage attempt and each turn, and stops it when Copilot ended. The task
looks in the attempt's `calls\\` folder every 100 ms. This module has no
file call of its own: the file side is `wocai.store.attempts`.

Every file call runs in a worker thread of `_POOL` (`in_pool`), never on
the event loop. Code in the attempt can make a file call there wait as long
as it wants (an oplock on a request or on an answer name); on the loop that
would also stop the time limit and the Stop button, so nothing would end
that code. In a thread, only that call waits, and the end of the attempt
(`kill_tree`) ends the code and its oplock.

The rules, all required:

1. No token. The exchange holds the attempt's `Grant`: the folder names the
   author of each call.
2. Move first. A request is renamed into `taken\\` and read only there. If
   the rename fails, the request does not run, so it runs one time. An id
   whose move can never be made is never looked at again. An id that stays
   held is given up after MAX_TAKE_TRIES checks, with the error answer
   HELD_MESSAGE.
3. One task for each request. The check never waits for `dispatch`, so a
   long call (`wait_for_run`) does not stop the others. At most
   MAX_IN_FLIGHT calls of one attempt run at one time, and at most
   SLOTS_PER_ATTEMPT of them use a thread of the pool at one time (the
   read and the answer), so one attempt cannot take every thread of the
   pool from the others.
4. Plain files only (`AttemptStore.pending`, `read_request`), and at most
   MAX_TAKEN_PER_CHECK requests taken in one check.
5. A request is read to 32 MiB plus one byte and checked with a typed
   model, in a worker thread. A request larger than PARSE_SLOT_BYTES is
   parsed only in one of the two parse slots of the whole app (`_PARSES`).
   A request that does not parse, a wrong shape and each exception of
   `dispatch` get an error answer: `wocai` never waits with no answer.
6. An answer is written in `taken\\`, then renamed into `calls\\`, in a
   worker thread, with 3 tries 100 ms apart. A folder that is gone is
   accepted.
7. At the end, the check stops, and the calls in flight are not cancelled
   (the Assistant service waits for them: `_RecordFirst.settled`). A
   request that was taken but not yet given to its tool, and each request
   found then, gets the answer of an ended attempt.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from wocai.store.attempts import AttemptFolder, AttemptStore, CallsFolderRefused, RequestRefused
from wocai.store.author import Author
from wocai.store.paths import PathError
from wocai.tooltypes import ToolCall

log = logging.getLogger(__name__)

CHECK_INTERVAL_S = 0.1
MAX_IN_FLIGHT = 16
"""The calls of one attempt that run at one time, at most. A request over
the limit waits in `calls\\` for the next check."""
MAX_TAKEN_PER_CHECK = 16
MAX_TAKE_TRIES = 50
"""The checks (about 5 s) in which a request that another program holds is
tried again; then its id is given up."""
SLOTS_PER_ATTEMPT = 2
"""The reads and answers of one attempt that use a thread of the pool at
one time."""
PARSE_SLOT_BYTES = 1024 * 1024
"""A request larger than this waits for a parse slot (`_PARSES`)."""
ENDED_MESSAGE = "This wocai call belongs to a stage or turn that has ended."
HELD_MESSAGE = "Another program held this request, so Wocai did not run it. Run the command again."

_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="wocai-exchange")
"""The threads of the file calls of every exchange. Its own pool, not the
default one: the import staging of the store uses that one."""
_PARSES = threading.BoundedSemaphore(2)
"""The parses of large requests that run at one time, for all attempts: a
request of 32 MiB can take about a second and some hundred MiB."""

T = TypeVar("T")


async def in_pool(function: Callable[..., T], *args: Any) -> T:
    """`function(*args)` in a thread of the exchange's pool."""
    return await asyncio.get_running_loop().run_in_executor(_POOL, functools.partial(function, *args))


class Grant(BaseModel):
    """What one attempt allows: the project, the author of everything its
    calls record, and the toolset that its calls may use."""

    project: str
    author: Author
    """The author of every history entry that a call of the attempt makes."""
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


def _problem(exc: ValidationError) -> str:
    """What is wrong with a request: the message and the place only, never
    the input, and not the name of a key that the request should not
    have."""
    first = exc.errors()[0]
    if first["type"] == "extra_forbidden":
        return "the request has an unknown key"
    where = ".".join(str(part) for part in first["loc"])
    return f"{where}: {first['msg']}" if where else first["msg"]


def _read_call(attempts: AttemptStore, folder: AttemptFolder, call_id: str) -> CallRequest | CallAnswer | None:
    """In a worker thread: the checked request, or its error answer, or None
    when the attempt folder is gone before the read. The read comes first:
    an open that waits holds this thread, never a parse slot."""
    try:
        data = attempts.read_request(folder, call_id)
    except FileNotFoundError:
        return None
    except RequestRefused as exc:
        return _refused(exc.message)
    try:
        if len(data) <= PARSE_SLOT_BYTES:
            return CallRequest.model_validate_json(data)
        with _PARSES:
            return CallRequest.model_validate_json(data)
    except ValidationError as exc:
        return _refused(f"The request is not a valid wocai call ({_problem(exc)}).")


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
        self._skip: set[str] = set()
        """The ids that stay in `calls` and are never looked at again: a move
        that can never be made, or a request that stayed held. A taken id
        is not here: its request is no longer in `calls`. Only the event
        loop changes this set; `pending` reads it in a worker thread while
        the check waits for it, so it needs no copy."""
        self._held: dict[str, int] = {}
        self._slots = asyncio.Semaphore(SLOTS_PER_ATTEMPT)
        self._ended = False
        self._failing = False

    async def start(self) -> None:
        """Write `calls\\tools.json` and start the check. Before Copilot starts,
        so `wocai tools` and each call read the tools from the file."""
        views = [
            ToolView(name=spec.name, description=spec.description, parameters=spec.parameters).model_dump()
            for spec in self._grant.toolset.specs()
        ]
        await in_pool(self._attempts.write_tools, self._folder, json.dumps(views, ensure_ascii=False))
        self._check = asyncio.create_task(self._run())

    async def stop(self) -> None:
        """Stop the check (rule 7). The calls in flight go on to their end. A
        request that waits now gets the answer of an ended attempt."""
        self._ended = True
        if self._check is not None:
            self._check.cancel()
            await asyncio.wait([self._check])
            self._check = None
        try:
            await in_pool(self._answer_late)
        except Exception:  # noqa: BLE001 — the end of the attempt goes on
            log.exception("the late requests of %s could not be answered", self._folder.path)

    def _answer_late(self) -> None:
        """In a worker thread: the answer of an ended attempt for each request
        that waits."""
        answer = _refused(ENDED_MESSAGE).model_dump_json()
        for call_id in self._attempts.pending(self._folder, MAX_TAKEN_PER_CHECK, self._skip):
            if self._attempts.take(self._folder, call_id) == "taken":
                self._attempts.answer(self._folder, call_id, answer)

    async def _run(self) -> None:
        while True:
            try:
                await self._check_once()
                self._failing = False
            except CallsFolderRefused as exc:
                log.error("the exchange of %s stops: %s", self._grant.author.id, exc)
                return
            except Exception:  # noqa: BLE001
                # A failed check is not the end of the attempt: the next
                # check tries again. The same failure is logged in full once.
                if self._failing:
                    log.debug("a check of %s failed again", self._folder.path, exc_info=True)
                else:
                    log.exception("a check of %s failed", self._folder.path)
                    self._failing = True
            await asyncio.sleep(self._interval_s)

    async def _check_once(self) -> None:
        room = MAX_IN_FLIGHT - len(self._calls)
        if room <= 0:
            return
        found = await in_pool(self._attempts.pending, self._folder, min(room, MAX_TAKEN_PER_CHECK), self._skip)
        for call_id in found:
            # Rule 2: no dispatch without a good move.
            taken = await in_pool(self._attempts.take, self._folder, call_id)
            if taken == "taken":
                self._held.pop(call_id, None)
                self._start(self._serve(call_id))
            elif taken == "refused":
                self._held.pop(call_id, None)
                self._skip.add(call_id)
            else:
                self._held[call_id] = tries = self._held.get(call_id, 0) + 1
                if tries >= MAX_TAKE_TRIES:
                    # Rule 5: `wocai` gets an answer; the answer needs no
                    # request file.
                    log.warning("wocai call %s of %s stays held: given up", call_id, self._grant.author.id)
                    del self._held[call_id]
                    self._skip.add(call_id)
                    self._start(self._write(call_id, _refused(HELD_MESSAGE)))

    def _start(self, work) -> None:
        """Run `work` as a call of this attempt (it counts toward
        MAX_IN_FLIGHT)."""
        task = asyncio.create_task(work)
        self._calls.add(task)
        task.add_done_callback(self._calls.discard)

    async def _serve(self, call_id: str) -> None:
        try:
            answer = await self._answer(call_id)
        except Exception as exc:  # noqa: BLE001 — rule 5: every call gets an answer
            log.exception("wocai call %s of %s failed", call_id, self._grant.author.id)
            answer = _refused(f"Wocai could not run this call: {type(exc).__name__}. The app log has the details.")
        if answer is not None:
            await self._write(call_id, answer)

    async def _answer(self, call_id: str) -> CallAnswer | None:
        """The answer of one taken request, or None when the attempt folder
        is gone before the request was read: nobody waits for an answer."""
        async with self._slots:
            request = await in_pool(_read_call, self._attempts, self._folder, call_id)
        if not isinstance(request, CallRequest):
            return request
        # Rule 7, with no await between this check and the start of
        # `dispatch`: a turn that ended records nothing more.
        if self._ended:
            return _refused(ENDED_MESSAGE)
        try:
            result = await self._grant.toolset.dispatch(ToolCall(name=request.name, arguments=request.arguments))
        except PathError as exc:
            return _refused(exc.message)
        return CallAnswer(outcome="said_no" if result.is_error else "done", content=result.content)

    async def _write(self, call_id: str, answer: CallAnswer) -> None:
        try:
            async with self._slots:
                await in_pool(self._attempts.answer, self._folder, call_id, answer.model_dump_json())
        except CallsFolderRefused as exc:
            log.error("the answer of wocai call %s is not written: %s", call_id, exc)
        except OSError:
            log.exception("the answer of wocai call %s could not be written", call_id)
