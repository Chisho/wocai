"""The watcher's one command (TASK-051 B1): folding a disk-detected change
into history."""

from __future__ import annotations

from pathlib import PurePosixPath

from pydantic import Field

from wocai.store import confined
from wocai.store.commands.base import FILE_HANDLERS, Command, CommandResult, shapes_the_canvas
from wocai.store.layout import is_env_log
from wocai.store.mirror import is_temp_path, on_surface
from wocai.store.paths import PathError, normalize_relpath, resolve_in_project
from wocai.store.tx import Tx


class ReconcileDiskChange(Command):
    """The watcher's one command (SPEC §3, §7): paths that changed on disk
    outside the app. The handler decides what really changed by comparing
    each path with the mirror; an echo of the app's own write hashes equal
    and is dropped. Applied through the same `apply` as everything else,
    authored `disk_edit` — or `agent_run/<run-id>` when the watcher saw the
    change under a workspace while that agent's run was live. `first_scan`
    marks the startup scan of a project with no mirror yet: every file is
    recorded as present, none as reversible."""

    project: str
    paths: list[str]
    first_scan: bool = False
    during_runs: list[str] = Field(default_factory=list)
    """Runs live in the project when the watcher saw the change (BUG-020):
    recorded on the entry so the panel can say a run was in flight."""


def _under_disk_path(tx: Tx, relpath: str) -> set[str]:
    """One event can stand for a whole tree: inotify reports a new folder
    before it can watch the files already written inside it, and a folder
    moved away reports once. A folder expands to the files on disk below it
    plus the mirrored files that were below it; a file is itself.

    A path the store cannot name (a Windows-illegal segment, a symlink out
    of the project) is skipped, not raised: one such file must not silence
    the rest of the batch — at startup that would be every boot. What the
    mirror knew at or under a path that now escapes is still expanded, so
    the loop below forgets it (final review, Minor 3)."""
    try:
        relpath = normalize_relpath(relpath).as_posix()
    except PathError:
        return set()
    try:
        resolve_in_project(tx.root, relpath)
        what = confined.kind(tx.root, relpath)
    except PathError:
        return {key for key in tx.mirror.state if key == relpath or key.startswith(relpath + "/")}
    found: set[str] = set()
    if what == "dir":
        try:
            inside = confined.walk_files(tx.root, relpath)
        except (OSError, PathError):
            inside = []
        for candidate in inside:
            try:
                normalize_relpath(candidate)
            except PathError:
                continue
            found.add(candidate)
    else:
        found.add(relpath)
    found.update(key for key in tx.mirror.state if key.startswith(relpath + "/"))
    return {path for path in found if not is_temp_path(path)}


def _reconcile_disk_change(tx: Tx, cmd: ReconcileDiskChange) -> CommandResult:
    mirror = tx.mirror
    changed: list[str] = []
    refreshed: list[str] = []
    canvas_changed = False
    paths: set[str] = set()
    for relpath in cmd.paths:
        paths |= _under_disk_path(tx, relpath)
    for relpath in sorted(paths):
        if not on_surface(relpath):
            # Under runs/ or a temp name: no entry, but a file appearing or
            # vanishing there changes what an Output node and the Not declared list say.
            # A sync's log is a record too: no entry, and the frame names it
            # so the environment panel reads again; the canvas is unchanged.
            parts = PurePosixPath(relpath).parts
            if parts[:1] == ("agents",) and "runs" in parts:
                refreshed.append(relpath)
                canvas_changed = True
            elif is_env_log(relpath):
                refreshed.append(relpath)
            continue
        known = mirror.state.get(relpath)
        before_sha = known.sha if known else None
        before_captured = known is not None and mirror.blobs.has(known.sha)
        try:
            after_sha, _ = mirror.refresh(relpath)
        except PathError:
            # A symlink out of the project (security M-4): no blob of its
            # target, and no entry — but the files beside it still get in.
            # The same rule `_under_disk_path` states for a name the store
            # cannot use. A mirrored file the link replaced is forgotten,
            # or the scan would report it as gone on every poll.
            mirror.forget(relpath)
            continue
        if after_sha == before_sha:
            continue  # an echo of our own write, or no real change
        if known is not None and not before_captured:
            # The mirror kept the hash but not the bytes: over the mirror
            # cap, or a blob store the copy is gone from (a folder copied
            # without history/blobs). Either way the entry must say it
            # cannot be reversed, and why.
            (tx.over_cap if known.size > mirror.cap else tx.lost).append(relpath)
        tx.record_external(relpath, before_sha, after_sha, captured=before_captured or before_sha is None)
        changed.append(relpath)
        if (
            before_sha is None
            or after_sha is None
            or relpath == "canvas.json"
            or shapes_the_canvas(relpath)
        ):
            canvas_changed = True
    if not changed and not refreshed:
        return CommandResult(noop=True)
    return CommandResult(changed_paths=changed, refreshed=refreshed, canvas_changed=canvas_changed)


FILE_HANDLERS[ReconcileDiskChange] = _reconcile_disk_change
