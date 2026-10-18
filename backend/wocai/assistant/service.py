"""One Assistant turn, from the user's message to the transcript.

Mirrors RunManager: a turn is a background task, `start` returns as soon as
the turn exists, an observer records every loop event, and a supervisor
task makes the record say something true however the inner task ends.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timezone

from wocai.assistant.changelog import summarize
from wocai.assistant.prompt import build_turn_context
from wocai.assistant.tools import ASSISTANT_CLEARABLE, AssistantToolset
from wocai.models.types import ModelError
from wocai.runtime.compaction import CompactionSettings, compaction_trigger
from wocai.runtime.loop import Budget, LoopEvent, run_loop
from wocai.runtime.environment import EnvironmentManager
from wocai.runtime.masking import MaskingSettings, trigger_tokens
from wocai.runtime.report import summary_lines
from wocai.runtime.runs import RunManager
from wocai.store.author import Author
from wocai.store.commands import AppendAssistantLog, RecordAssistantTurn
from wocai.store.config import ConfigStore
from wocai.store.paths import ASSISTANT_MEMORY, PathError, normalize_relpath
from wocai.store.runstate import compaction_failure_words
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore
from wocai.store.transcript import STEP_TEXT_CAP, Step, TurnRecord, TurnView

log = logging.getLogger(__name__)


ATTACHMENTS_CAP = 20
"""Attachments one turn may carry (D11). Named like `PRIOR_TURNS_MAX` and
`MEMORY_CAP`: an unbounded list would bloat every later turn's replayed
context for no benefit a single message plausibly needs."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log_line(when: str, kind: str, detail: str) -> str:
    return f"{when} [{kind}] {' '.join(detail.split())}\n"


def _cap(text: str | None) -> str:
    text = text or ""
    return text if len(text) <= STEP_TEXT_CAP else text[:STEP_TEXT_CAP] + "…"


