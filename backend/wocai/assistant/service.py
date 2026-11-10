"""One Assistant turn through Copilot CLI, from the user's message to the
transcript (copilot-local design §8.3).

Mirrors RunManager: a turn is a background task, `start` returns as soon as
the turn exists, and a supervisor task makes the record say something true
however the inner task ends.

A turn is one `copilot -p` process in the project folder. The service saves
the prompt (`turn_prompt`) as `assistant/turns/<turn id>.md`, gives the
turn's `AssistantToolset` to the exchange of the `wocai` command, and starts
Copilot through the Copilot runner. Copilot changes the structure and starts
runs with the `wocai` command (the folder of the turn's exchange makes the
turn the author of each call), and
edits text files with its own file tools (the file watcher makes the turn
the author of each such edit, `live_turn_for`). The project is reconciled
before the turn is live, so an older edit that the watcher has not recorded
yet stays the watcher's, before each `wocai` call of the turn, so the
history is in the order that Copilot worked, and again before the turn
ends, so every edit of the turn is in its history entries; "Undo this turn"
reverts them all. The exchange stops when the turn ends.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from wocai.assistant.changelog import summarize
from wocai.assistant.prompt import INSTRUCTIONS, OPEN_INSTRUCTIONS, turn_prompt
from wocai.assistant.tools import AssistantToolset
from wocai.copilot.events import CopilotEvent, event_log
from wocai.copilot.runner import CopilotRun, CopilotRunner, copilot_end, run_with_grant
from wocai.copilot.exchange import Grant
from wocai.copilot.open_mode import turn_open
from wocai.copilot.sandbox import Sandboxed
from wocai.tooltypes import ToolCall, ToolResult, ToolSpec
from wocai.runtime.runs import RunManager
from wocai.store.attempts import SESSION_FILE, AttemptStore
from wocai.store.author import Author
from wocai.store.commands import (
    AppendAssistantLog,
    CreateRunsFolders,
    RecordAssistantTurn,
    WriteCopilotRecord,
    WriteTurnPrompt,
)
from wocai.store.commands.files import turn_prompt_path
from wocai.store.config import ConfigStore, Defaults
from wocai.store.paths import CANVAS_FILE, PathError, normalize_relpath
from wocai.store.store import ProjectStore
from wocai.store.transcript import (
    ASSISTANT_DIR,
    STEP_TEXT_CAP,
    Change,
    Step,
    TurnRecord,
    TurnView,
)

log = logging.getLogger(__name__)


ATTACHMENTS_CAP = 20
"""Attachments one turn may carry (D11). Named like `PRIOR_TURNS`: an
unbounded list would make every later turn's prompt longer for no benefit
a single message plausibly needs."""

LIVE_STEPS = 50
"""The steps that the live view of a turn keeps: the newest ones. The view
is sent whole on each Copilot event, and the panel shows the current step
(copilot-local design §8.3); the full trail is in assistant.log."""

CALLS_SETTLE_S = 10.0
"""How long the end of a turn waits for the `wocai` calls of the turn that
are still in flight (ruling R34, F12). The exchange stops when Copilot
ends, so no new call comes; a call that started before is waited for, so what it
records is in the turn's history and changes. A call that takes longer (a
wait_for_run) is not waited for to its end."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log_line(when: str, kind: str, detail: str) -> str:
    return f"{when} [{kind}] {' '.join(detail.split())}\n"


def _cap(text: str | None) -> str:
    text = text or ""
    return text if len(text) <= STEP_TEXT_CAP else text[:STEP_TEXT_CAP] + "…"


def _session_path(turn_id: str) -> str:
    """Copilot's own record of the turn (`--share`), beside the prompt."""
    return turn_prompt_path(turn_id).removesuffix(".md") + "-session.md"


TURN_READWRITE = ("files", "agents")
"""The read-write paths of a turn in sandbox mode (SPEC §6). The project
folder itself is not read-write (F25), so `.git`, `AGENTS.md`, `.github`
and the temporary name of `canvas.json` are closed, and `history` is on no
list."""


