"""The file watcher (SPEC §3, §4, §7): direct disk edits become history
entries and canvas refreshes through the same `apply` as everything else.

It never touches disk. It groups `watchfiles` events by project, decides
the author per path, and applies one `ReconcileDiskChange` per (project,
author). The author is decided by place (copilot-local design §8.3):

- a path under the workspace of an agent with a live run: the run;
- any other path while an Assistant turn of the project is live: the turn,
  `Author(kind="assistant", id=<turn id>)` — Copilot edits soul.md, rules.md
  and scripts with its own file tools, and the watcher cannot tell which
  process wrote a file;
- else the watcher.

Echo suppression is content based and happens inside the handler under the
project lock: an event for a file whose bytes equal the mirror is dropped
there.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path, PurePosixPath
from typing import Callable

from watchfiles import Change, awatch

from wocai.store.author import Author
from wocai.store.commands import ReconcileDiskChange
from wocai.store.mirror import on_surface
from wocai.store.paths import PathError, validate_project_id
from wocai.store.store import ProjectStore

LiveRunFor = Callable[[str, str], str | None]
LiveRuns = Callable[[str], set[str]]
LiveTurnFor = Callable[[str], str | None]

log = logging.getLogger(__name__)

_WATCHER = Author(kind="disk_edit", id="watcher")
_STARTUP = Author(kind="disk_edit", id="startup")


def _relevant(change: Change, path: str) -> bool:
    """The cheap filter: store-owned folders and temp names never reach the
    handler; a modification under runs/ is a run's business, but a file
    appearing or vanishing there changes what the canvas says."""
    parts = PurePosixPath(path).parts
    if len(parts) < 2:
        return False
    rel = PurePosixPath(*parts[1:])
    if rel.parts[0] in ("history", "assistant"):
        return False
    if on_surface(rel.as_posix()):
        return True
    if rel.parts[0] == "agents" and len(rel.parts) == 2:
        # The agent folder itself, dropped in or moved out whole: the
        # handler expands it to the files below it and the mirrored files
        # that were there.
        return True
    if rel.parts[0] == "agents" and len(rel.parts) >= 4 and rel.parts[2] == "runs":
        return change in (Change.added, Change.deleted)
    return False


class ProjectWatcher:
    def __init__(
        self,
        *,
        store: ProjectStore,
        projects_root: Path,
        live_run_for: LiveRunFor,
        live_runs: LiveRuns,
        live_turn_for: LiveTurnFor,
        force_polling: bool,
        poll_ms: int,
        debounce_ms: int = 500,
    ) -> None:
        self._store = store
        self._root = projects_root
        self._live_run_for = live_run_for
        self._live_runs = live_runs
        self._live_turn_for = live_turn_for
        self._force_polling = force_polling
        self._poll_ms = poll_ms
        self._debounce_ms = debounce_ms

    async def run(self, stop: asyncio.Event) -> None:
        if not self._root.is_dir():
            log.warning("file watcher not started: %s is not a folder", self._root)
            return
        async for changes in awatch(
            self._root,
            recursive=True,
            debounce=self._debounce_ms,
            step=100,
            stop_event=stop,
            force_polling=self._force_polling,
            poll_delay_ms=self._poll_ms,
        ):
            try:
                await self._handle(changes)
            except Exception:  # noqa: BLE001
                # One bad batch must not end the watcher for the rest of the
                # process; the next event, or the resync, tells the truth.
                log.exception("file watcher: a batch of %d change(s) failed", len(changes))

    async def _handle(self, changes: set[tuple[Change, str]]) -> None:
        grouped: dict[str, set[str]] = {}
        for change, raw in changes:
            try:
                rel = Path(raw).resolve().relative_to(self._root.resolve()).as_posix()
            except (ValueError, OSError):
                continue
            if not _relevant(change, rel):
                continue
            project, _, inside = rel.partition("/")
            grouped.setdefault(project, set()).add(inside)
        for project, paths in grouped.items():
            await self._reconcile(project, sorted(paths), _WATCHER)

    async def reconcile_all(self) -> None:
        """Startup: every surface file whose size or mtime differs from the
        mirror. The first scan of a project with no mirror records every
        file as present but not reversible — offering to delete a user's
        inputs as an "undo" would be a lie about what happened."""
        if not self._root.is_dir():
            return
        for project in self._store.project_ids():
            try:
                # No mirror yet, or one that did not parse: the last-known
                # state is unknown, so nothing here can honestly be undone.
                changed, first_scan = await self._store.scan_mirror(project)
                if changed:
                    await self._reconcile(project, changed, _STARTUP, first_scan=first_scan)
            except Exception:  # noqa: BLE001
                # One project that cannot be scanned must not stop the app
                # from starting, nor the other projects from being scanned.
                log.exception("file watcher: the startup scan of %r failed", project)

    async def reconcile_project(self, project: str) -> None:
        """Bring every surface file of `project` that differs from the mirror
        into history now, with the authors of `_reconcile`. An Assistant
        turn calls this before it is live, so an older edit that the watcher
        has not seen yet is the watcher's, and at its end, while it is still
        live, so each edit that Copilot made is the turn's (copilot-local
        design §8.3). A later event for the same file hashes equal to the
        mirror and is an echo."""
        changed, first_scan = await self._store.scan_mirror(project)
        if changed:
            await self._reconcile(project, changed, _WATCHER, first_scan=first_scan)

    async def _reconcile(
        self, project: str, paths: list[str], author: Author, *, first_scan: bool = False
    ) -> None:
        try:
            validate_project_id(project)
        except PathError:
            return
        by_author: dict[tuple[str, str], list[str]] = {}
        turn_id = self._live_turn_for(project)
        for path in paths:
            parts = PurePosixPath(path).parts
            run_id = None
            if len(parts) >= 3 and parts[0] == "agents" and parts[2] == "workspace":
                run_id = self._live_run_for(project, parts[1])
            if run_id:
                key = ("agent_run", run_id)
            elif turn_id:
                key = ("assistant", turn_id)
            else:
                key = (author.kind, author.id)
            by_author.setdefault(key, []).append(path)
        for (kind, ident), group in by_author.items():
            # A disk edit made while a run is live may be a script's write
            # outside its workspace (BUG-020): the entry names the runs in
            # flight. The agent_run group IS the run's record and needs none.
            during = sorted(self._live_runs(project)) if kind != "agent_run" else []
            try:
                await self._store.apply(
                    ReconcileDiskChange(
                        project=project, paths=group, first_scan=first_scan, during_runs=during
                    ),
                    Author(kind=kind, id=ident),
                )
            except PathError:
                # A project vanishing mid-event is not the watcher's problem
                # to solve; the next event or the resync tells the truth.
                continue
            except Exception:  # noqa: BLE001
                log.exception(
                    "file watcher: reconciling %d path(s) of %r for %s/%s failed",
                    len(group), project, kind, ident,
                )