class AssistantService:
    def __init__(
        self,
        *,
        store: ProjectStore,
        config: ConfigStore,
        user_config: UserConfigStore,
        runs: RunManager,
        environments: EnvironmentManager,
        models,
        emit=None,
        on_status=None,
    ) -> None:
        """`emit(project, view)` gets every event of a turn. `on_status(project)`
        is called when `has_live_turn(project)` changes: once when a turn
        has started, and once after it has ended (the status line, R14)."""
        self._store = store
        self._config = config
        self._user_config = user_config
        self._runs = runs
        self._environments = environments
        self._models = models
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

    def live_projects(self) -> set[str]:
        """The projects with a live turn (`has_live_turn`)."""
        return {project for project in self._claimed if self.has_live_turn(project)}

    def list_turns(self, project: str) -> list[TurnView]:
        """Every recorded turn, oldest first: `start` writes a `running`
        line before the loop begins, so the store is authoritative even
        mid-turn. The turn this instance is actually holding reads back as
        `running`; the same line would read `interrupted` for a reader that
        was not the one running it (a restart, another process) — the
        `read_run` rule (CR-002 delta H) applied to turns.
        """
        live = self._live.get(project)
        return [
            TurnView(**t.model_dump())
            for t in self._store.list_turns(project, live={live.turn_id} if live else set())
        ]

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
        return [TurnView(**t.model_dump()) for t in turns], has_more

    async def start(
        self,
        project: str,
        text: str,
        requested_by: Author,
        attachments: list[str] | None = None,
    ) -> TurnView:
        self._store.project_root(project)  # 404 before anything else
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

    async def _open(
        self, project: str, text: str, requested_by: Author, attachments: list[str] | None
    ) -> TurnView:
        """The checks, the turn's first records and its task. The caller
        holds the project's claim."""
        label = self._user_config.settings(requested_by.id).assistant_model
        if not label:
            raise PathError(
                "model_not_configured",
                "No Assistant model is configured — choose one in Settings.",
            )
        adapter = self._models.adapter_for(label)
        # A key pasted into chat would be written into the transcript of a
        # portable project folder and sent to the provider (security N-5).
        # Refused before any record is written.
        if self._config.contains_secret(text):
            raise PathError(
                "invalid_name", "The message holds a configured API key — remove it before sending."
            )
        # D11: each attachment must already be a real project file — an
        # upload goes through POST /files first (the frontend's job) and
        # becomes an Input; this is not that route. Named and refused before
        # any record is written, the same as the checks around it.
        attachments = self._normalize_attachments(project, attachments or [])
        # Read-side guard (security M2): a memory file edited by hand, in VS
        # Code or through the file route may hold a key the write-side guard
        # never saw. The system prompt's sink is the model provider, so a
        # memory that holds a configured key refuses the turn before any
        # record of it is written.
        project_memory = (
            self._store.read_file(project, ASSISTANT_MEMORY).text or ""
            if self._store.file_exists(project, ASSISTANT_MEMORY)
            else ""
        )
        app_memory = self._user_config.read_memory(requested_by.id)
        if self._config.contains_secret(project_memory) or self._config.contains_secret(app_memory):
            raise PathError(
                "invalid_name",
                "A memory file holds a configured API key — remove it in the Memory drawer "
                "or Settings before the Assistant can run.",
            )
        turn_id = self._mint_turn_id(project)
        author = Author(kind="assistant", id=turn_id)
        # A trail in the loop log too, ahead of the running record below —
        # assistant.log's own account of what started, independent of it.
        await self._store.apply(
            AppendAssistantLog(project=project, text=_log_line(_now(), "start", f"{turn_id} {text}")),
            author,
        )
        view = TurnView(
            turn_id=turn_id,
            project=project,
            status="running",
            created_at=_now(),
            requested_by=requested_by,
            model=label,
            user_text=text,
            attachments=attachments,
        )
        # Read BEFORE the running record below lands: prior is what the
        # model is told happened before this turn, and this turn's own
        # running record — which shares its user_text — must never appear
        # in it as an "interrupted" turn telling the model it just attempted
        # and gave up on the very request it is now being asked to do.
        prior = self._store.list_turns(project)
        # The turn is on disk as `running` from its start, not only from its
        # end — so a resync or a restart mid-turn sees it (CR-002 delta H,
        # applied to turns), rather than the transcript having no idea a
        # turn was ever attempted.
        await self._store.apply(
            RecordAssistantTurn(
                project=project,
                record=TurnRecord(**{k: v for k, v in view.model_dump().items() if k != "steps"}),
            ),
            author,
        )
        # Resolved once for the turn: every tool result, log line and stored
        # reason of the turn goes through it (Phase 8B final review).
        redact = self._config.redactor()
        toolset = AssistantToolset(
            store=self._store,
            config=self._config,
            user_config=self._user_config,
            user=requested_by.id,
            runs=self._runs,
            environments=self._environments,
            project=project,
            author=author,
            redact=redact,
        )
        messages = build_turn_context(
            user_text=text,
            snapshot=toolset.snapshot(),
            models=self._config.list_models(),
            assistant_model=label,
            prior=prior,
            app_memory=app_memory,
            project_memory=project_memory,
            attachments=attachments,
        )
        # Set BEFORE notify, not after: `_notify` awaits the hub, which
        # yields control, and a GET landing in that gap must see this turn
        # as `running` (it is on disk as `running` already, one line above)
        # rather than `interrupted` for want of a live entry (D10 delta 4).
        # A hub failure in `_notify` lands in `start`, which releases both.
        self._live[project] = view
        await self._notify(view)
        # The status before the task exists: the task's end sends the next one.
        await self._status(project)
        self._spawn(view, toolset, adapter, label, messages, author, redact)
        return view

    async def cancel(self, project: str, turn_id: str, requested_by: Author) -> TurnView:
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
        named two ways is recorded once and matches in `_prior_messages`."""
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
        self, view: TurnView, toolset, adapter, label: str, messages, author: Author,
        redact: Callable[[str], str],
    ) -> None:
        key = f"{view.project}/{view.turn_id}"

        async def supervise() -> None:
            inner = asyncio.create_task(
                self._drive(view, toolset, adapter, label, messages, author, redact)
            )
            self._inner[key] = inner
            try:
                await inner
            except asyncio.CancelledError:
                requester = self._cancel_requester.pop(key, None)
                who = requester.id if requester is not None else "the user"
                await self._end(view, toolset, "cancelled", f"Cancelled by {who}", author)
            except BaseException as exc:  # noqa: BLE001 — last line of defence, as in RunManager
                await self._end(view, toolset, "failed", redact(f"{type(exc).__name__}: {exc}"), author)
            finally:
                self._inner.pop(key, None)
                self._tasks.pop(key, None)
                self._release(view.project)
                await self._status(view.project)

        self._tasks[key] = asyncio.create_task(supervise())

    async def _drive(
        self, view: TurnView, toolset, adapter, label: str, messages, author: Author,
        redact: Callable[[str], str],
    ) -> None:
        """`label` is the Assistant model the turn runs on: its entry's
        context window gives the masking and the compaction triggers."""
        defaults = self._config.app_settings().defaults
        budget = Budget(
            max_iterations=defaults.max_iterations,
            stage_token_budget=defaults.stage_token_budget,
        )
        window = self._config.context_window(label)
        # Read once for the turn: one MaskState lives for the turn, and its
        # settings must not change under it (Phase 8D).
        masking = MaskingSettings(**defaults.masking.model_dump())
        trigger = trigger_tokens(masking, window)
        # The same for compaction (Pass 7): one CompactState lives for the
        # turn. No context window gives no trigger: then only the
        # provider's refusal starts a compaction.
        compaction = CompactionSettings(**defaults.compaction.model_dump())
        compaction_at = compaction_trigger(compaction, window, adapter.max_tokens)

        async def observe(event: LoopEvent) -> None:
            await self._log(view.project, event, author)
            step = self._step_for(event)
            if step is not None:
                view.steps.append(step)
            if step is not None and step.kind == "reply":
                # The full text, never `_cap`'s 200 characters, and recorded
                # on disk right now rather than only at `_finish` — the turn
                # keeps every reply it gave even if it never reaches a
                # terminal status the ordinary way (D10).
                view.messages.append(event.content or "")
                await self._persist(view, author)
            view.iterations = max(view.iterations, event.iteration)
            if event.usage is not None:
                # The one accumulator of the turn's spend (BUG-012's rule):
                # the loop's own total is not copied over this sum later. A
                # summary call's spend comes on its "compact" event; a failed
                # one with no spend adds nothing and keeps the spend known
                # (ruling R6).
                view.usage = view.usage + event.usage
                view.usage_known = view.usage_known and event.usage_reported
                view.cache_reported = view.cache_reported or event.cache_reported
                if event.kind == "iteration" and event.usage_reported:
                    # The size of the last main request (R6). Set here, where
                    # the spend is summed, and never from the loop's outcome.
                    # A summary call never sets it (Pass 7).
                    view.context_tokens = event.usage.prompt_tokens
            if event.kind == "compact" and event.compaction is not None:
                # Recorded now, as a reply is: numbers and codes only. The
                # summary text goes to assistant.log only.
                view.compactions.append(event.compaction)
                await self._persist(view, author)
            await self._notify(view)

        try:
            outcome = await run_loop(
                adapter=adapter,
                messages=messages,
                toolset=toolset,
                redact=redact,
                budget=budget,
                observer=observe,
                text_ends_loop=True,
                masking=masking,
                trigger_tokens=trigger,
                clearable=ASSISTANT_CLEARABLE,
                context_window=window,
                compaction=compaction,
                compaction_trigger=compaction_at,
                unit="turn",
            )
        except ModelError as exc:
            await self._finish(view, toolset, "failed", redact(f"{exc.kind}: {exc.message}"), author)
            return
        view.iterations = outcome.iterations
        if outcome.status == "finished":
            view.reply_text = outcome.report
            await self._finish(view, toolset, "finished", None, author)
        else:
            reason = redact(outcome.reason) if outcome.reason is not None else None
            await self._finish(view, toolset, "failed", reason, author)

    @staticmethod
    def _step_for(event: LoopEvent) -> Step | None:
        """The chat step of an event, or None. A "mask" event is no step:
        `_log` writes it to assistant.log, and the chat shows nothing. A
        "compact" event is a step with the numbers of the compaction, or its
        failure in words (an error). The summary text is never in a step."""
        if event.kind == "iteration":
            if not event.content or "replied" not in event.detail:
                return None
            return Step(kind="reply", iteration=event.iteration, text=_cap(event.content))
        if event.kind == "tool_call":
            name = event.detail.split(" ", 1)[0]
            return Step(kind="tool_call", iteration=event.iteration, text=_cap(event.detail), tool=name)
        if event.kind == "tool_result":
            # Parse only the head the loop itself writes ("name: ok/error —
            # ..."), never the tool's own content after " — " — a successful
            # tool whose content happens to contain ": error" (e.g. a file
            # whose text says so) must not read back as an error.
            head = event.detail.split(" — ", 1)[0]
            name = head.split(":", 1)[0]
            return Step(
                kind="tool_result",
                iteration=event.iteration,
                text=_cap(event.detail),
                tool=name,
                is_error=head.endswith(": error"),
            )
        if event.kind == "end":
            return Step(kind="end", iteration=event.iteration, text=_cap(event.detail))
        if event.kind == "compact" and event.compaction is not None:
            record = event.compaction
            failed = record.outcome == "failed"
            text = (
                f"Context compaction failed: {compaction_failure_words(record.failure or '')}"
                if failed
                else f"Context compacted: {record.messages:,} messages → summary of about "
                f"{record.summary_tokens:,} tokens"
            )
            return Step(kind="compact", iteration=event.iteration, text=_cap(text), is_error=failed)
        return None

    async def _end(self, view: TurnView, toolset, status: str, reason: str, author: Author) -> None:
        """`_finish` for supervise(). When `_finish` itself cannot land (the
        RecordAssistantTurn failed), the view is ended here and sent without
        the store, so the panel still ends the turn instead of sitting on
        "working" forever."""
        try:
            await self._finish(view, toolset, status, reason, author)
        except Exception as record_exc:
            view.status = status  # type: ignore[assignment]
            view.finished_at = _now()
            view.reason = f"could not record the turn: {type(record_exc).__name__}: {record_exc}"
            try:
                await self._notify(view)
            except Exception:
                pass

    async def _finish(self, view: TurnView, toolset, status: str, reason: str | None, author: Author) -> None:
        """The terminal record lands first, from a copy of the view: until it
        is on disk the turn is still running for `has_live_turn`, so a
        rename, a delete or an undo waits for it. Then the view ends and its
        last event goes out."""
        changes = list(toolset.changes)
        ended = {
            "status": status,
            "finished_at": _now(),
            "reason": reason,
            "changes": changes,
            "changelog": summarize(changes),
        }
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

    def _release(self, project: str) -> None:
        self._claimed.discard(project)
        self._live.pop(project, None)

    async def _status(self, project: str) -> None:
        if self._on_status is not None:
            await self._on_status(project)

    async def _persist(self, view: TurnView, author: Author) -> None:
        """Write the record as `view` stands right now — a `running` line
        mid-turn (superseded by whichever line follows, the `read_run` rule
        applied to turns) or the terminal line `_finish` writes. Shared so a
        turn's replies land on disk as they happen rather than only at the
        end (D10)."""
        record = TurnRecord(**{k: v for k, v in view.model_dump().items() if k != "steps"})
        await self._store.apply(RecordAssistantTurn(project=view.project, record=record), author)

    async def _log(self, project: str, event: LoopEvent, author: Author) -> None:
        spend = (
            f" [{event.usage.prompt_tokens}p/{event.usage.completion_tokens}c]"
            if event.usage is not None
            else ""
        )
        text = _log_line(_now(), event.kind, f"#{event.iteration} {event.detail}{spend}")
        if event.kind == "compact":
            # The summary text, under its [compact] line, in the same
            # append. assistant.log is the one file that holds it (C12).
            text += summary_lines(event.summary)
        await self._store.apply(AppendAssistantLog(project=project, text=text), author)

    async def _notify(self, view: TurnView) -> None:
        if self._emit is not None:
            await self._emit(view.project, view)