def _outcome(
    ran: CopilotRun | None, unavailable: str | None, time_limit_s: int
) -> tuple[str, str | None, str | None]:
    """(status, reason, reply) of a turn from how Copilot ended."""
    ended = copilot_end(ran, unavailable, time_limit_s, "turn")
    if not isinstance(ended, CopilotRun):
        return "failed", ended[1], None
    reply = ended.final or ended.last_message
    if reply is None:
        return "finished", "Copilot ended and gave no message.", None
    return "finished", None, reply


class _RecordFirst:
    """The toolset of a turn as the `wocai` command calls it: before each
    call, the edits that Copilot made with its own file tools are recorded,
    so the history of the turn is in the order that Copilot worked. It
    counts the calls in flight, so the end of the turn can wait for them
    (`settled`)."""

    def __init__(self, toolset: AssistantToolset, reconcile: Callable[[], Awaitable[None]]) -> None:
        self._toolset = toolset
        self._reconcile = reconcile
        self._in_flight = 0
        self._idle = asyncio.Event()
        self._idle.set()

    def specs(self) -> list[ToolSpec]:
        return self._toolset.specs()

    async def dispatch(self, call: ToolCall) -> ToolResult:
        self._in_flight += 1
        self._idle.clear()
        try:
            await self._reconcile()
            return await self._toolset.dispatch(call)
        finally:
            self._in_flight -= 1
            if self._in_flight == 0:
                self._idle.set()

    async def settled(self, timeout_s: float) -> bool:
        """Wait until no call is in flight, at most `timeout_s`. False when
        a call was still in flight at the limit."""
        try:
            await asyncio.wait_for(self._idle.wait(), timeout_s)
        except TimeoutError:
            return False
        return True


def _step_for(event: CopilotEvent) -> Step | None:
    """The chat step of an event, or None. The final message is the reply,
    not a step; a raw line goes to assistant.log only."""
    if event.kind == "message":
        return Step(kind="reply", text=_cap(event.text)) if event.text else None
    if event.kind == "tool":
        text = f"{event.text} {event.detail}" if event.detail else event.text
        return Step(kind="tool_call", text=_cap(text), tool=event.text)
    if event.kind == "output":
        return Step(kind="tool_result", text=_cap(event.text), tool=event.detail)
    if event.kind == "error":
        return Step(kind="error", text=_cap(event.text), is_error=True)
    return None


