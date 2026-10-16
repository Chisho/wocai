"""The project's Python environment on the app's side (Phase 8C).

The state is derived, never stored: from the environment's files (what the
store reads) and from the worker's venv marker. Sync and Update are user
actions, one at a time per project, never during a run. A run start that
finds pins current but no venv built starts one install, and every other
run start in that time joins it. Each sync writes one log, a record, with
every configured key redacted; the pins it compiled are an ordinary,
undoable edit by the author who pressed Sync."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import BaseModel

from wocai.runtime.worker_client import WorkerBusy, WorkerClient, WorkerRefused, WorkerUnavailable
from wocai.store.commands import Author, WriteEnvironmentLog, WriteFile
from wocai.store.config import ConfigStore
from wocai.store.layout import DEFAULT_REQUIREMENTS, ENV_IN, ENV_LOGS, ENV_TXT
from wocai.store.paths import PathError
from wocai.store.store import EnvironmentFiles, EnvLogInfo, ProjectStore
from wocai.worker.schema import EnvSynced, EnvSyncResult, SyncMode

log = logging.getLogger(__name__)

EnvState = Literal["missing", "stale", "not_built", "failed", "syncing", "ready"]

SYSTEM_AUTHOR = Author(kind="agent_run", id="environment-install")
"""The author of an install that a run start began. It writes only a log
(the install uses the pins on disk as they are), and a log is a record: an
`agent_run` author, never an undoable one."""

LOG_TAIL_CHARS = 4000
_LOG_NAME_TRIES = 100
_LOG_COUNTER = re.compile(r"^\d{8}-\d{6}(?:-(\d+))?-")
_PIN_LINE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*==\s*([^\s;#]+)")

EmitView = Callable[[str, "EnvironmentView"], Awaitable[None]]
EmitLine = Callable[[str, str], Awaitable[None]]


class EnvironmentView(BaseModel):
    project: str
    state: EnvState
    live: SyncMode | None
    """The mode of the sync that runs now, if one runs."""
    in_path: str
    txt_path: str
    last_failed_log: str | None
    """The path of the newest log, when the state is `failed`."""
    logs: list[EnvLogInfo]
    """Newest first."""


class SyncOutcome(BaseModel):
    view: EnvironmentView
    log_path: str | None
    """None only when the store refused the log itself (the reason is in
    the app's own log)."""
    log_tail: str
    """The last 4,000 characters of the log."""
    pins_diff: str
    """`added a==1; removed b; changed c 1.0→2.0`, or `no change`."""
    ok: bool


def _pins(text: str) -> dict[str, str]:
    """The `name==version` lines of a requirements.txt, names in lower case.
    Comments, `# via` lines and blank lines are not pins."""
    found: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _PIN_LINE.match(line)
        if match is not None:
            found[match.group(1).lower()] = match.group(2)
    return found


def pins_diff(old_text: str, new_text: str) -> str:
    """One line that tells how the pins changed."""
    old, new = _pins(old_text), _pins(new_text)
    added = [f"{name}=={new[name]}" for name in sorted(new.keys() - old.keys())]
    removed = sorted(old.keys() - new.keys())
    changed = [
        f"{name} {old[name]}→{new[name]}"
        for name in sorted(old.keys() & new.keys())
        if old[name] != new[name]
    ]
    parts = [
        f"{word} {', '.join(items)}"
        for word, items in (("added", added), ("removed", removed), ("changed", changed))
        if items
    ]
    return "; ".join(parts) if parts else "no change"


class _Slot(NamedTuple):
    """The sync that runs now in one project."""

    mode: SyncMode
    task: asyncio.Task[SyncOutcome]
    author: Author
    """Who started it: its pins and its log get this author."""


class _Transcript:
    """The log of one sync as it runs: every line redacted, kept for the log
    file, and sent to the monitor."""

    def __init__(self, project: str, redact: Callable[[str], str], emit: EmitLine | None) -> None:
        self.project = project
        self.lines: list[str] = []
        self._redact = redact
        self._emit = emit

    def ends_with(self, text: str) -> bool:
        """True when `text`, redacted, is the last line already."""
        return self.lines[-1:] == [self._redact(text)]

    async def line(self, text: str) -> None:
        text = self._redact(text)
        self.lines.append(text)
        if self._emit is not None:
            try:
                await self._emit(self.project, text)
            except Exception:
                # The monitor is a view: a closed socket does not end a sync.
                log.warning("environment: could not send a log line of %s", self.project, exc_info=True)


class EnvironmentManager:
    def __init__(
        self,
        *,
        store: ProjectStore,
        worker: WorkerClient,
        config: ConfigStore,
        busy: Callable[[str], str | None],
        emit_view: EmitView | None = None,
        emit_line: EmitLine | None = None,
    ) -> None:
        """`busy(project)` names a live run of the project, or None."""
        self._store, self._worker, self._config = store, worker, config
        self._busy = busy
        self._emit_view, self._emit_line = emit_view, emit_line
        # One slot per project. The check and the claim have no await
        # between them, so two Sync presses cannot both start.
        self._live: dict[str, _Slot] = {}

    # -- state ------------------------------------------------------------

    def live_mode(self, project: str) -> SyncMode | None:
        slot = self._live.get(project)
        return slot.mode if slot else None

    def live_author(self, project: str) -> Author | None:
        """The author of the sync that runs now, if one runs. The history
        guard refuses an undo of this author's entries until the sync ends."""
        slot = self._live.get(project)
        return slot.author if slot else None

    async def view(self, project: str) -> EnvironmentView:
        """Raises `worker_unavailable` when the state needs the worker's
        answer and the worker gives none."""
        files = self._store.read_environment(project)
        # A live sync makes the state `syncing` whatever the venv is, so
        # the worker is not asked: the answer to a Sync press never
        # depends on it. No await from this check to `_derive`.
        if project in self._live or not self._pins_current(files):
            return self._derive(project, files, None)
        synced = await self._state_of(project)
        return self._derive(project, files, synced)

    def _pins_current(self, files: EnvironmentFiles) -> bool:
        return files.in_sha256 is not None and files.txt_in_sha256 == files.in_sha256

    def _derive(
        self, project: str, files: EnvironmentFiles, synced: EnvSynced | None,
        exclude: asyncio.Future[SyncOutcome] | None = None,
    ) -> EnvironmentView:
        """No await here: the live slot is read at the same moment the
        caller gets the view, so the two always agree. `exclude` is the
        sync that asks for its own final view: it holds its slot until it
        ends, but its view tells the state it leaves, never `syncing`."""
        newest = files.logs[0] if files.logs else None
        failed_log = newest.path if newest is not None and not newest.ok else None
        slot = self._live.get(project)
        live = slot.mode if slot is not None and slot.task is not exclude else None
        state: EnvState
        if live is not None:
            state = "syncing"
        elif files.in_sha256 is None:
            state = "missing"
        elif not self._pins_current(files):
            state = "failed" if failed_log else "stale"
        elif synced is None or synced.requirements_sha256 != files.txt_sha256:
            state = "failed" if failed_log else "not_built"
        else:
            state = "ready"
        return EnvironmentView(
            project=project, state=state, live=live, in_path=ENV_IN, txt_path=ENV_TXT,
            last_failed_log=failed_log if state == "failed" else None, logs=files.logs,
        )

    async def _state_of(self, project: str) -> EnvSynced | None:
        try:
            return await self._worker.env_state(self._store.project_root(project))
        except (WorkerUnavailable, WorkerRefused) as exc:
            raise PathError("worker_unavailable", f"The script worker is not available ({exc}).") from exc

    async def _view_after(
        self, project: str, exclude: asyncio.Future[SyncOutcome] | None = None
    ) -> EnvironmentView:
        """The view at the end of a sync, which must not raise: a worker
        that does not answer reads as no venv built, and a project that
        is gone reads as one with no files."""
        try:
            files = self._store.read_environment(project)
        except (PathError, OSError):
            files = EnvironmentFiles(in_sha256=None, txt_sha256=None, txt_in_sha256=None, logs=[])
        synced = None
        if self._pins_current(files):
            try:
                synced = await self._state_of(project)
            except PathError:
                log.warning("environment: the worker did not tell the state of %s", project)
        return self._derive(project, files, synced, exclude)

    async def _notify(self, project: str, view: EnvironmentView | None = None) -> None:
        """Send `view`, or the view now, to the monitor. Never raises."""
        if self._emit_view is None:
            return
        try:
            await self._emit_view(project, view if view is not None else await self._view_after(project))
        except Exception:
            log.warning("environment: could not send the view of %s", project, exc_info=True)

    # -- Sync and Update ----------------------------------------------------

    def start_sync(self, project: str, *, update: bool, author: Author) -> asyncio.Task[SyncOutcome]:
        """Start a user's Sync or Update. Raises `environment_busy` when a
        run or another sync holds the project. The task never raises: a
        failure is a failed outcome and a failed log."""
        self._claim(project)
        self._store.project_root(project)  # project_not_found, before the task starts
        return self._start(project, "update" if update else "sync", author)

    async def sync(self, project: str, *, update: bool, author: Author) -> SyncOutcome:
        """Start a sync and wait for its outcome. The wait is shielded: a
        caller that is cancelled (a stopped Assistant turn) stops waiting,
        but the sync continues to its log and its last view."""
        return await asyncio.shield(self.start_sync(project, update=update, author=author))

    def _claim(self, project: str) -> None:
        if project in self._live:
            raise PathError("environment_busy", "A sync is already running in this project.")
        run = self._busy(project)
        if run:
            raise PathError("environment_busy", f"Run {run} is in progress. Sync when it has ended.")

    def _start(self, project: str, mode: SyncMode, author: Author) -> asyncio.Task[SyncOutcome]:
        task = asyncio.create_task(self._run(project, mode, author))
        self._live[project] = _Slot(mode, task, author)
        task.add_done_callback(lambda done: self._release(project, done))
        return task

    def _release(self, project: str, task: asyncio.Future[SyncOutcome]) -> None:
        slot = self._live.get(project)
        if slot is not None and slot.task is task:
            del self._live[project]

    async def ensure_ready(self, project: str) -> None:
        """For a run start (R7). Returns when the environment is ready.
        Pins that are current with no venv built start one install, which
        every other run start joins. Raises `environment_not_ready`
        otherwise, during a user's Sync or Update, and when an install is
        necessary while a run of the project is live."""
        slot = self._live.get(project)
        if slot is None:
            view = await self.view(project)
            # No await since the view: the slot and the view agree.
            slot = self._live.get(project)
            if slot is None:
                if view.state == "ready":
                    return
                if view.state != "not_built":
                    where = f" The last sync failed: read {view.last_failed_log}." if view.last_failed_log else ""
                    raise PathError(
                        "environment_not_ready",
                        f"The environment is not synced — press Sync (Environment panel).{where}",
                    )
                # An install removes the venv's marker and syncs the venv
                # that the scripts of a live run use. No await from this
                # check to the start.
                run = self._busy(project)
                if run:
                    raise PathError(
                        "environment_not_ready",
                        f"The pins changed while run {run} is live. Start this when it has ended.",
                    )
                self._start(project, "install", SYSTEM_AUTHOR)
                slot = self._live[project]
        if slot.mode != "install":
            raise PathError(
                "environment_not_ready", "A sync is running in this project. Start the run when it has ended."
            )
        # Shielded: a run start that is cancelled does not cancel the
        # install that other run starts wait for.
        outcome = await asyncio.shield(slot.task)
        if not outcome.ok:
            where = f"Read {outcome.log_path}, then press Sync." if outcome.log_path else "Press Sync."
            raise PathError("environment_not_ready", f"Installing the environment failed. {where}")
        if outcome.view.state != "ready":
            raise PathError(
                "environment_not_ready",
                "The environment was installed, but its files changed during the install. "
                f"The environment is now {outcome.view.state}: press Sync (Environment panel).",
            )

    async def forget(self, project_root: Path) -> None:
        """Remove a project's venv. Best effort: a worker that does not
        answer may still remove it, and removing it again is safe."""
        try:
            await self._worker.forget(project_root)
        except (WorkerUnavailable, WorkerRefused) as exc:
            log.warning("environment: forget %s: %s", project_root, exc)

    async def wait_idle(self, project: str) -> None:
        slot = self._live.get(project)
        if slot is not None:
            await asyncio.shield(slot.task)

    # -- one sync -----------------------------------------------------------

    async def _run(self, project: str, mode: SyncMode, author: Author) -> SyncOutcome:
        """Never raises (a cancel aside): every failure is written to the
        log, and the outcome is failed."""
        await self._notify(project)
        old_pins = self._read_text(project, ENV_TXT)
        result: EnvSyncResult | None = None
        try:
            redact = self._config.redactor()
        except Exception as exc:
            # No redactor, no log text from uv: fail closed.
            log.warning("environment: no redactor for %s: %s", project, exc)
            transcript = _Transcript(project, lambda text: text, self._emit_line)
            await transcript.line("sync not started: the model settings could not be read to redact the log")
        else:
            transcript = _Transcript(project, redact, self._emit_line)
            result = await self._call_worker(project, mode, author, transcript)
        ok = result is not None and result.status == "ok"
        # An install writes only a log: it installed the pins on disk as
        # they were at its start, and an edit made since then stays.
        if ok and mode != "install" and result is not None and result.pins is not None:
            ok = await self._write_pins(project, result, author, transcript)
        new_pins = self._read_text(project, ENV_TXT) if ok else old_pins
        in_sha = result.in_sha256 if result is not None else None
        txt_sha = result.txt_sha256 if ok and result is not None else None
        text = (
            f"# wocai: {mode} {'ok' if ok else 'failed'} in={in_sha or '-'} txt={txt_sha or '-'}\n"
            + "\n".join(transcript.lines) + "\n"
        )
        log_path = await self._write_log(project, mode, text, author)
        # The slot stays until the task ends, so wait_idle and a new Sync
        # wait for the last emit too; the view leaves out this sync's own slot.
        view = await self._view_after(project, exclude=asyncio.current_task())
        await self._notify(project, view)
        return SyncOutcome(
            view=view, log_path=log_path, log_tail=text[-LOG_TAIL_CHARS:],
            pins_diff=pins_diff(old_pins, new_pins), ok=ok,
        )

    async def _call_worker(
        self, project: str, mode: SyncMode, author: Author, transcript: _Transcript
    ) -> EnvSyncResult | None:
        """The worker's result, or None when the sync did not happen; each
        reason is a line of the log."""
        try:
            if mode != "install" and not self._store.read_environment(project).in_sha256:
                await self._store.apply(WriteFile(project=project, path=ENV_IN, text=DEFAULT_REQUIREMENTS), author)
                await transcript.line(f"{ENV_IN} was not there: wrote the default")
            result = await self._worker.sync(self._store.project_root(project), mode=mode, on_line=transcript.line)
        except WorkerBusy:
            await transcript.line("script worker busy: another sync or delete of this environment runs")
            return None
        except WorkerRefused as exc:
            await transcript.line(f"script worker refused ({exc.code})")
            return None
        except WorkerUnavailable as exc:
            await transcript.line(f"script worker unavailable: {exc}")
            return None
        except PathError as exc:
            await transcript.line(f"sync not started: {exc}")
            return None
        except Exception as exc:
            log.exception("environment: sync of %s failed", project)
            await transcript.line(f"sync failed: {type(exc).__name__}: {exc}")
            return None
        # The worker sends a failure's reason as the last line. A defect in
        # the worker sends it in `error` only: add it, so the log says why.
        if result.status == "failed" and result.error and not transcript.ends_with(result.error):
            await transcript.line(result.error)
        return result

    async def _write_pins(
        self, project: str, result: EnvSyncResult, author: Author, transcript: _Transcript
    ) -> bool:
        """Write the compiled pins when they differ from the file. Not
        redacted: their hash must match the one in the venv's marker."""
        try:
            if self._store.read_environment(project).txt_sha256 == result.txt_sha256:
                return True
            await self._store.apply(WriteFile(project=project, path=ENV_TXT, text=result.pins or ""), author)
        except Exception as exc:
            log.warning("environment: could not write the pins of %s: %s", project, exc)
            await transcript.line(f"could not write {ENV_TXT}: {exc}")
            return False
        return True

    async def _write_log(self, project: str, mode: SyncMode, text: str, author: Author) -> str | None:
        """`<stamp>-<mode>.log`, or `<stamp>-<n>-<mode>.log` after the logs
        of the same second, whatever their mode: the store orders the logs
        of one second by that counter alone."""
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        first = self._next_log_counter(project, stamp)
        for n in range(first, first + _LOG_NAME_TRIES):
            name = f"{stamp}-{mode}.log" if n == 1 else f"{stamp}-{n}-{mode}.log"
            try:
                await self._store.apply(WriteEnvironmentLog(project=project, name=name, text=text), author)
            except PathError as exc:
                if exc.code == "name_conflict":
                    continue
                log.warning("environment: could not write the log of %s: %s", project, exc)
                return None
            except Exception:
                log.exception("environment: could not write the log of %s", project)
                return None
            return f"{ENV_LOGS}/{name}"
        log.warning("environment: no free log name for %s at %s", project, stamp)
        return None

    def _next_log_counter(self, project: str, stamp: str) -> int:
        """1 when no log of this second exists, else one more than the
        highest counter among them (a name with no counter counts as 1)."""
        try:
            logs = self._store.read_environment(project).logs
        except (PathError, OSError):
            return 1
        counters = [_LOG_COUNTER.match(entry.name) for entry in logs if entry.name.startswith(f"{stamp}-")]
        used = [int(m.group(1)) if m is not None and m.group(1) else 1 for m in counters]
        return max(used) + 1 if used else 1

    def _read_text(self, project: str, relpath: str) -> str:
        """The text of a file, or "" when it is not there or not text."""
        try:
            return self._store.read_file(project, relpath).text or ""
        except (PathError, OSError):
            return ""