class AssistantService:
    def __init__(
        self,
        *,
        store: ProjectStore,
        config: ConfigStore,
        runs: RunManager,
        runner: CopilotRunner,
        attempts: AttemptStore,
        reconcile: Callable[[str], Awaitable[None]],
        emit=None,
        on_status=None,
    ) -> None:
        """`attempts` makes the folder of each turn, with the exchange of its
        `wocai` command. `reconcile(project)`
        brings the project's disk edits into history with the watcher's
        authors (`ProjectWatcher.reconcile_project`). `emit(project, view)`
        gets every event of a turn. `on_status(project)` is called when
        `has_live_turn(project)` changes: once when a turn has started, and
        once after it has ended (the status line, R14)."""
        self._store = store
        self._config = config
        self._runs = runs
        self._runner = runner
        self._attempts = attempts
        self._reconcile = reconcile
        self._emit = emit
        self._on_status = on_status
        self._claimed: set[str] = set()
        """The projects with a turn, from the top of `start` until the turn's
        task has ended: one turn per project. `has_live_turn` is false a
        little earlier, once `_finish` has written the terminal record: in
        that window (the turn's last event, then `_release`) a rename, a
        delete or an undo is allowed, and a second turn is still refused."""
        self._live: dict[str, TurnView] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._inner: dict[str, asyncio.Task] = {}
        self._cancel_requester: dict[str, Author] = {}
        self._stopping = False
        """Set by `stop()`: the app stops. A turn that ends then is not
        recorded as ended, and no turn starts."""

    # -- public -------------------------------------------------------

    def has_live_turn(self, project: str) -> bool:
        """A turn of `project` is starting or running: from the top of
        `start` until `_finish` has written the turn's terminal record. The
        one rule for what a turn blocks (a rename, a delete, an undo) and
        for the status line (`live_projects`, R14)."""
        if project not in self._claimed:
            return False
        view = self._live.get(project)
        return view is None or view.status == "running"

    def live_turn_for(self, project: str) -> str | None:
        """The id of the turn whose Copilot can write in `project` now, or
        None: the watcher's author for a disk edit (copilot-local design
        §8.3). From the moment the turn exists until its terminal record."""
        view = self._live.get(project)
        return view.turn_id if view is not None and view.status == "running" else None

    def live_projects(self) -> set[str]:
        """The projects with a live turn (`has_live_turn`)."""
        return {project for project in self._claimed if self.has_live_turn(project)}

    def list_turns(self, project: str) -> list[TurnView]:
        """Every recorded turn, oldest first: `start` writes a `running`
        line before Copilot starts, so the store is authoritative even
        mid-turn. The turn this instance is actually holding reads back as
        `running`; the same line would read `interrupted` for a reader that
        was not the one running it (a restart, another process) — the
        `read_run` rule (CR-002 delta H) applied to turns. The live turn is
        the view this instance holds (`_with_live`): its messages are not on
        disk until the turn ends.
        """
        live = self._live.get(project)
        return self._with_live(
            live, self._store.list_turns(project, live={live.turn_id} if live else set())
        )

    def list_turns_page(
        self, project: str, *, before: str | None = None, limit: int = 50
    ) -> tuple[list[TurnView], bool]:
        """The newest `limit` turns, oldest first — older than `before` when
        given, otherwise the newest overall — plus whether older turns
        remain (SPEC §6, "the chat shows the newest turns and loads older
        ones on demand"; D10 Paging A8). A page of the same live-adjusted
        list `list_turns` returns, so the live turn slots in wherever its
        position in that list puts it — read from the end of the
        transcript, not whole (`ProjectStore.list_turns_page`). The caller
        (the API route) is the one place `limit` is bounded to 1..50 — this
        reads that bound, it does not enforce it.
        """
        live = self._live.get(project)
        turns, has_more = self._store.list_turns_page(
            project, before=before, limit=limit, live={live.turn_id} if live else set()
        )
        return self._with_live(live, turns), has_more

    @staticmethod
    def _with_live(live: TurnView | None, turns: list[TurnRecord]) -> list[TurnView]:
        """The recorded turns, with the live turn's record replaced by the
        live view: a reload during a turn gets its messages and its steps."""
        return [
            live.model_copy(deep=True)
            if live is not None and t.turn_id == live.turn_id
            else TurnView(**t.model_dump())
            for t in turns
        ]

    async def start(
        self,
        project: str,
        text: str,
        requested_by: Author,
        attachments: list[str] | None = None,
    ) -> TurnView:
        self._store.project_root(project)  # 404 before anything else
        if self._stopping:
            raise PathError(
                "backend_stopping",
                "The backend is stopping, so the Assistant cannot start a turn now. Send the "
                "message again once the backend is back.",
            )
        # Checked and claimed before the first await: a second start, a
        # rename or an undo that comes while this one waits on a write sees
        # the turn at once. Every way out of `_open` but a started turn
        # gives the claim back.
        if project in self._claimed:
            raise PathError(
                "turn_in_progress",
                "The Assistant is still working on the previous message. Wait for it "
                "to finish, or cancel it.",
            )
        self._claimed.add(project)
        try:
            view = await self._open(project, text, requested_by, attachments)
        except BaseException:
            self._release(project)
            # A refusal after the claim: the status says again that no turn
            # works, also when the start had sent "working" already. A hook
            # that fails is logged and never hides the refusal itself.
            try:
                await self._status(project)
            except Exception:  # noqa: BLE001
                log.exception("the status of %s after a refused start could not be sent", project)
            raise
        return view

    async def stop(self, timeout_s: float = 5.0) -> None:
        """The app stops (ruling R34, F13), as `RunManager.stop`: each live
        turn's Copilot process tree ends, the turn's disk edits are
        reconciled and assistant.log says that the backend stopped. The
        record of the turn stays `running`: a turn with no live task reads
        back as `interrupted` (`list_turns`), not as cancelled by the user."""
        self._stopping = True
        for inner in list(self._inner.values()):
            inner.cancel()
        if self._tasks:
            await asyncio.wait(list(self._tasks.values()), timeout=timeout_s)

    async def cancel(self, project: str, turn_id: str, requested_by: Author) -> TurnView:
        """Stop the turn: the runner ends Copilot's process tree, then the
        turn is recorded `cancelled`."""
        key = f"{project}/{turn_id}"
        inner = self._inner.get(key)
        if inner is None:
            raise PathError("not_found", f"Turn {turn_id} is not running")
        self._cancel_requester[key] = requested_by
        inner.cancel()
        task = self._tasks.get(key)
        if task is not None:
            await asyncio.wait([task])
        finished = [t for t in self.list_turns(project) if t.turn_id == turn_id]
        if not finished:
            raise PathError("not_found", f"Turn {turn_id} left no record")
        return finished[0]

    # -- internals ----------------------------------------------------

    @staticmethod
    def _time_limit_s(defaults: Defaults) -> int:
        """The time limit of a turn, from Settings (copilot-local design §9.1)."""
        return defaults.turn_time_limit_minutes * 60

    async def _open(
        self, project: str, text: str, requested_by: Author, attachments: list[str] | None
    ) -> TurnView:
        """The checks, the turn's first records and its task. The caller
        holds the project's claim."""
        # D11: each attachment must already be a real project file — an
        # upload goes through POST /files first (the frontend's job) and
        # becomes an Input; this is not that route. Named and refused before
        # any record is written.
        attachments = self._normalize_attachments(project, attachments or [])
        # Before the turn is live: an edit made before this message that
        # the watcher has not recorded yet is the watcher's, not the turn's.
        await self._reconcile_project(project, "before the turn")
        defaults = self._config.app_settings().defaults
        time_limit_s = self._time_limit_s(defaults)
        turn_id = self._mint_turn_id(project)
        author = Author(kind="assistant", id=turn_id)
        # A trail in assistant.log too, ahead of the running record below —
        # the log's own account of what started, independent of it.
        await self._store.apply(
            AppendAssistantLog(
                project=project,
                text=_log_line(_now(), "start", f"{turn_id} {text}"),
            ),
            author,
        )
        view = TurnView(
            turn_id=turn_id,
            project=project,
            status="running",
            created_at=_now(),
            requested_by=requested_by,
            model=defaults.assistant_model,
            user_text=text,
            attachments=attachments,
        )
        # Read BEFORE the running record below lands: prior is what Copilot
        # is told happened before this turn, and this turn's own running
        # record — which shares its user_text — must never appear in it as
        # an "interrupted" turn.
        prior = self._store.list_turns(project)
        # The turn is on disk as `running` from its start, not only from its
        # end — so a resync or a restart mid-turn sees it (CR-002 delta H,
        # applied to turns).
        await self._persist(view, author)
        toolset = AssistantToolset(store=self._store, runs=self._runs, project=project, author=author)
        prompt = turn_prompt(
            instructions=INSTRUCTIONS if self._runner.sandbox else OPEN_INSTRUCTIONS,
            snapshot=toolset.snapshot(),
            prior=prior,
            user_text=text,
            attachments=attachments,
            time_limit_s=time_limit_s,
        )
        # Set BEFORE notify, not after: `_notify` awaits the hub, which
        # yields control, and a GET landing in that gap must see this turn
        # as `running` (it is on disk as `running` already) rather than
        # `interrupted` for want of a live entry (D10 delta 4). A hub
        # failure in `_notify` lands in `start`, which releases both.
        self._live[project] = view
        await self._notify(view)
        # The status before the task exists: the task's end sends the next one.
        await self._status(project)
        self._spawn(view, toolset, prompt, author, time_limit_s)
        return view

    def _mint_turn_id(self, project: str) -> str:
        base = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        existing = {t.turn_id for t in self._store.list_turns(project)}
        if base not in existing:
            return base
        suffix = 2
        while f"{base}-{suffix}" in existing:
            suffix += 1
        return f"{base}-{suffix}"

    def _normalize_attachments(self, project: str, attachments: list[str]) -> list[str]:
        """D11: project-relative paths, each confined to the project and
        existing — named in the refusal, before any record of this turn is
        written. Normalized (not the caller's raw spelling) so the same file
        named two ways is recorded once."""
        if len(attachments) > ATTACHMENTS_CAP:
            raise PathError(
                "invalid_name",
                f"A turn may carry at most {ATTACHMENTS_CAP} attachments; this one has "
                f"{len(attachments)}.",
            )
        normalized: list[str] = []
        for path in attachments:
            relpath = normalize_relpath(path).as_posix()
            if not self._store.file_exists(project, relpath):
                raise PathError("not_found", f"Attachment {relpath!r} is not a file in this project.")
            normalized.append(relpath)
        return normalized

    def _spawn(
        self, view: TurnView, toolset: AssistantToolset, prompt: str, author: Author, time_limit_s: int
    ) -> None:
        key = f"{view.project}/{view.turn_id}"
        project = view.project
        calls = _RecordFirst(toolset, lambda: self._reconcile_project(project, f"in turn {view.turn_id}"))

        async def supervise() -> None:
            inner = asyncio.create_task(self._drive(view, calls, prompt, author, time_limit_s))
            self._inner[key] = inner
            try:
                try:
                    status, reason = await inner
                except asyncio.CancelledError:
                    if self._stopping:
                        await self._interrupted(view, author)
                        return
                    requester = self._cancel_requester.pop(key, None)
                    who = requester.id if requester is not None else "the user"
                    status, reason = "cancelled", f"Cancelled by {who}"
                except BaseException as exc:  # noqa: BLE001 — last line of defence, as in RunManager
                    status, reason = "failed", f"{type(exc).__name__}: {exc}"
                # A `wocai` call that started before Copilot ended can still
                # record a change: the turn ends after it (ruling R34, F12).
                if not await calls.settled(CALLS_SETTLE_S):
                    log.warning(
                        "turn %s ended with a wocai call still in flight after %.0f s",
                        view.turn_id, CALLS_SETTLE_S,
                    )
                # While the turn is still live: each edit that the watcher
                # has not seen yet becomes the turn's (copilot-local §8.3).
                await self._reconcile_project(view.project, f"at the end of turn {view.turn_id}")
                await self._end(view, toolset, status, reason, author)
            finally:
                self._inner.pop(key, None)
                self._tasks.pop(key, None)
                self._release(view.project)
                await self._status(view.project)

        self._tasks[key] = asyncio.create_task(supervise())

    async def _interrupted(self, view: TurnView, author: Author) -> None:
        """The end of a turn when the app stops: the disk edits of the turn
        become its own, and assistant.log says why the turn has no end. No
        terminal record: the `running` line reads back as `interrupted`."""
        await self._reconcile_project(view.project, f"at the stop of turn {view.turn_id}")
        try:
            await self._store.apply(
                AppendAssistantLog(
                    project=view.project,
                    text=_log_line(_now(), "end", f"{view.turn_id} interrupted: the backend stopped"),
                ),
                author,
            )
        except Exception:  # noqa: BLE001
            log.exception("the log line of interrupted turn %s could not be written", view.turn_id)

    async def _drive(
        self, view: TurnView, calls: _RecordFirst, prompt: str, author: Author, time_limit_s: int
    ) -> tuple[str, str | None]:
        """Run Copilot for the turn and give (status, reason). Sets the
        reply on the view. A cancel raises CancelledError after Copilot's
        process tree ended; the exchange of the turn stops in every case."""
        project = view.project
        root = self._store.project_root(project)
        await self._store.apply(WriteTurnPrompt(project=project, turn_id=view.turn_id, text=prompt), author)

        async def observe(event: CopilotEvent) -> None:
            # Each Copilot event becomes one assistant.log line.
            kind, detail = event_log(view.turn_id, event)
            await self._store.apply(
                AppendAssistantLog(project=project, text=_log_line(_now(), kind, detail)), author
            )
            step = _step_for(event)
            if step is not None:
                view.steps.append(step)
                # The newest steps only: the view is sent whole each time.
                del view.steps[:-LIVE_STEPS]
            if event.kind == "message" and event.text:
                # The full text, never `_cap`'s 200 characters. It is in the
                # live view, which `list_turns` gives during the turn, and in
                # assistant.log at once; the terminal record has all of them
                # (D10). It is not written as a new transcript.jsonl line at
                # each message: each line holds every message so far.
                view.messages.append(event.text)
            await self._notify(view)

        mode = await self._turn_lists(project, author) if self._runner.sandbox else turn_open(root)
        grant = Grant(project=project, author=author, toolset=calls)
        ran, unavailable = await run_with_grant(
            self._runner,
            self._attempts,
            grant,
            cwd=root,
            prompt_file=root / turn_prompt_path(view.turn_id),
            model=view.model,
            mode=mode,
            share_file=root / _session_path(view.turn_id),
            time_limit_s=time_limit_s,
            on_event=observe,
        )
        if ran is not None:
            # Sandbox mode: the records of the turn's attempt folder (SPEC §6).
            for name, data in ran.records:
                path = (
                    _session_path(view.turn_id)
                    if name == SESSION_FILE
                    else turn_prompt_path(view.turn_id).removesuffix(".md") + f"-sandbox-{name}"
                )
                await self._store.apply(
                    WriteCopilotRecord(project=project, path=path, text=data.decode("utf-8", errors="replace")),
                    author,
                )
        status, reason, reply = _outcome(ran, unavailable, time_limit_s)
        view.reply_text = reply
        return status, reason

    async def _turn_lists(self, project: str, author: Author) -> Sandboxed:
        """The lists of a turn in sandbox mode (SPEC §6): `TURN_READWRITE`;
        read-only: `canvas.json`, the `assistant` folder, and each agent's
        `agent.json` and `runs`. A `runs` folder that is missing is made
        first (`CreateRunsFolders`), so the agent's run records are
        read-only too. `run_with_grant` adds the fixed roots and the turn's
        own folders, and checks every path: a missing `files` or `agents`
        folder fails the turn there."""
        try:
            agents = [
                path.removeprefix("agents/").removesuffix("/")
                for path in self._store.list_dir(project, "agents").paths
                if path.endswith("/")
            ]
        except PathError:
            agents = []
        names = {agent: set(self._store.list_dir(project, f"agents/{agent}").paths) for agent in agents}
        missing = [
            agent for agent in agents
            if f"agents/{agent}/runs/" not in names[agent] and f"agents/{agent}/runs" not in names[agent]
        ]
        if missing:
            await self._store.apply(CreateRunsFolders(project=project, agents=missing), author)
        readonly = [ASSISTANT_DIR, *(f"agents/{agent}/runs" for agent in agents)]
        # Each entry named `agent.json` in any case (NTFS does not look at
        # case: an `Agent.json` is the agent's settings too), of any kind: a
        # link or a folder of that name then fails its check (stop 2).
        files = [
            CANVAS_FILE,
            *(
                entry.removesuffix("/")
                for agent in agents
                for entry in sorted(names[agent])
                if entry.removesuffix("/").casefold() == f"agents/{agent}/agent.json".casefold()
            ),
        ]
        # The working folder of a turn is the project folder.
        return Sandboxed(
            project=self._store.project_root(project),
            readwrite=TURN_READWRITE,
            readonly=tuple(readonly),
            files=tuple(files),
            clean=(".",),
        )

    def _direct_changes(self, project: str, turn_id: str) -> list[tuple[int, Change]]:
        """The turn's edits made with Copilot's own file tools: the file
        writes of the watcher's entries that the turn is the author of, each
        with the sequence number after its entry (as `marked_changes`)."""
        changes: list[tuple[int, Change]] = []
        for entry in self._store.history(project).entries:
            if (
                entry.author.kind != "assistant"
                or entry.author.id != turn_id
                or entry.command != "ReconcileDiskChange"
                or entry.undo_of
            ):
                continue
            for op in entry.files:
                if op.op != "write":
                    continue
                command, verb = ("DeleteFile", "deleted") if op.after is None else ("WriteFile", "wrote")
                changes.append(
                    (entry.seq + 1, Change(command=command, summary=f"{verb} {op.path}", paths=[op.path]))
                )
        return changes

    async def _end(
        self, view: TurnView, toolset: AssistantToolset, status: str, reason: str | None, author: Author
    ) -> None:
        """`_finish` for supervise(). When `_finish` itself cannot land (the
        RecordAssistantTurn failed), the view is ended here and sent without
        the store, so the panel still ends the turn instead of sitting on
        "working" forever. A turn whose record could not land is failed,
        unless it was cancelled."""
        try:
            await self._finish(view, toolset, status, reason, author)
        except Exception as record_exc:
            view.status = "cancelled" if status == "cancelled" else "failed"
            view.finished_at = _now()
            view.reason = f"could not record the turn: {type(record_exc).__name__}: {record_exc}"
            try:
                await self._notify(view)
            except Exception:
                pass

    async def _finish(
        self, view: TurnView, toolset: AssistantToolset, status: str, reason: str | None, author: Author
    ) -> None:
        """The terminal record lands first, from a copy of the view: until it
        is on disk the turn is still running for `has_live_turn`, so a
        rename, a delete or an undo waits for it. Then the view ends and its
        last event goes out."""
        # In history order: the toolset's changes and the direct edits, by
        # the place of each among the entries (a stable sort).
        marked = [*toolset.marked_changes(), *self._direct_changes(view.project, view.turn_id)]
        changes = [change for _, change in sorted(marked, key=lambda pair: pair[0])]
        messages = list(view.messages)
        if view.reply_text is not None and (not messages or messages[-1] != view.reply_text):
            # The final message ends the turn's messages, so the human copy
            # of the transcript keeps it.
            messages.append(view.reply_text)
        ended = {
            "status": status,
            "finished_at": _now(),
            "reason": reason,
            "messages": messages,
            "changes": changes,
            "changelog": summarize(changes),
        }
        await self._store.apply(
            AppendAssistantLog(
                project=view.project,
                text=_log_line(_now(), "end", f"{view.turn_id} {status}" + (f": {reason}" if reason else "")),
            ),
            author,
        )
        await self._persist(view.model_copy(update=ended), author)
        for field, value in ended.items():
            setattr(view, field, value)
        try:
            await self._notify(view)
        except Exception:  # noqa: BLE001
            # The turn has ended and is recorded: an event that cannot be
            # sent must not make supervise() record it a second time, as
            # failed. The panel reads the record at its next resync.
            log.exception("the last event of turn %s could not be sent", view.turn_id)

    async def _reconcile_project(self, project: str, when: str) -> None:
        """Bring the project's disk edits into history with the watcher's
        authors. A failure is logged: the watcher records the edits later."""
        try:
            await self._reconcile(project)
        except Exception:  # noqa: BLE001
            log.exception("reconciling %s %s failed", project, when)

    def _release(self, project: str) -> None:
        self._claimed.discard(project)
        self._live.pop(project, None)

    async def _status(self, project: str) -> None:
        if self._on_status is not None:
            await self._on_status(project)

    async def _persist(self, view: TurnView, author: Author) -> None:
        """Write the record as `view` stands right now — a `running` line
        mid-turn (superseded by whichever line follows, the `read_run` rule
        applied to turns) or the terminal line `_finish` writes. Two lines a
        turn: the `running` line at the start, the terminal line at the end."""
        record = TurnRecord(**{k: v for k, v in view.model_dump().items() if k != "steps"})
        await self._store.apply(RecordAssistantTurn(project=view.project, record=record), author)

    async def _notify(self, view: TurnView) -> None:
        if self._emit is not None:
            await self._emit(view.project, view)
